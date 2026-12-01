import os
import uuid

import jwt
import psycopg
from fastapi.testclient import TestClient

from app.decisions import decide
from app.main import app

DOCTOR = {"role": "DOC", "active": True, "organization_id": "org-1"}


def test_same_role_without_consent_is_denied():
    decision = decide(
        DOCTOR,
        "TREAT",
        ["алергії", "ліки"],
        {"episode_organization_id": "org-1", "consent_categories": [], "reason": None},
    )
    assert decision["result"] == "deny"
    assert decision["reason"] == "no_consent"
    assert decision["clinical_body"] is False


def test_partial_consent_does_not_open_other_categories():
    decision = decide(
        DOCTOR,
        "TREAT",
        ["алергії", "ліки"],
        {
            "episode_organization_id": "org-1",
            "consent_categories": ["алергії"],
            "reason": None,
        },
    )
    assert decision["result"] == "partial"
    assert decision["categories_allowed"] == ["алергії"]
    assert decision["categories_denied"] == ["ліки"]
    assert decision["clinical_body"] is False


def test_doctor_token_cannot_request_research():
    decision = decide(
        DOCTOR,
        "RESEARCH",
        ["алергії"],
        {"episode_organization_id": "org-1", "consent_categories": ["алергії"], "reason": None},
    )
    assert decision["result"] == "deny"
    assert decision["reason"] == "doctor_has_no_research_access"


def test_emergency_does_not_choose_observations():
    decision = decide(
        DOCTOR,
        "EMERG",
        ["алергії", "спостереження"],
        {"episode_organization_id": "org-1", "consent_categories": [], "reason": "гостра реакція"},
    )
    assert decision["result"] == "unresolved"
    assert decision["categories_allowed"] == ["алергії", "стани", "ліки"]
    assert decision["unresolved_categories"] == ["спостереження"]
    assert decision["clinical_body"] is False


def test_access_check_stops_when_database_is_down(monkeypatch):
    os.environ["AUTH_SECRET"] = "local-test-secret"

    def down():
        raise psycopg.OperationalError("postgresql unavailable")

    monkeypatch.setattr("app.main.connect", down)
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "DOC", "organization_id": str(uuid.uuid4())},
        "local-test-secret",
        algorithm="HS256",
    )
    response = TestClient(app).post(
        "/access/check",
        headers={"Authorization": f"Bearer {token}"},
        json={"patient_id": str(uuid.uuid4()), "purpose": "TREAT", "categories": ["алергії"]},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["clinical_body"] is False
    assert "family_name" not in body


def test_emergency_without_reason_is_denied():
    decision = decide(
        DOCTOR,
        "EMERG",
        ["алергії"],
        {"episode_organization_id": "org-1", "consent_categories": [], "reason": "  "},
    )
    assert decision["result"] == "deny"
    assert decision["reason"] == "emergency_reason_required"
