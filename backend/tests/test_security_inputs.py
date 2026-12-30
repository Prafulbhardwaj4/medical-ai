import base64

from app.models.patient_allergy import PatientAllergy


def test_allergy_cannot_be_retracted_by_another_hospital(client, db, make_hospital, make_user, make_patient, auth_headers):
    mine, other = make_hospital("A"), make_hospital("B")
    doctor, outsider = make_user(mine, "doctor"), make_user(other, "doctor")
    patient = make_patient(mine)
    allergy = PatientAllergy(patient_id=patient.id, hospital_id=mine.id, allergen="Penicillin",
                             severity="severe", noted_by=doctor.id)
    db.add(allergy)
    db.commit()
    url = f"/patients/{patient.id}/allergies/{allergy.id}/retract"

    assert client.patch(url, headers=auth_headers(outsider)).status_code == 404
    db.refresh(allergy)
    assert allergy.is_active
    assert client.patch(url, headers=auth_headers(doctor)).status_code == 200


def test_oversized_json_is_refused(client, make_hospital, make_user, auth_headers):
    admin = make_user(make_hospital("A"), "admin")
    r = client.patch("/admin/hospital/details", json={"address": "x" * 800_001}, headers=auth_headers(admin))
    assert r.status_code == 422
    assert r.headers["cache-control"] == "no-store"


def test_logo_must_really_be_an_image(client, make_hospital, make_user, auth_headers):
    admin = make_user(make_hospital("A"), "admin")
    fake = "data:image/png;base64," + base64.b64encode(b"<html>").decode()
    r = client.patch("/admin/hospital/details", json={"logo_base64": fake}, headers=auth_headers(admin))
    assert r.status_code == 400