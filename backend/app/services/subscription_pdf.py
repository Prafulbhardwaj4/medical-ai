"""PDF for our Bill of Supply / Tax Invoice / Credit Note, built in memory from the frozen snapshot only.
Nothing here reads live company or hospital data, so an old bill always prints exactly as issued."""
import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.pdf_service import _esc, _make_numbered_canvas

NAVY = colors.HexColor("#0f1f3d")
GREY = colors.HexColor("#64748b")
BAND = colors.HexColor("#f1f5f9")


def _d(iso):
    return datetime.fromisoformat(iso).strftime("%d %b %Y") if iso else ""


def _money(v):
    return f"Rs. {float(v or 0):,.2f}"


def _lines(*parts):
    return "<br/>".join(_esc(p) for p in parts if p)


def build_subscription_pdf(snap: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=20 * mm, leftMargin=20 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    st = lambda name, **kw: ParagraphStyle(name, fontName=kw.pop("fn", "Helvetica"), **kw)
    h1 = st("h1", fontSize=20, fn="Helvetica-Bold", textColor=NAVY, leading=24)
    small = st("small", fontSize=8.5, textColor=GREY, leading=11)
    body = st("body", fontSize=9.5, leading=13)
    bold = st("bold", fontSize=9.5, leading=13, fn="Helvetica-Bold")
    right = st("right", fontSize=9.5, leading=13, alignment=TA_RIGHT)
    right_b = st("rightb", fontSize=10.5, leading=14, alignment=TA_RIGHT, fn="Helvetica-Bold")
    sup, rec, line, tax = snap["supplier"], snap["recipient"], snap["line"], snap["tax"]
    kind = snap["kind"]
    el = []

    head = Table([[Paragraph(_esc(snap["title"]).upper(), h1),
                   Paragraph(f"<b>{_esc(sup['name'])}</b><br/>" + _lines(sup.get("address"), sup.get("state")), st("sup", fontSize=9, leading=12, alignment=TA_RIGHT))]],
                 colWidths=[85 * mm, 85 * mm])
    head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BAND), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                              ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    el += [head, Spacer(1, 4 * mm)]

    ids = [f"PAN: {sup['pan']}" if sup.get("pan") else None, f"GSTIN: {sup['gstin']}" if sup.get("gstin") else None,
           f"Email: {sup['email']}" if sup.get("email") else None, f"Phone: {sup['phone']}" if sup.get("phone") else None]
    meta = [f"<b>{_esc(snap['title'])} No:</b> {_esc(snap['number'])}", f"<b>Date:</b> {_d(snap['issued_on'])}",
            f"<b>Financial year:</b> {_esc(snap['financial_year'])}", f"<b>Place of supply:</b> {_esc(snap.get('place_of_supply'))}"]
    if kind == "credit_note":
        o = snap["original"]
        meta.insert(2, f"<b>Against:</b> {_esc(o['number'])} dated {_d(o['issued_on'])}")
    two = Table([[Paragraph("<b>FROM</b><br/>" + _esc(sup["name"]) + "<br/>" + _lines(*ids), body), Paragraph("<br/>".join(meta), body)],
                 [Paragraph("<b>BILL TO</b><br/>" + _esc(rec["name"]) + "<br/>" + _lines(rec.get("address"), ", ".join(p for p in [rec.get("city"), rec.get("state")] if p),
                                                                                     f"GSTIN: {rec['gstin']}" if rec.get("gstin") else None), body), ""]],
                colWidths=[85 * mm, 85 * mm])
    two.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    el += [two, HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#cbd5e1")), Spacer(1, 3 * mm)]

    desc = f"{_esc(line['description'])}<br/><font size=8.5 color='#64748b'>Term: {_esc(line['term'])} | Doctors: {line['doctors']} | Year {line['year_number']} price</font>"
    cols = ["Description"] + (["SAC"] if kind != "bill_of_supply" and line.get("sac") else []) + ["Qty", "Amount"]
    row = [Paragraph(desc, body)] + ([Paragraph(_esc(line["sac"]), body)] if len(cols) == 4 else []) + [Paragraph("1", body), Paragraph(_money(snap["taxable_value"]), right)]
    widths = [90 * mm, 25 * mm, 15 * mm, 40 * mm] if len(cols) == 4 else [115 * mm, 15 * mm, 40 * mm]
    items = Table([[Paragraph(f"<b>{c}</b>", body) for c in cols], row], colWidths=widths)
    items.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BAND), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#e2e8f0")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    el += [items, Spacer(1, 3 * mm)]

    sign = -1 if kind == "credit_note" else 1
    rows = [[Paragraph("Taxable value" if kind != "bill_of_supply" else "Amount", right), Paragraph(_money(snap["taxable_value"] * sign), right)]]
    if kind != "bill_of_supply":
        if tax["cgst"] or tax["sgst"]:
            rows += [[Paragraph(f"CGST @ {tax['rate'] / 2:g}%", right), Paragraph(_money(tax["cgst"] * sign), right)],
                     [Paragraph(f"SGST @ {tax['rate'] / 2:g}%", right), Paragraph(_money(tax["sgst"] * sign), right)]]
        elif tax["igst"]:
            rows.append([Paragraph(f"IGST @ {tax['rate']:g}%", right), Paragraph(_money(tax["igst"] * sign), right)])
        else:
            rows.append([Paragraph("GST", right), Paragraph(_money(0), right)])
    rows.append([Paragraph("Total" + (" (credited)" if kind == "credit_note" else ""), right_b), Paragraph(_money(snap["total"] * sign), right_b)])
    sums = Table(rows, colWidths=[130 * mm, 40 * mm])
    sums.setStyle(TableStyle([("LINEABOVE", (0, -1), (-1, -1), 0.8, NAVY), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    el += [sums, Spacer(1, 2 * mm), Paragraph(f"<b>Amount in words:</b> {_esc(snap['amount_in_words'])}", body), Spacer(1, 3 * mm)]

    pay = snap.get("payment") or {}
    bits = [p for p in [f"Mode: {pay['mode']}" if pay.get("mode") else None, f"Reference: {pay['reference']}" if pay.get("reference") else None,
                        f"Received on: {_d(pay['paid_on'])}" if pay.get("paid_on") else None] if p]
    if bits and kind != "credit_note":
        el.append(Paragraph("<b>Payment received</b> - " + _esc(" | ".join(bits)), body))
    if kind == "credit_note":
        el.append(Paragraph("<b>Reason:</b> " + _esc(snap.get("reason")), body))
    el.append(Spacer(1, 3 * mm))
    for n in snap.get("notes", []):
        el.append(Paragraph(f"<b>{_esc(n)}</b>", st("note", fontSize=9.5, leading=13, textColor=NAVY)))
    el += [Paragraph(_esc(snap.get("prices_note", "")), small), Spacer(1, 6 * mm),
           Paragraph("This is a computer-generated document and needs no signature.", st("foot", fontSize=8, textColor=GREY, alignment=TA_CENTER))]
    doc.build(el, canvasmaker=_make_numbered_canvas(""))
    return buf.getvalue()