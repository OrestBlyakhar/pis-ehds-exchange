import os
import uuid

import bcrypt
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import apply_schema, connect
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


def insert_fixture(connection, consent_categories):
    organization_id = uuid.uuid4()
    other_org = uuid.uuid4()
    user_id = uuid.uuid4()
    patient_id = uuid.uuid4()
    password_hash = bcrypt.hashpw(b"local-test-password", bcrypt.gensalt()).decode("utf-8")
    connection.execute(
        "INSERT INTO clinical.organizations (id, name, kind) VALUES (%s, %s, 'facility'), (%s, %s, 'laboratory')",
        (organization_id, "Заклад отримувач", other_org, "Лабораторія"),
    )
    connection.execute(
        """
        INSERT INTO clinical.users (id, email, password_hash, role, organization_id, active)
        VALUES (%s, %s, %s, 'DOC', %s, true)
        """,
        (user_id, "doctor@example.test", password_hash, organization_id),
    )
    connection.execute(
        """
        INSERT INTO clinical.patients (
            id, identifier, active, family_name, given_name, gender, birth_date, managing_organization_id
        ) VALUES (%s, 'synthetic-1', true, 'Тест', 'Пацієнт', 'unknown', '1990-01-01', %s)
        """,
        (patient_id, other_org),
    )
    connection.execute(
        """
        INSERT INTO clinical.episodes (id, patient_id, organization_id, active)
        VALUES (%s, %s, %s, true)
        """,
        (uuid.uuid4(), patient_id, organization_id),
    )
    if consent_categories:
        connection.execute(
            """
            INSERT INTO clinical.consents (id, patient_id, purpose, categories, status)
            VALUES (%s, %s, 'treatment', %s, 'active')
            """,
            (uuid.uuid4(), patient_id, consent_categories),
        )
    connection.commit()
    return {"email": "doctor@example.test", "patient_id": str(patient_id)}


def test_audit_update_and_delete_are_rejected():
    with connect() as connection:
        event_id = uuid.uuid4()
        connection.execute(
            """
            INSERT INTO clinical.audit_events (id, time_utc, action, result)
            VALUES (%s, now(), 'check', 'deny')
            """,
            (event_id,),
        )
        connection.commit()
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute("UPDATE clinical.audit_events SET result = 'allow' WHERE id = %s", (event_id,))
        connection.rollback()
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute("DELETE FROM clinical.audit_events WHERE id = %s", (event_id,))
        connection.rollback()


def test_app_role_cannot_read_hmac_secret():
    with connect() as connection:
        secret_reader = connection.execute(
            """
            SELECT has_table_privilege('pis_app', 'vault.hmac_secrets', 'SELECT')
            """
        ).fetchone()[0]
        update_audit = connection.execute(
            """
            SELECT has_table_privilege('pis_app', 'clinical.audit_events', 'UPDATE')
            """
        ).fetchone()[0]
        delete_audit = connection.execute(
            """
            SELECT has_table_privilege('pis_app', 'clinical.audit_events', 'DELETE')
            """
        ).fetchone()[0]
    assert secret_reader is False
    assert update_audit is False
    assert delete_audit is False


def test_login_and_check_use_consent_not_only_role():
    with connect() as connection:
        created = insert_fixture(connection, ["алергії"])
    client = TestClient(app)
    denied_login = client.post("/auth/login", json={"email": created["email"], "password": "wrong"})
    assert denied_login.status_code == 401
    logged_in = client.post(
        "/auth/login",
        json={"email": created["email"], "password": "local-test-password"},
    )
    assert logged_in.status_code == 200
    token = logged_in.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    checked = client.post(
        "/access/check",
        headers=headers,
        json={"patient_id": created["patient_id"], "purpose": "TREAT", "categories": ["алергії", "ліки"]},
    )
    body = checked.json()
    assert body["result"] == "partial"
    assert body["categories_allowed"] == ["алергії"]
    assert body["categories_denied"] == ["ліки"]
    assert body["clinical_body"] is False
    assert "family_name" not in body
    assert "identifier" not in body


def test_health_ok():
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
