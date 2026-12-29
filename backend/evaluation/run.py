"""Scorecard for the golden set.

    python -m evaluation.run                 recorded model replies, free, same result every time
    python -m evaluation.run --live          calls the configured LLM and prints tokens and cost
    python -m evaluation.run --live --case hf-complex-dictation --rates 10,25   (Rs per 1M input,output tokens)
"""
import argparse
import asyncio
import json
import re
import sys
from types import SimpleNamespace as NS

from app.services import llm
from app.services.ai_scribe import parse_reply, structure_transcript
from app.services.note_pipeline import process
from app.utils import safety_checks, test_match
from app.utils.patient_context import context_for_ai, not_mentioned
from app.utils.schedules import apply_schedules
from evaluation.golden import CASES, LANGS

TEXT = {"cc": "chief_complaint", "dx": "diagnosis", "ph": "past_history", "cm": "current_medicines",
        "al": "allergies", "adv": "advice", "fu": "followup", "ref": "referral", "nu": "nurse_instructions",
        "red": "red_flags"}
TARGETS = {"medicines": 98, "tests": 98, "text": 95}
MED_KEYS = ("dosage", "frequency", "duration", "action")


class _Lists:
    """Stands in for the database: the catalogs a case names, nothing else."""
    def __init__(self, **rows):
        self.rows = rows

    def query(self, model):
        return NS(filter=lambda *a: self.rows.get(model.__name__, []))


def med(text):
    name, dose, freq, dur, action = (text.split("|") + [""] * 4)[:5]
    name, _, brand = name.partition("~")
    return {"name": name, "brand_name": brand, "dosage": dose, "frequency": freq, "duration": dur,
            "action": action or "NEW"}


def recorded_reply(case) -> dict:
    want = {k: case[k] for k in (*TEXT, "m", "t", "v") if k in case}
    want.update(case.get("reply", {}))
    noise = case.get("noise", {})
    reply = {TEXT[k]: v for k, v in want.items() if k in TEXT}
    reply["medicines"] = [med(m) for m in want.get("m", []) + noise.get("m", [])]
    reply["tests"] = want.get("t", []) + noise.get("t", [])
    reply["vitals"] = {**want.get("v", {}), **noise.get("v", {})}
    return reply


def _norm(text) -> str:
    return " ".join(re.sub(r"[^\w/]+", " ", str(text or "").lower()).split())


def _same_text(want, got, loose) -> bool:
    w, g = set(_norm(want).split()), set(_norm(got).split())
    return len(w & g) >= 0.6 * len(w) if loose and w else _norm(want) == _norm(got)


def grade(case, note, rows, loose=False) -> list:
    """(category, passed, critical message or None) for every expected or invented item."""
    out = []
    got = {_norm(m["name"]): m for m in note["medicines"]}
    for want in map(med, case.get("m", [])):
        have = got.pop(_norm(want["name"]), None)
        if have is None:
            what = "lost stop instruction" if want["action"] == "STOP" else "medicine missing or wrong"
            out.append(("medicines", False, f"{what}: {want['name']}"))
            continue
        for key in MED_KEYS:
            ok = _same_text(want[key], have.get(key), loose and key in ("frequency", "duration"))
            out.append(("medicines", ok, None if ok else f"{want['name']} {key}: expected '{want[key]}', got '{have.get(key)}'"))
    out += [("medicines", False, f"invented medicine: {m['name']}") for m in got.values()]

    names = {_norm(r["test_name"]): r for r in rows}
    for want in case.get("t", []):
        row = names.pop(_norm(want), None)
        ok = row is not None and row["fee"] == case.get("fees", {}).get(want, row["fee"])
        out.append(("tests", ok, None if ok else f"test missing or wrong price: {want}"))
    out += [("tests", False, f"invented or duplicate test: {r['test_name']}") for r in names.values()]

    for short, field in TEXT.items():
        want, have = case.get(short, ""), note.get(field, "")
        if not want and not have:
            continue
        ok = bool(want) and _same_text(want, have, loose)
        flipped = any(f"no {term}" not in _norm(have) for term in re.findall(r"\bno (\w+)", _norm(want)))
        critical = None
        if flipped:
            critical = f"flipped or lost negation in {field}"
        elif not ok and short in ("al", "red"):
            critical = f"lost or changed {field}"
        elif not want:
            critical = f"invented {field}"
        out.append(("text", ok and not flipped, critical))
    for key, value in {**{k: "" for k in note.get("vitals", {})}, **case.get("v", {})}.items():
        have = note.get("vitals", {}).get(key, "")
        if value or have:
            out.append(("text", value == have, None if value == have else f"vital {key} wrong or invented"))
    return out


def run_case(case, live=False) -> list:
    current = [dict(name=m.split("|")[0], dosage=m.split("|")[1]) for m in case.get("current", [])]
    ctx = {"aliases": {}, "current": current, "last_visit": current, "allergies": [], "history": "", "tests": []}
    if live:
        reply = asyncio.run(structure_transcript(case["said"], context_for_ai(ctx), case["mode"]))
    else:
        reply = parse_reply(json.dumps(recorded_reply(case)))
    note, _ = process(reply, ctx, case["said"])
    catalogs = _Lists(TestCatalogItem=[NS(id=i + 1, name=n, aliases="", fee=f) for i, (n, f) in enumerate(case.get("own", []))],
                      MasterTest=[NS(name=n, aliases="") for n in case.get("master", [])])
    rows, _ = test_match.finalize(catalogs, 0, note["tests"], case["said"])
    results = grade(case, note, rows, loose=live)

    if "sch" in case:
        master = [NS(id=1, generic_name=n, brand_names="", schedule=s, verified=True) for n, s in case["sch"].items()]
        for m in apply_schedules(_Lists(MasterMedicine=master), 0, note["medicines"]):
            ok = m["schedule"] == case["sch"].get(m["name"], m["schedule"])
            results.append(("medicines", ok, None if ok else f"wrong schedule label: {m['name']}"))
    if "warn" in case:
        allergies = [a for a in [note.get("allergies")] if a]
        found = safety_checks.check(note["medicines"], not_mentioned(note["medicines"], ctx), allergies, [], ctx)
        ok = any(case["warn"] in w for w in found)
        results.append(("medicines", ok, None if ok else f"safety warning missing: {case['warn']}"))
    return results


def scorecard(cases, live=False):
    """Returns (printable lines, passed)."""
    by_category, by_lang, critical, failed = {}, {}, [], []
    for case in cases:
        try:
            results = run_case(case, live)
        except Exception as e:  # noqa: BLE001
            results = [("text", False, f"case crashed: {type(e).__name__}")]
        for category, ok, message in results:
            for bucket, key in ((by_category, category), (by_lang, case["lang"])):
                total = bucket.setdefault(key, [0, 0])
                total[0] += ok
                total[1] += 1
            if message:
                critical.append(f"{case['id']}: {message}")
        if not all(ok for _, ok, _ in results):
            failed.append(case["id"])
    lines, passed = [f"Cases: {len(cases)}  failed: {len(failed)}"], not critical
    for title, bucket, target in (("Category", by_category, TARGETS), ("Language", by_lang, {k: 95 for k in LANGS})):
        for key, (good, total) in sorted(bucket.items()):
            percent = 100 * good / total
            passed &= percent >= target[key]
            lines.append(f"{title:8} {key:10} {percent:5.1f}%  ({good}/{total}, target {target[key]}%)")
    lines.append(f"CRITICAL errors: {len(critical)}")
    lines += [f"  - {c}" for c in critical]
    return lines, passed


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--live", action="store_true")
    args.add_argument("--case")
    args.add_argument("--rates", help="Rs per 1M input,output tokens")
    args = args.parse_args()
    cases = [c for c in CASES if not args.case or c["id"] == args.case]
    llm.USAGE.update(prompt_tokens=0, completion_tokens=0)
    lines, passed = scorecard(cases, args.live)
    print("\n".join(lines))
    if args.live:
        used_in, used_out = llm.USAGE["prompt_tokens"], llm.USAGE["completion_tokens"]
        rates = args.rates or ("10,25" if llm.settings.LLM_PROVIDER == "sarvam" else "")
        print(f"Tokens: {used_in} in, {used_out} out")
        if rates:
            rate_in, rate_out = map(float, rates.split(","))
            print(f"Cost: Rs {(used_in * rate_in + used_out * rate_out) / 1e6:.3f} before GST (check current prices)")
    print("PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()