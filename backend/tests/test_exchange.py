import os
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import app_database_url, apply_schema, connect
from app.main import app

os.environ.setdefault("AUTH_SECRET", "local-test-secret")


def database_available():
    try:
        with connect() as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not database_available(), reason="локальний PostgreSQL недоступний")


def setup_function():
    with connect() as connection:
        connection.execute("DROP SCHEMA IF EXISTS clinical CASCADE")
        connection.execute("DROP SCHEMA IF EXISTS vault CASCADE")
        connection.commit()
        apply_schema(connection)


def seed(consent_categories, *, code="https://pis.local/allergy|peanut", recorded=None, identifier="synthetic-1", active=True):
    if recorded is None:
        recorded = datetime.now(timezone.utc) - timedelta(days=2)
    organization_id = uuid.uuid4()
    source_id = uuid.uuid4()
    user_id = uuid.uuid4()
    patient_id = uuid.uuid4()
    password_hash = bcrypt.hashpw(b"local-test-password", bcrypt.gensalt()).decode("utf-8")
    with connect() as connection:
        connection.execute(
            "INSERT INTO clinical.organizations (id, name, kind) VALUES (%s, %s, 'facility'), (%s, %s, 'laboratory')",
            (organization_id, "Заклад отримувач", source_id, "Лабораторія"),
        )
        connection.execute(
            """
            INSERT INTO clinical.users (id, email, password_hash, role, organization_id, active)
            VALUES (%s, 'doctor@example.test', %s, 'DOC', %s, true)
            """,
            (user_id, password_hash, organization_id),
        )
        connection.execute(
            """
            INSERT INTO clinical.patients (
                id, identifier, active, family_name, given_name, gender, birth_date, managing_organization_id
            ) VALUES (%s, %s, %s, 'Тест', 'Пацієнт', 'unknown', '1990-01-01', %s)
            """,
            (patient_id, identifier, active, source_id),
        )
        connection.execute(
            """
            INSERT INTO clinical.episodes (id, patient_id, organization_id, active)
            VALUES (%s, %s, %s, true)
            """,
            (uuid.uuid4(), patient_id, organization_id),
        )
        if consent_categories is not None:
            connection.execute(
                """
                INSERT INTO clinical.consents (id, patient_id, purpose, categories, status)
                VALUES (%s, %s, 'treatment', %s, 'active')
                """,
                (uuid.uuid4(), patient_id, consent_categories),
            )
        connection.execute(
            """
            INSERT INTO clinical.allergy_intolerances (
                id, patient_id, clinical_status, verification_status, category, criticality, code, recorded_date
            ) VALUES (%s, %s, 'active', 'confirmed', 'food', 'low', %s, %s)
            """,
            (uuid.uuid4(), patient_id, code, recorded),
        )
        connection.execute(
            """
            INSERT INTO clinical.observations (
                id, patient_id, status, category, code, effective_at, value_quantity, value_unit
            ) VALUES (%s, %s, 'final', 'laboratory', 'http://loinc.org|718-7', %s, 12, 'g/dL')
            """,
            (uuid.uuid4(), patient_id, recorded),
        )
        connection.commit()
    return str(patient_id)


def token(client):
    response = client.post(
        "/auth/login",
        json={"email": "doctor@example.test", "password": "local-test-password"},
    )
    assert response.status_code == 200
    return response.json()["token"]


def exchange(client, patient_id, purpose="TREAT", categories=None, reason=None):
    return client.post(
        "/exchange/treatment",
        headers={"Authorization": f"Bearer {token(client)}"},
        json={
            "patient_id": patient_id,
            "purpose": purpose,
            "categories": categories or ["алергії"],
            "reason": reason,
        },
    )


def test_allow_returns_bundle_and_one_audit_row():
    patient_id = seed(["алергії"])
    client = TestClient(app)
    response = exchange(client, patient_id)
    body = response.json()
    assert response.status_code == 200
    assert body["result"] == "allow"
    assert body["clinical_body"] is True
    assert body["bundle"]["resourceType"] == "Bundle"
    assert body["bundle"]["type"] == "collection"
    assert body["correlation_id"]
    types = [entry["resource"]["resourceType"] for entry in body["bundle"]["entry"]]
    assert types == ["Patient", "AllergyIntolerance"]
    with connect() as connection:
        row = connection.execute(
            "SELECT result, correlation_id FROM clinical.audit_events"
        ).fetchone()
    assert row[0] == "allow"
    assert str(row[1]) == body["correlation_id"]


def test_missing_consent_writes_deny_without_bundle():
    patient_id = seed([])
    response = exchange(TestClient(app), patient_id)
    body = response.json()
    assert body["result"] == "deny"
    assert body["clinical_body"] is False
    assert "bundle" not in body
    with connect() as connection:
        result = connection.execute("SELECT result FROM clinical.audit_events").fetchone()[0]
    assert result == "deny"


def test_partial_consent_omits_the_other_category():
    patient_id = seed(["алергії"])
    response = exchange(TestClient(app), patient_id, categories=["алергії", "ліки"])
    body = response.json()
    assert body["result"] == "partial"
    types = [entry["resource"]["resourceType"] for entry in body["bundle"]["entry"]]
    assert "MedicationStatement" not in types
    assert "AllergyIntolerance" in types


def test_emergency_does_not_include_observations():
    patient_id = seed([])
    response = exchange(
        TestClient(app),
        patient_id,
        purpose="EMERG",
        categories=["алергії", "спостереження"],
        reason="гостра реакція",
    )
    body = response.json()
    assert body["result"] == "break_glass"
    assert body["observation_included"] is False
    assert body["observation_scope"] == "unresolved"
    types = [entry["resource"]["resourceType"] for entry in body["bundle"]["entry"]]
    assert "Observation" not in types
    assert "AllergyIntolerance" in types
    with connect() as connection:
        flag = connection.execute("SELECT break_glass FROM clinical.audit_events").fetchone()[0]
    assert flag is True


def test_future_date_rejects_without_bundle():
    patient_id = seed(["алергії"], recorded=datetime.now(timezone.utc) + timedelta(days=1))
    body = exchange(TestClient(app), patient_id).json()
    assert body["result"] == "rejected_quality"
    assert body["reason"] == "future_date"
    assert body["clinical_body"] is False
    assert "bundle" not in body


def test_old_record_stays_with_stale_tag():
    patient_id = seed(["алергії"], recorded=datetime.now(timezone.utc) - timedelta(days=400))
    body = exchange(TestClient(app), patient_id).json()
    assert body["quality"] == "stale"
    allergy = body["bundle"]["entry"][1]["resource"]
    assert allergy["meta"]["tag"][0]["code"] == "stale"


def test_unknown_code_system_rejects_exchange():
    patient_id = seed(["алергії"], code="http://example.invalid/codes|x")
    body = exchange(TestClient(app), patient_id).json()
    assert body["result"] == "rejected_quality"
    assert body["reason"] == "unknown_code_system"
    assert "bundle" not in body


def test_app_role_cannot_update_or_delete_audit():
    patient_id = seed(["алергії"])
    exchange(TestClient(app), patient_id)
    with psycopg.connect(app_database_url()) as connection:
        event_id = connection.execute("SELECT id FROM clinical.audit_events").fetchone()[0]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "UPDATE clinical.audit_events SET result = 'allow' WHERE id = %s",
                (event_id,),
            )
        connection.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("DELETE FROM clinical.audit_events WHERE id = %s", (event_id,))
        connection.rollback()


def test_no_bundle_when_audit_insert_is_forbidden():
    patient_id = seed(["алергії"])
    with connect() as connection:
        connection.execute("REVOKE INSERT ON clinical.audit_events FROM pis_app")
        connection.commit()
    try:
        response = exchange(TestClient(app), patient_id)
        body = response.json()
        assert response.status_code == 503
        assert body["clinical_body"] is False
        assert "bundle" not in body
    finally:
        with connect() as connection:
            connection.execute("GRANT INSERT ON clinical.audit_events TO pis_app")
            connection.commit()
    with connect() as connection:
        count = connection.execute("SELECT count(*) FROM clinical.audit_events").fetchone()[0]
    assert count == 0
