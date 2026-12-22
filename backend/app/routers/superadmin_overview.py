# Super Admin read-only helpers: Overview ("needs attention"), global search, activity feed.
#
# Design decisions (kept here, not in chat):
# - Read-only. Every endpoint is super_admin only and rate-limited.
# - Counts, sums and plan mix are computed in SQL (GROUP BY / COUNT / SUM). Per-hospital date maths
#   (plan end, trial end) runs only on the few hospitals that can possibly matter, pre-filtered in SQL.
# - PRIVACY: nothing here selects, returns or searches patient names, phones or clinical data.
#   HospitalLead.contact_phone belongs to a patient account, so leads are searched by hospital
#   name / city / state / location only and the phone is never returned.
#   Audit rows are limited to _AUDIT_TARGETS (hospital / staff / lead / request / inquiry actions);
#   patient, consultation, invoice etc. audit rows are never exposed here.
# - All dates are naive IST (same as the database). The frontend formats them as IST.
# - Links are plain hash routes understood by frontend/js/superadmin-shell.js.
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.audit_log import AuditLog
from app.models.doctor import Doctor
from app.models.credits import HospitalWallet, TopupRequest
from app.models.hospital import Hospital
from app.models.hospital_lead import HospitalLead
from app.models.plan import Plan
from app.models.plan_inquiry import PlanInquiry
from app.models.subscription_payment import SubscriptionPayment
from app.models.suggestion import Suggestion
from app.models.upgrade_request import UpgradeRequest
from app.utils.plan_labels import plan_label
from app.utils.hospital_status import NOTICE_DAYS, plan_phase
from app.utils.rate_limit import limiter
from app.utils.roles import require_super_admin
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/admin/sa", tags=["superadmin-overview"])

# Audit rows a Super Admin may see here. Everything patient-related is deliberately absent.
_AUDIT_TARGETS = ("hospital", "doctor", "hospital_lead", "upgrade_request", "plan_inquiry")

_RENEW_LOOKAHEAD_DAYS = NOTICE_DAYS  # plans ending within 15 days
_SEV_RANK = {"critical": 0, "warning": 1, "info": 2}
_KIND_RANK = {
    "plan_overdue": 0, "plan_grace": 1, "trial_ending": 2, "plan_ending": 3,
    "credits_low": 4, "topup_request": 5, "deactivated": 6,
}


def _iso(d):
    return d.isoformat() if d else None


def _like(q: str) -> str:
    """Escapes % _ and \\ so user text is matched literally."""
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _fmt_date(d) -> str:
    return d.strftime("%d %b %Y") if d else "-"


def _audit_item(a, hospital_name):
    return {
        "id": a.id,
        "action": a.action,
        "actor_name": a.actor_name,
        "actor_role": a.actor_role,
        "hospital_id": a.hospital_id,
        "hospital_name": hospital_name,
        "target_type": a.target_type,
        "target_id": a.target_id,
        "target_label": a.target_label,
        "details": (a.details or "")[:160] or None,
        "created_at": _iso(a.created_at),
    }


# ---------------------------------------------------------------- OVERVIEW

@router.get("/overview")
@limiter.limit("60/minute")
def sa_overview(
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin),
):
    now = now_ist_naive()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    prev_month_start = (month_start - timedelta(days=1)).replace(day=1)

    # ---- KPIs (SQL aggregates) ----
    total_h = db.query(func.count(Hospital.id)).scalar() or 0
    active_h = db.query(func.count(Hospital.id)).filter(Hospital.is_active == True).scalar() or 0  # noqa: E712
    new_h = db.query(func.count(Hospital.id)).filter(Hospital.created_at >= month_start).scalar() or 0

    plan_mix = {}
    for ftype, code, cnt in (
        db.query(Hospital.facility_type, Plan.code, func.count(Hospital.id))
        .outerjoin(Plan, Plan.id == Hospital.plan_id)
        .filter(Hospital.is_active == True)  # noqa: E712
        .group_by(Hospital.facility_type, Plan.code)
        .all()
    ):
        key = plan_label(ftype, code)
        plan_mix[key] = plan_mix.get(key, 0) + cnt

    staff_total = db.query(func.count(Doctor.id)).filter(Doctor.hospital_id.isnot(None)).scalar() or 0
    staff_active = (
        db.query(func.count(Doctor.id))
        .filter(Doctor.hospital_id.isnot(None), Doctor.is_active == True)  # noqa: E712
        .scalar() or 0
    )

    def _collected(start=None, end=None):
        qy = db.query(func.coalesce(func.sum(SubscriptionPayment.amount), 0), func.count(SubscriptionPayment.id))
        if start is not None:
            qy = qy.filter(SubscriptionPayment.created_at >= start)
        if end is not None:
            qy = qy.filter(SubscriptionPayment.created_at < end)
        amount, count = qy.one()
        return float(amount or 0), int(count or 0)

    coll_month, coll_month_n = _collected(month_start)
    coll_prev, _ = _collected(prev_month_start, month_start)
    coll_total, _ = _collected()
    coll_year, _ = _collected(now - timedelta(days=365))
    mrr = round(coll_year / 12.0, 2)  # yearly plans: collected over the last 12 months, spread per month

    # ---- Needs attention + renewals + AI usage ----
    items, renewals, scribe_rows = [], [], []

    def add(sev, kind, hid, name, title, detail, when=None, link=None):
        items.append({
            "severity": sev, "kind": kind, "hospital_id": hid, "hospital_name": name,
            "title": title, "detail": detail, "when": _iso(when),
            "link": link or f"#/hospital/{hid}",
        })

    # Paid plans ending within 15 days, or already past their end (grace / overdue).
    la = now + timedelta(days=_RENEW_LOOKAHEAD_DAYS)
    renewal_ids = []
    for h in (
        db.query(Hospital)
        .filter(Hospital.is_active == True, Hospital.is_trial == False,  # noqa: E712
                Hospital.plan_end_date.isnot(None), Hospital.plan_end_date <= la)
        .all()
    ):
        end = h.plan_end_date
        phase = plan_phase(h, now)
        if phase == "ended":
            add("critical", "plan_overdue", h.id, h.name, "Past grace, deactivation pending",
                f"Plan ended {_fmt_date(end)}; not renewed.", end)
            status = "overdue"
        elif end <= now:
            add("critical", "plan_grace", h.id, h.name, "In grace days",
                f"Plan ended {_fmt_date(end)}; scribe stopped, other features still work.", end)
            status = "grace"
        else:
            days = (end.date() - now.date()).days
            add("warning", "plan_ending", h.id, h.name, "Plan ending soon", f"Plan ends {_fmt_date(end)} ({days} days).", end)
            status = "due_soon" if days <= 2 else "upcoming"
        renewal_ids.append(h.id)
        renewals.append({
            "hospital_id": h.id, "hospital_name": h.name, "tier": plan_label(h.facility_type),
            "billing_period": "yearly", "cycle_end": _iso(end), "status": status,
            "expected_amount": None, "last_paid_amount": None, "last_paid_at": None,
        })

    if renewal_ids:
        seen_paid = set()
        for p in (
            db.query(SubscriptionPayment)
            .filter(SubscriptionPayment.hospital_id.in_(renewal_ids))
            .order_by(SubscriptionPayment.created_at.desc())
            .limit(500).all()
        ):
            if p.hospital_id in seen_paid:
                continue
            seen_paid.add(p.hospital_id)
            for rn in renewals:
                if rn["hospital_id"] == p.hospital_id:
                    rn["last_paid_amount"] = float(p.amount)
                    rn["last_paid_at"] = _iso(p.created_at)
    renewals.sort(key=lambda x: x["cycle_end"] or "")

    # Free trials that end within 2 days.
    for h in db.query(Hospital).filter(Hospital.is_active == True, Hospital.is_trial == True,  # noqa: E712
                                       Hospital.trial_ends_at.isnot(None),
                                       Hospital.trial_ends_at <= now + timedelta(days=2)).all():
        add("warning", "trial_ending", h.id, h.name, "Free trial ending", f"Trial ends {_fmt_date(h.trial_ends_at)}.", h.trial_ends_at)

    # Credits: 10% or less left in the yearly pool (only scribe plans have a pool).
    for hid, hname, left, total in (
        db.query(Hospital.id, Hospital.name, HospitalWallet.pool_remaining_units, HospitalWallet.pool_total_units)
        .join(HospitalWallet, HospitalWallet.hospital_id == Hospital.id)
        .filter(Hospital.is_active == True, HospitalWallet.pool_total_units > 0,  # noqa: E712
                HospitalWallet.pool_remaining_units * 10 <= HospitalWallet.pool_total_units)
        .all()
    ):
        used_pct = round((total - left) * 100.0 / total, 1)
        scribe_rows.append({"hospital_id": hid, "hospital_name": hname, "kind": "credits",
                            "used": (total - left) // 60, "cap": total // 60, "percent": used_pct})
        add("warning", "credits_low", hid, hname, "Credits almost finished", f"{left // 60} of {total // 60} credits left.")

    # Top-up requests waiting for the super admin.
    for req, hname in (
        db.query(TopupRequest, Hospital.name).join(Hospital, Hospital.id == TopupRequest.hospital_id)
        .filter(TopupRequest.status == "pending").order_by(TopupRequest.created_at.desc()).limit(20).all()
    ):
        add("info", "topup_request", req.hospital_id, hname, "Top-up requested", f"{req.credits:,} credits (Rs {req.price:,}).", req.created_at)

    # Recently deactivated hospitals (manual or automatic) that are still inactive.
    seen_deact = set()
    for a, hname in (
        db.query(AuditLog, Hospital.name)
        .join(Hospital, Hospital.id == AuditLog.target_id)
        .filter(
            AuditLog.target_type == "hospital",
            AuditLog.action.in_(("hospital_deactivated", "hospital_auto_deactivated")),
            AuditLog.created_at >= now - timedelta(days=14),
            Hospital.is_active == False,  # noqa: E712
        )
        .order_by(AuditLog.created_at.desc()).limit(20).all()
    ):
        if a.target_id in seen_deact:
            continue
        seen_deact.add(a.target_id)
        add("warning", "deactivated", a.target_id, hname, "Hospital is deactivated",
            f"Deactivated {_fmt_date(a.created_at)} by {a.actor_name}.", a.created_at)

    items.sort(key=lambda x: (_SEV_RANK.get(x["severity"], 3), _KIND_RANK.get(x["kind"], 99), (x["hospital_name"] or "").lower()))
    scribe_rows.sort(key=lambda x: -x["percent"])

    # ---- Waiting for the owner (counts + latest 3, no patient data) ----
    def _count(model, col, val):
        return db.query(func.count(model.id)).filter(col == val).scalar() or 0

    waiting = {
        "plan_inquiries": {
            "new": _count(PlanInquiry, PlanInquiry.status, "new"),
            "latest": [
                {"id": x.id, "label": x.hospital_name, "sub": f"{plan_label(x.requested_facility_type, x.requested_plan_code)} - {x.city}", "created_at": _iso(x.created_at)}
                for x in db.query(PlanInquiry).filter(PlanInquiry.status == "new").order_by(PlanInquiry.created_at.desc()).limit(3).all()
            ],
        },
        "hospital_leads": {
            "new": _count(HospitalLead, HospitalLead.status, "new"),
            "latest": [
                {"id": x.id, "label": x.hospital_name, "sub": x.city, "created_at": _iso(x.created_at)}
                for x in db.query(HospitalLead).filter(HospitalLead.status == "new").order_by(HospitalLead.created_at.desc()).limit(3).all()
            ],
        },
        "upgrade_requests": {
            "new": _count(UpgradeRequest, UpgradeRequest.status, "new"),
            "latest": [
                {"id": u.id, "hospital_id": u.hospital_id, "label": hn, "sub": plan_label(u.requested_facility_type, u.requested_plan_code), "created_at": _iso(u.created_at)}
                for u, hn in db.query(UpgradeRequest, Hospital.name)
                .join(Hospital, Hospital.id == UpgradeRequest.hospital_id)
                .filter(UpgradeRequest.status == "new").order_by(UpgradeRequest.created_at.desc()).limit(3).all()
            ],
        },
        "suggestions": {
            "new": _count(Suggestion, Suggestion.status, "sent"),
            "latest": [
                {"id": s.id, "hospital_id": s.hospital_id, "label": s.hospital_name or "Patient suggestion",
                 "sub": s.submitted_by_role, "created_at": _iso(s.created_at)}
                for s in db.query(Suggestion).filter(Suggestion.status == "sent").order_by(Suggestion.created_at.desc()).limit(3).all()
            ],
        },
    }

    # ---- Recent activity (allow-listed audit rows only) ----
    activity = [
        _audit_item(a, hn)
        for a, hn in db.query(AuditLog, Hospital.name)
        .outerjoin(Hospital, Hospital.id == AuditLog.hospital_id)
        .filter(AuditLog.target_type.in_(_AUDIT_TARGETS))
        .order_by(AuditLog.created_at.desc()).limit(12).all()
    ]

    # ---- Unread notification summary (reuses the existing feed so counts always match the bell) ----
    from app.routers.admin import get_notifications_feed
    feed = get_notifications_feed(db=db, current_doctor=current_doctor)
    unread_items = [n for n in feed["notifications"] if n.get("unread")][:6]
    notifications = {
        "unread_count": feed["unread_count"],
        "items": [
            {"id": n["id"], "severity": n["severity"], "title": n["title"], "message": n["message"],
             "created_at": n["created_at"], "nav_section": n["nav_section"], "hospital_id": n.get("hospital_id"),
             "computed": bool(n.get("computed"))}
            for n in unread_items
        ],
    }

    return {
        "generated_at": _iso(now),
        "kpis": {
            "total_hospitals": total_h, "active_hospitals": active_h, "inactive_hospitals": total_h - active_h,
            "new_hospitals_this_month": new_h, "plan_mix": plan_mix,
            "staff_total": staff_total, "staff_active": staff_active,
            "expected_mrr": mrr,
            "collected_this_month": coll_month, "collected_this_month_count": coll_month_n,
            "collected_last_month": coll_prev, "collected_total": coll_total,
        },
        "attention": {"total": len(items), "items": items[:40]},
        "renewals": renewals[:20],
        "scribe_usage": scribe_rows[:10],
        "waiting": waiting,
        "activity": activity,
        "notifications": notifications,
    }


# ---------------------------------------------------------------- SEARCH

@router.get("/search")
@limiter.limit("120/minute")
def sa_search(
    request: Request,
    q: str = Query("", max_length=60),
    limit: int = Query(5, ge=1, le=10),
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin),
):
    q = (q or "").strip()
    empty = {"q": q, "hospitals": [], "staff": [], "leads": [], "inquiries": [], "requests": [], "payments": [], "audit": []}
    if len(q) < 2:
        return empty
    pat = _like(q)
    out = dict(empty)

    out["hospitals"] = [
        {"id": h.id, "label": h.name, "sub": " - ".join(x for x in (h.hospital_code, h.city) if x),
         "hospital_id": h.id, "hospital_name": h.name, "link": f"#/hospital/{h.id}"}
        for h in db.query(Hospital.id, Hospital.name, Hospital.hospital_code, Hospital.city)
        .filter(or_(Hospital.name.ilike(pat, escape="\\"), Hospital.hospital_code.ilike(pat, escape="\\"),
                    Hospital.city.ilike(pat, escape="\\")))
        .order_by(Hospital.name).limit(limit).all()
    ]

    out["staff"] = [
        {"id": d.id, "label": f"{d.title} {d.name}".strip(), "sub": f"{d.role.value} - {d.email}",
         "hospital_id": d.hospital_id, "hospital_name": hn, "link": f"#/hospital/{d.hospital_id}/staff"}
        for d, hn in db.query(Doctor, Hospital.name)
        .join(Hospital, Hospital.id == Doctor.hospital_id)
        .filter(or_(Doctor.name.ilike(pat, escape="\\"), Doctor.email.ilike(pat, escape="\\"),
                    Doctor.phone.ilike(pat, escape="\\"), Doctor.doctor_uid.ilike(pat, escape="\\")))
        .order_by(Doctor.name).limit(limit).all()
    ]

    # Hospital leads come from patients: search by hospital/place only, never by (or returning) the phone.
    out["leads"] = [
        {"id": x.id, "label": x.hospital_name, "sub": " - ".join(v for v in (x.city, x.state, x.status) if v),
         "hospital_id": x.converted_hospital_id, "hospital_name": None, "link": f"#/hospital-leads?id={x.id}"}
        for x in db.query(HospitalLead)
        .filter(or_(HospitalLead.hospital_name.ilike(pat, escape="\\"), HospitalLead.city.ilike(pat, escape="\\"),
                    HospitalLead.state.ilike(pat, escape="\\"), HospitalLead.location.ilike(pat, escape="\\")))
        .order_by(HospitalLead.created_at.desc()).limit(limit).all()
    ]

    out["inquiries"] = [
        {"id": x.id, "label": x.hospital_name, "sub": f"{x.contact_name} - {plan_label(x.requested_facility_type, x.requested_plan_code)} - {x.status}",
         "hospital_id": None, "hospital_name": None, "link": f"#/plan-inquiries?id={x.id}"}
        for x in db.query(PlanInquiry)
        .filter(or_(PlanInquiry.hospital_name.ilike(pat, escape="\\"), PlanInquiry.contact_name.ilike(pat, escape="\\"),
                    PlanInquiry.contact_phone.ilike(pat, escape="\\"), PlanInquiry.contact_email.ilike(pat, escape="\\"),
                    PlanInquiry.city.ilike(pat, escape="\\")))
        .order_by(PlanInquiry.created_at.desc()).limit(limit).all()
    ]

    out["requests"] = [
        {"id": u.id, "label": f"Upgrade to {plan_label(u.requested_facility_type, u.requested_plan_code)}", "sub": f"{u.contact_name} - {u.status}",
         "hospital_id": u.hospital_id, "hospital_name": hn, "link": f"#/upgrade-requests?id={u.id}"}
        for u, hn in db.query(UpgradeRequest, Hospital.name)
        .join(Hospital, Hospital.id == UpgradeRequest.hospital_id)
        .filter(or_(Hospital.name.ilike(pat, escape="\\"), UpgradeRequest.contact_name.ilike(pat, escape="\\"),
                    UpgradeRequest.contact_phone.ilike(pat, escape="\\"), UpgradeRequest.contact_email.ilike(pat, escape="\\"),
                    UpgradeRequest.requested_facility_type.ilike(pat, escape="\\")))
        .order_by(UpgradeRequest.created_at.desc()).limit(limit).all()
    ]

    pay_cond = [Hospital.name.ilike(pat, escape="\\"), Hospital.hospital_code.ilike(pat, escape="\\"),
                SubscriptionPayment.payment_reference.ilike(pat, escape="\\"), SubscriptionPayment.note.ilike(pat, escape="\\")]
    if q.isdigit() and len(q) <= 9:
        pay_cond.append(SubscriptionPayment.amount == float(q))
    out["payments"] = [
        {"id": p.id, "label": f"Year {p.year_number} plan payment", "sub": _fmt_date(p.created_at),
         "amount": float(p.amount), "created_at": _iso(p.created_at),
         "hospital_id": p.hospital_id, "hospital_name": hn, "link": f"#/hospital/{p.hospital_id}/invoices"}
        for p, hn in db.query(SubscriptionPayment, Hospital.name)
        .join(Hospital, Hospital.id == SubscriptionPayment.hospital_id)
        .filter(or_(*pay_cond))
        .order_by(SubscriptionPayment.created_at.desc()).limit(limit).all()
    ]

    act_pat = _like(q.replace(" ", "_"))
    out["audit"] = [
        {**_audit_item(a, hn), "label": a.action.replace("_", " "),
         "sub": " - ".join(v for v in (a.actor_name, a.target_label) if v),
         "link": f"#/hospital/{a.hospital_id}/activity" if a.hospital_id else "#/activity"}
        for a, hn in db.query(AuditLog, Hospital.name)
        .outerjoin(Hospital, Hospital.id == AuditLog.hospital_id)
        .filter(AuditLog.target_type.in_(_AUDIT_TARGETS),
                or_(Hospital.name.ilike(pat, escape="\\"), AuditLog.target_label.ilike(pat, escape="\\"),
                    AuditLog.action.ilike(act_pat, escape="\\")))
        .order_by(AuditLog.created_at.desc()).limit(limit).all()
    ]
    return out


# ---------------------------------------------------------------- ACTIVITY (paginated)

@router.get("/activity")
@limiter.limit("60/minute")
def sa_activity(
    request: Request,
    hospital_id: Optional[int] = Query(None, ge=1),
    audit_id: Optional[int] = Query(None, ge=1),
    page: int = Query(1, ge=1, le=1000),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin),
):
    conds = [AuditLog.target_type.in_(_AUDIT_TARGETS)]
    if hospital_id:
        conds.append(AuditLog.hospital_id == hospital_id)
    if audit_id:
        conds.append(AuditLog.id == audit_id)
    total = db.query(func.count(AuditLog.id)).filter(*conds).scalar() or 0
    rows = (
        db.query(AuditLog, Hospital.name)
        .outerjoin(Hospital, Hospital.id == AuditLog.hospital_id)
        .filter(*conds)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    return {
        "page": page, "page_size": page_size, "total": total,
        "has_more": page * page_size < total,
        "items": [_audit_item(a, hn) for a, hn in rows],
    }