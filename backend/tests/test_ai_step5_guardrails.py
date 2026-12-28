"""Step 5: nothing untraceable survives, one spoken test is one entry, lost safety lines are flagged."""
import pytest

from app.models.master_test import MasterTest
from app.models.test_catalog import TestCatalogItem
from app.utils import guardrails
from app.utils.test_match import dedupe, finalize
from plan_helpers import plan_kwargs


def _note(**kw):
    return {"medicines": [], "tests": [], "vitals": {}, **kw}


def _med(name, **kw):
    return {"name": name, "brand_name": "", "dosage": "", "frequency": "", "duration": "", "action": "NEW", **kw}


def test_unspoken_medicine_test_dose_and_vital_are_removed():
    note = _note(medicines=[_med("Paracetamol", brand_name="Dolo-650", dosage="650 mg", duration="5 days"),
                            _med("Azithromycin")],
                 tests=["CBC", "Malaria antigen"], vitals={"bp": "120/80"})
    attention = guardrails.apply(note, "Dolo 650 SOS. get CBC done", {})
    assert [m["name"] for m in note["medicines"]] == ["Paracetamol"]
    assert note["medicines"][0]["dosage"] == "650 mg" and note["medicines"][0]["duration"] == ""
    assert note["tests"] == ["CBC"] and note["vitals"]["bp"] == ""
    assert any("Azithromycin" in a for a in attention) and any("Malaria" in a for a in attention)


def test_heart_failure_dictation_loses_nothing():
    said = ("diabetes 10 years, hypertension 5 years. metformin 500 morning and evening, amlodipine 5 mg. "
            "allergic to penicillin. GERD, suspected heart failure. ECG, 2D echo, CBC, HbA1c, kidney function test, "
            "lipid profile, chest X-ray. stop amlodipine, start telmisartan 40 mg once in the morning, "
            "pantoprazole 40 mg empty stomach 15 days, domperidone 10 mg before meals twice a day for 5 days, "
            "continue metformin. follow up in 7 days with reports. come to the ER immediately if severe chest pain")
    tests = ["ECG", "2D Echo", "CBC", "HbA1c", "KFT", "Lipid profile", "Chest X-ray"]
    note = _note(tests=list(tests), diagnosis="GERD, suspected heart failure", allergies="penicillin",
                 red_flags="Come to the ER immediately if severe chest pain", medicines=[
                     _med("Amlodipine", action="STOP"), _med("Telmisartan", dosage="40 mg", frequency="morning"),
                     _med("Pantoprazole", dosage="40 mg", duration="15 days"),
                     _med("Domperidone", dosage="10 mg", duration="5 days"), _med("Metformin", action="CONTINUE")])
    assert guardrails.apply(note, said, {}) == []
    assert len(note["medicines"]) == 5 and note["tests"] == tests and dedupe(tests, said) == tests


def test_spoken_numbers_count():
    assert {145.0, 90.0} <= guardrails.numbers("BP one forty five over ninety")
    assert 250.0 in guardrails.numbers("two hundred and fifty mg")
    note = _note(medicines=[_med("Telmisartan", dosage="40 mg", duration="14 days")])
    guardrails.apply(note, "telmisartan forty mg for two weeks", {})
    assert note["medicines"][0]["dosage"] == "40 mg" and note["medicines"][0]["duration"] == "14 days"


@pytest.mark.parametrize("transcript,missing", [
    ("come to the ER immediately if chest pain", "emergency warning"), ("stop amlodipine", "stop instruction"),
    ("she is allergic to penicillin", "allergy")])
def test_lost_safety_lines_are_flagged(transcript, missing):
    assert any(missing in a for a in guardrails.apply(_note(), transcript, {}))


def test_flipped_negation_and_unusual_unit_are_flagged():
    note = _note(chief_complaint="Fever and cough", medicines=[_med("Levothyroxine", dosage="50 mg")])
    text = " ".join(guardrails.apply(note, "cough, no fever. levothyroxine 50", {}))
    assert "No fever" in text and "Unusual dose" in text


def test_native_script_is_flagged_not_deleted():
    note = _note(medicines=[_med("Metformin")])
    attention = guardrails.apply(note, "मेटफॉर्मिन पाँच सौ सुबह शाम", {})
    assert len(note["medicines"]) == 1 and attention


def test_one_spoken_test_is_one_entry():
    assert dedupe(["Dengue NS1 antigen", "Dengue"], "get dengue NS1 antigen") == ["Dengue NS1 antigen"]
    assert dedupe(["NS1 antigen dengue", "Dengue"], "NS1 antigen for dengue") == ["NS1 antigen dengue"]
    assert len(dedupe(["Dengue NS1 antigen", "Dengue"], "dengue NS1 antigen and also dengue")) == 2


def test_hospital_list_then_master_then_as_spoken(db, make_hospital):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic"))
    db.add_all([TestCatalogItem(hospital_id=h.id, name="Complete Blood Count (CBC)", fee=300),
                TestCatalogItem(hospital_id=h.id, name="Dengue", fee=500),
                TestCatalogItem(hospital_id=h.id, name="Chest X-Ray", fee=400),
                MasterTest(name="Lipid Profile")])
    db.commit()
    said = "CBC, lipid profile, dengue NS1 antigen and chest x-ray"
    rows, _ = finalize(db, h.id, ["CBC", "lipid profile", "Dengue NS1 antigen", "chest x-ray"], said)
    assert [(r["test_name"], r["fee"]) for r in rows] == [
        ("Complete Blood Count (CBC)", 300), ("Lipid Profile", None), ("Dengue NS1 antigen", None), ("chest x-ray", None)]