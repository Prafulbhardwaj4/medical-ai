"""State and city lists behind the "preselect when there is only one" rule."""
from app.utils.rate_limit import FailureThrottle

from tests.test_pharmacy_public import BASE, make_pharmacy  # noqa: F401  (fixture)


def _states(client):
    return client.get(f"{BASE}/states").json()


def _cities(client, state="Uttar Pradesh"):
    return client.get(f"{BASE}/cities", params={"state": state}).json()


def _move(db, hospital, city, state="Uttar Pradesh"):
    hospital.city, hospital.state = city, state
    db.commit()


def test_one_state_one_city_even_with_different_spelling(client, db, make_pharmacy):  # noqa: F811
    FailureThrottle.reset_all_memory()
    make_pharmacy("demo-one")
    _move(db, make_pharmacy("demo-two"), "bijnor ", "uttar pradesh")
    assert _states(client) == ["Uttar Pradesh"]
    assert _cities(client) == ["Bijnor"]
    res = client.get(BASE, params={"state": "Uttar Pradesh", "city": "Bijnor"}).json()
    assert res["total"] == 2


def test_several_states_and_cities(client, db, make_pharmacy):  # noqa: F811
    make_pharmacy("demo-one")
    _move(db, make_pharmacy("demo-two"), "Meerut")
    _move(db, make_pharmacy("demo-three"), "Patna", "Bihar")
    assert _states(client) == ["Bihar", "Uttar Pradesh"]
    assert _cities(client) == ["Bijnor", "Meerut"]
    assert _cities(client, "Bihar") == ["Patna"]


def test_inactive_pharmacy_adds_no_place(client, db, make_pharmacy):  # noqa: F811
    make_pharmacy("demo-one")
    _move(db, make_pharmacy("demo-two", status="inactive"), "Patna", "Bihar")
    assert _states(client) == ["Uttar Pradesh"]