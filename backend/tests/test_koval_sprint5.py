import os
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.db import apply_schema, connect
from app.main import app
from app.research_build import (
    age_group,
    apply_cohort_filter,
    pseudonym,
    threshold_result,
    to_csv,
)
from app.screens import screens_for
from app.seed import LABORATORY, load_demo, patient_id

os.environ.setdefault("AUTH_SECRET", "local-test-secret")
os.environ.setdefault("PSEUDONYM_SECRET", "test-secret-not-production")


def database_available():
    try:
        with connect() as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:
        return False


def test_role_picks_screens():
    assert screens_for("PAT") == ["consent", "audit"]
    assert screens_for("DOC") == ["doctor"]
    assert screens_for("RES") == ["research"]
    assert screens_for("DG") == ["audit"]
    assert screens_for("OTHER") == []


def test_age_group_width_is_five_years():
    assert age_group(date(1990, 6, 1), date(2026, 12, 5)) == "35-39"
    assert age_group(date(2020, 1, 1), date(2026, 12, 5)) == "5-9"


def test_group_under_five_is_refused():
    assert threshold_result(["a", "a", "b", "c", "d"]) == "denied_small_cell"
    assert threshold_result(["a", "b", "c", "d", "e"]) == "allow"


def test_unknown_filter_is_not_dropped():
    patients = [{"id": "1", "gender": "female"}]
    kept, problem = apply_cohort_filter(patients, "organization:source")
    assert kept is None
    assert problem == "unresolved_cohort_filter"


def test_csv_has_pseudonym_and_not_the_disputed_fields():
    secret = "test-secret-not-production"
    value = pseudonym(secret, "permit", "patient")
    assert value == pseudonym(secret, "permit", "patient")
    assert len(value) == 32
    text = to_csv(
        [
            {
                "pseudonym": value,
                "gender": "female",
                "age_group": "30-34",
                "resource": "Condition",
                "code": "J10",
            }
        ]
    )
    header = text.split("\n", 1)[0]
    assert header == "pseudonym,gender,age_group,resource,code"
    assert "organization" not in header
    assert "birthDate" not in header
    assert value in text


@pytest.fixture
def fresh_db():
    if not database_available():
        pytest.skip("локальний PostgreSQL недоступний")
    with connect() as connection:
        connection.execute("DROP SCHEMA IF EXISTS clinical CASCADE")
        connection.execute("DROP SCHEMA IF EXISTS vault CASCADE")
        connection.commit()
        apply_schema(connection)
    yield


def _login(client, email):
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "local-demo-password"},
    )
    assert response.status_code == 200
    body = response.json()
    return body["token"], body["screens"]


def test_seed_has_twelve_patients_two_facilities_and_one_lab(fresh_db):
    with connect() as connection:
        assert load_demo(connection) == "loaded"
        patients = connection.execute("SELECT count(*) FROM clinical.patients").fetchone()[0]
        facilities = connection.execute(
            "SELECT count(*) FROM clinical.organizations WHERE kind = 'facility'"
        ).fetchone()[0]
        labs = connection.execute(
            "SELECT count(*) FROM clinical.organizations WHERE kind = 'laboratory'"
        ).fetchone()[0]
    assert patients == 12
    assert facilities == 2
    assert labs == 1
    assert str(LABORATORY)


def test_withdraw_does_not_delete_audit(fresh_db):
    with connect() as connection:
        load_demo(connection)
    client = TestClient(app)
    token, screens = _login(client, "patient@example.test")
    assert screens == ["consent", "audit"]
    headers = {"Authorization": f"Bearer {token}"}
    granted = client.post(
        "/consent",
        headers=headers,
        json={"purpose": "research", "categories": ["алергії", "стани"]},
    )
    assert granted.json()["result"] in ("granted", "updated")
    with connect() as connection:
        before = connection.execute("SELECT count(*) FROM clinical.audit_events").fetchone()[0]
    withdrawn = client.post("/consent/withdraw", headers=headers, json={"purpose": "research", "categories": []})
    assert withdrawn.json()["result"] == "withdrawn"
    with connect() as connection:
        after = connection.execute("SELECT count(*) FROM clinical.audit_events").fetchone()[0]
        still = connection.execute(
            "SELECT count(*) FROM clinical.audit_events WHERE result = 'granted' OR result = 'updated'"
        ).fetchone()[0]
    assert after > before
    assert still >= 1


def test_research_csv_and_threshold(fresh_db):
    with connect() as connection:
        load_demo(connection)
    client = TestClient(app)
    token, screens = _login(client, "researcher@example.test")
    assert screens == ["research"]
    headers = {"Authorization": f"Bearer {token}"}
    narrow = client.post(
        "/exchange/research",
        headers=headers,
        json={"permit_id": "40000000-0000-4000-8000-000000000002"},
    )
    assert narrow.json()["result"] == "denied_small_cell"
    assert narrow.json()["csv"] is None
    broad = client.post(
        "/exchange/research",
        headers=headers,
        json={"permit_id": "40000000-0000-4000-8000-000000000001"},
    )
    body = broad.json()
    assert body["result"] == "allow"
    assert body["patient_count"] >= 5
    assert body["date_generalization"] == "unresolved"
    assert body["organization_code_in_snapshot"] == "unresolved"
    assert "pseudonym" in body["csv"].split("\n", 1)[0]
    repeat = client.post(
        "/exchange/research",
        headers=headers,
        json={"permit_id": "40000000-0000-4000-8000-000000000001"},
    )
    assert repeat.json()["result"] == "repeat"
    assert repeat.json()["csv"] == body["csv"]
    with connect() as connection:
        secrets = connection.execute("SELECT count(*) FROM vault.hmac_secrets").fetchone()[0]
    assert secrets == 0


def test_patient_audit_hides_other_patients(fresh_db):
    with connect() as connection:
        load_demo(connection)
    client = TestClient(app)
    doctor, _ = _login(client, "doctor@example.test")
    client.post(
        "/exchange/treatment",
        headers={"Authorization": f"Bearer {doctor}"},
        json={"patient_id": patient_id(2), "purpose": "TREAT", "categories": ["алергії", "стани"]},
    )
    patient, screens = _login(client, "patient@example.test")
    assert "audit" in screens
    own = client.get("/audit", headers={"Authorization": f"Bearer {patient}"})
    assert own.json()["scope"] == "own"
    assert own.json()["events"] == [] or all("patient_id" not in event for event in own.json()["events"])
    governor, gscreens = _login(client, "governor@example.test")
    assert gscreens == ["audit"]
    all_events = client.get("/audit", headers={"Authorization": f"Bearer {governor}"})
    assert all_events.json()["scope"] == "all"
    assert len(all_events.json()["events"]) >= 1


def test_doctor_seed_shows_allow_partial_and_deny(fresh_db):
    with connect() as connection:
        load_demo(connection)
    client = TestClient(app)
    token, screens = _login(client, "doctor@example.test")
    assert screens == ["doctor"]
    headers = {"Authorization": f"Bearer {token}"}

    def ask(number, categories, purpose="TREAT", reason=None):
        return client.post(
            "/exchange/treatment",
            headers=headers,
            json={"patient_id": patient_id(number), "purpose": purpose, "categories": categories, "reason": reason},
        ).json()

    assert ask(1, ["алергії"])["result"] == "allow"
    partial = ask(2, ["алергії", "стани"])
    assert partial["result"] == "partial"
    assert partial["categories_denied"] == ["стани"]
    assert ask(3, ["алергії"])["result"] == "deny"
    emergency = ask(1, ["спостереження"], purpose="EMERG", reason="навчальна причина")
    assert emergency["result"] == "break_glass"
    assert emergency["observation_included"] is False
