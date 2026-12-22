"""The day-by-day loop."""
import random
from datetime import timedelta

from . import clock, setup, ipd, clinical, online
from .flows import Sim

# average OPD visits per day: (clinic, nursing_home, hospital)
VISITS = {"clinic": (3, 6), "nursing_home": (4, 7), "hospital": (6, 10)}


def present_doctors(ctx, rng, day):
    """Each doctor takes an occasional day off; the admin (main doctor) always works."""
    skip = set()
    for i, row in enumerate(ctx.doctor_rows):
        if i and rng.random() < .1:
            skip.add(row.id)
    return skip


def run_day(S, ctxs, day, today):
    rng = S.rng
    for ctx in ctxs:
        if ctx.plan_start.date() + timedelta(days=3) > day.date():
            continue
        clock.set_time(day.replace(hour=8, minute=30))
        skip = present_doctors(ctx, rng, day)
        # Sunday: only the on-call doctor and a skeleton visit load
        sunday = day.weekday() == 6
        setup.mark_attendance(S.db, ctx, day, skip_ids=skip)
        lo, hi = VISITS[ctx.facility]
        n = rng.randint(max(lo // 3, 1), max(hi // 3, 2)) if sunday else rng.randint(lo, hi)
        docs_present = [i for i, r in enumerate(ctx.doctor_rows) if r.id not in skip]
        ctx.present_ids = {r.id for r in ctx.doctor_rows if r.id not in skip}
        if day.weekday() == 0 or not getattr(ctx, "slots_ready", False):
            online.save_slot_templates(S, ctx, day)
            ctx.slots_ready = True
        clock.set_time(day.replace(hour=9, minute=rng.randint(0, 20)))
        seen = set()
        for _ in range(n):
            person = pick_person(S, ctx, day, seen)
            if person is None:
                continue
            seen.add(id(person))
            clock.tick(minutes=rng.randint(6, 22))
            if clock.now().hour >= 18:
                clock.set_time(day.replace(hour=17, minute=rng.randint(0, 40)))
            followup = ctx.id in person.reg and rng.random() < .35
            has_beds = bool(getattr(ctx, "wards", None))
            di = rng.choice(docs_present)
            if has_beds and rng.random() < (.12 if ctx.facility == "hospital" else .09) and ctx.active_admissions.__len__() < 8:
                row = rng.choice(clinical.ADMISSION_REASONS)
                info = S.opd_visit(ctx, person, di, admit_reason=row[0])
                if info:
                    ipd.admit(S, ctx, info, row)
            else:
                others = [i for i in docs_present if i != di and i != 0]
                refer = rng.choice(others) if others and rng.random() < .07 else None
                S.opd_visit(ctx, person, di, followup=followup, refer_to_idx=refer)
        if not sunday:
            n_online = rng.randint(1, 2) if ctx.facility == "clinic" else rng.randint(2, 4)
            for _ in range(n_online):
                cand = [p for p in S.persons if ctx.id in p.reg and id(p) not in seen and p not in {st["person"] for st in ctx.active_admissions}
                        and p.last_visit.get(ctx.id) is not None and p.last_visit[ctx.id] < day.date()]
                if cand:
                    p = rng.choice(cand)
                    seen.add(id(p))
                    online.book_and_visit(S, ctx, p, day)
        if getattr(ctx, "wards", None):
            ipd.ward_round(S, ctx, day, today)


def pick_person(S, ctx, day, seen):
    rng = S.rng
    admitted = {st["person"] for st in ctx.active_admissions}
    pool_here = [p for p in S.persons if ctx.id in p.reg and id(p) not in seen and p not in admitted
                 and (p.last_visit.get(ctx.id) is None or p.last_visit[ctx.id] < day.date())]
    pool_elsewhere = [p for p in S.persons if ctx.id not in p.reg and id(p) not in seen and p.reg
                      and any(h in S.nearby.get(ctx.id, ()) for h in p.reg)]
    r = rng.random()
    if pool_here and r < .42:
        return rng.choice(pool_here)
    if pool_elsewhere and r < .56:
        return rng.choice(pool_elsewhere)
    if S.persons and r < .64:
        return S.family_member(rng.choice(S.persons))
    return S.new_person()