"""Platform side: top-ups, upgrade request, plan inquiries, suggestions, patient portal feedback."""
from . import clock

from app.models.hospital import Hospital
from app.utils import credit_engine


def credits_left(S, ctx):
    h = S.db.query(Hospital).get(ctx.id)
    w = credit_engine.wallet_summary(S.db, h, clock.now())
    S.db.commit()
    return w


def topup_if_low(S, ctx, sa_row):
    if ctx.scribe_mode == "none":
        return
    h = S.db.query(Hospital).get(ctx.id)
    w = credits_left(S, ctx)
    if w.get("low_balance") and not w.get("pending_topup"):
        try:
            req = credit_engine.request_topup(S.db, h, ctx.doctor_rows[0], "small")
            S.db.commit()
            clock.tick(minutes=120)
            credit_engine.add_topup(S.db, h, sa_row, request_id=req.id, now=clock.now())
            S.db.commit()
        except ValueError:
            S.db.rollback()


INQUIRIES = [
    ("clinic", "plus", "Mehta Polyclinic", "Rohit Mehta", "Gujarat", "Surat", "Gujarati"),
    ("nursing_home", "dictation", "Gurukripa Nursing Home", "Dr. Savita Pillai", "Kerala", "Kochi", "Malayalam"),
    ("hospital", "consultation", "Sunrise Multispeciality Hospital", "Ajay Rathore", "Rajasthan", "Jodhpur", "Hindi"),
    ("enterprise", None, "Medlife Group of Hospitals", "Kunal Bhatia", "Maharashtra", "Mumbai", "English"),
    ("clinic", "basic", "Dr. Bedi's Skin Clinic", "Harpreet Bedi", "Punjab", "Amritsar", "Punjabi"),
]


def platform_extras(S, ctxs, sa_api, sa_row):
    from .client import public_post, Api
    rng = S.rng
    for ft, code, hosp, contact, state, city, lang in INQUIRIES:
        clock.tick(minutes=rng.randint(200, 900))
        public_post("/plan-inquiries", {"facility_type": ft, "plan_code": code, "hospital_name": hosp, "contact_name": contact,
                                        "contact_phone": S.pe.phone(), "contact_email": f"{contact.split()[-1].lower()}@{hosp.split()[0].lower().strip(chr(39))}.in",
                                        "state": state, "city": city, "preferred_language": lang,
                                        "message": "Please call to explain pricing and how the scribe works."})
    # upgrade inquiries from inside hospitals
    by_slug = {c.slug: c for c in ctxs}
    admin = by_slug["sharmaclinic"].apis["admin"][0]
    admin.post("/upgrade/inquiry", {"facility_type": "clinic", "plan_code": "dictation", "message": "We would like the dictation scribe for our two doctors."})
    admin = by_slug["shantinh"].apis["admin"][0]
    admin.post("/upgrade/inquiry", {"facility_type": "hospital", "plan_code": "basic", "message": "We are planning to add more beds next year."})
    rec = by_slug["dhillonclinic"].apis["receptionist"][0]
    r = rec.post("/upgrade/inquiry", {"facility_type": "clinic", "plan_code": "consultation", "message": "Doctors asked about the consultation scribe."})
    if r:
        from app.models.upgrade_request import UpgradeRequest
        row = S.db.query(UpgradeRequest).filter(UpgradeRequest.hospital_id == by_slug["dhillonclinic"].id, UpgradeRequest.status == "awaiting_admin").first()
        if row:
            by_slug["dhillonclinic"].apis["admin"][0].post(f"/upgrade/{row.id}/forward")
    # suggestion box
    texts = [("receptionist", "Please add a button to repeat the last token slip print."), ("nurse", "Vitals screen should remember the last weight for follow-up patients."),
             ("doctor", "Allow copying yesterday's prescription as a starting point."), ("pharmacy", "Show expiry date next to each batch in the dispense screen."),
             ("lab", "Add a print option for a single parameter result.")]
    made = []
    for c in ctxs:
        for role, msg in rng.sample(texts, 2):
            api = (c.apis.get(role) or c.apis["admin"])[0] if role != "doctor" else c.doctors[-1]
            r = api.post("/suggestions", {"message": msg})
            if r:
                made.append(r["id"])
    for sid in made[:4]:
        sa_api.post(f"/suggestions/{sid}/replies", {"message": "Thanks, this is on our list for the next update."})