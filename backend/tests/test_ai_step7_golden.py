"""Step 7: the golden set runs before every push; the correction log holds no patient identity."""
from app.models.consultation import AICorrection, Consultation
from app.services.corrections import log_changes, snapshot
from evaluation.golden import CASES, LANGS
from evaluation.run import grade, scorecard
from plan_helpers import plan_kwargs


def test_golden_set_scorecard():
    lines, passed = scorecard(CASES)
    assert passed, "\n".join(lines)


def test_golden_set_is_broad_enough():
    assert len(CASES) >= 80 and len({c["id"] for c in CASES}) == len(CASES)
    assert {c["lang"] for c in CASES} == set(LANGS)


def test_scorecard_catches_critical_errors():
    case = {"m": ["Amlodipine||||STOP"], "red": "x", "cc": "no fever"}
    note = {"medicines": [], "red_flags": "", "chief_complaint": "fever", "vitals": {}}
    found = " ".join(m for _, _, m in grade(case, note, []) if m)
    assert "lost stop" in found and "red_flags" in found and "negation" in found


def test_corrections_are_logged_without_identity(db, make_hospital, make_user, make_patient):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "consultation"))
    doc, p = make_user(h, "doctor"), make_patient(h)
    c = Consultation(patient_id=p.id, doctor_id=doc.id, diagnosis="Gastritis", medicines="[]", tests="[]")
    db.add(c)
    db.commit()
    c.ai_note = snapshot(c)
    c.diagnosis = f"GERD for {p.name}"
    log_changes(db, c, h.id, "consultation", p.name, p.phone)
    db.commit()
    row = db.query(AICorrection).one()
    assert row.field == "diagnosis" and row.ai_value == "Gastritis" and p.name not in row.doctor_value
    assert not c.ai_note and not hasattr(row, "patient_id")