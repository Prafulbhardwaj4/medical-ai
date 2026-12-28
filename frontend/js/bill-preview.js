// Bill preview and print for the pharmacy screen
async function viewBill(checkinId) {
  let data;
  try { data = await api("GET", `/billing/checkins/${checkinId}/preview`); }
  catch (e) { toast(e.message, "error"); return; }
  const money = n => "Rs." + Number(n || 0).toFixed(2);
  const table = (bill, title) => `
    <h3 style="margin:14px 0 6px">${title}</h3>
    <table style="width:100%;border-collapse:collapse;font-size:14px">
      <tr style="text-align:left"><th>Item</th><th>Qty</th><th>Rate</th><th style="text-align:right">Amount</th></tr>
      ${bill.items.map(i => `<tr style="border-top:1px solid var(--border)"><td style="padding:8px 0">${sanitize(i.name)}</td><td>${i.qty || 1}</td><td>${money(i.unit_price)}</td><td style="text-align:right">${money(i.line_total)}</td></tr>`).join("")}
    </table>
    <p style="text-align:right;margin-top:8px">${bill.gst_total ? "GST: " + money(bill.gst_total) + "<br>" : ""}<strong>Total: ${money(bill.grand_total)}</strong></p>`;
  const wrap = document.createElement("div");
  wrap.className = "modal-overlay open";
  wrap.style.zIndex = 7000;
  wrap.innerHTML = `<div class="modal" style="width:94vw;max-width:560px;max-height:90vh;overflow-y:auto">
    <div class="modal-header"><h2>Bill preview</h2><button class="modal-close" data-close>×</button></div>
    ${data.pending.map(b => table(b, "Not yet billed")).join("")}
    ${data.generated.map(b => table(b, "Already billed · " + sanitize(b.receipt_number || ""))).join("")}
    ${data.pending.length ? '<button class="btn btn-primary" style="width:100%" data-make>🧾 Generate</button>' : ""}
  </div>`;
  wrap.querySelector("[data-close]").onclick = () => wrap.remove();
  const make = wrap.querySelector("[data-make]");
  if (make) make.onclick = async () => { await doGenerateBill(checkinId, make); wrap.remove(); };
  document.body.appendChild(wrap);
}

async function printBills(checkinId) {
  try {
    const bills = await api("GET", `/billing/checkins/${checkinId}/invoices`);
    if (!bills.length) { toast("No bill yet. Click Generate first.", "info"); return; }
    for (const b of bills) await downloadFile(`/billing/invoices/${b.id}/pdf`, `bill-${b.receipt_number || b.id}.pdf`);
  } catch (e) { toast(e.message, "error"); }
}