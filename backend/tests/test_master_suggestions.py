from tests.plan_helpers import plan_kwargs


def test_master_lists_never_carry_rates_and_only_clinic_basic_hides_them(client, db, make_hospital, make_user, auth_headers):
    basic = make_user(make_hospital(**plan_kwargs(db, "clinic", "basic")), "doctor")
    res = client.get("/patients/master-suggestions", headers=auth_headers(basic))
    assert res.status_code == 200
    assert "price" not in res.text

    other = make_user(make_hospital("Other", **plan_kwargs(db, "hospital", "consultation")), "doctor")
    assert res.json()["hide_rates"] is True
    res = client.get("/patients/master-suggestions", headers=auth_headers(other))
    assert res.status_code == 200 and res.json()["hide_rates"] is False and "price" not in res.text