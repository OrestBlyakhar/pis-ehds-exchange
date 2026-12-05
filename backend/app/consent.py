"""PIS-33. Пацієнт надає і відкликає згоду. Відкликання журнал не стирає."""

from uuid import uuid4

from app.research_build import CATEGORIES

PURPOSES = ("treatment", "research")


def _patient_id(connection, actor):
    if actor.get("role") != "PAT" or not actor.get("active"):
        return None
    row = connection.execute(
        "SELECT patient_id FROM clinical.patient_accounts WHERE user_id = %s",
        (actor["id"],),
    ).fetchone()
    if row is None:
        return None
    return row[0]


def _audit(connection, actor, patient_id, purpose, result, reason):
    connection.execute(
        """
        INSERT INTO clinical.audit_events (
            id, time_utc, actor_id, role, organization_id, action, purpose,
            patient_id, result, reason, correlation_id, break_glass
        ) VALUES (%s, now(), %s, %s, %s, 'consent', %s, %s, %s, %s, %s, false)
        """,
        (
            uuid4(),
            actor.get("id"),
            actor.get("role"),
            actor.get("organization_id"),
            purpose,
            patient_id,
            result,
            reason,
            uuid4(),
        ),
    )


def _clean_categories(categories):
    requested = list(categories or [])
    if not requested or any(item not in CATEGORIES for item in requested):
        return None
    return requested


def grant_consent(connection, actor, purpose, categories):
    patient_id = _patient_id(connection, actor)
    if patient_id is None:
        return {"result": "deny", "reason": "not_own_patient", "clinical_body": False}
    if purpose not in PURPOSES:
        return {"result": "deny", "reason": "unknown_purpose", "clinical_body": False}
    cleaned = _clean_categories(categories)
    if cleaned is None:
        return {"result": "deny", "reason": "categories_required", "clinical_body": False}
    existing = connection.execute(
        """
        SELECT id FROM clinical.consents
        WHERE patient_id = %s AND purpose = %s AND status = 'active'
        """,
        (patient_id, purpose),
    ).fetchone()
    if existing:
        if purpose == "treatment":
            connection.execute(
                """
                UPDATE clinical.consents
                SET categories = %s, valid_until = granted_on + 180
                WHERE id = %s
                """,
                (cleaned, existing[0]),
            )
        else:
            connection.execute(
                "UPDATE clinical.consents SET categories = %s, valid_until = NULL WHERE id = %s",
                (cleaned, existing[0]),
            )
        action = "updated"
    else:
        connection.execute(
            """
            INSERT INTO clinical.consents (id, patient_id, purpose, categories, status, valid_until)
            VALUES (
                %s, %s, %s, %s, 'active',
                CASE WHEN %s = 'treatment' THEN CURRENT_DATE + 180 ELSE NULL END
            )
            """,
            (uuid4(), patient_id, purpose, cleaned, purpose),
        )
        action = "granted"
    _audit(connection, actor, patient_id, purpose, action, "consent_written")
    return {
        "result": action,
        "purpose": purpose,
        "categories": cleaned,
        "clinical_body": False,
    }


def withdraw_consent(connection, actor, purpose):
    patient_id = _patient_id(connection, actor)
    if patient_id is None:
        return {"result": "deny", "reason": "not_own_patient", "clinical_body": False}
    if purpose not in PURPOSES:
        return {"result": "deny", "reason": "unknown_purpose", "clinical_body": False}
    before = connection.execute("SELECT count(*) FROM clinical.audit_events").fetchone()[0]
    updated = connection.execute(
        """
        UPDATE clinical.consents
        SET status = 'withdrawn'
        WHERE patient_id = %s AND purpose = %s AND status = 'active'
        """,
        (patient_id, purpose),
    ).rowcount
    if updated == 0:
        _audit(connection, actor, patient_id, purpose, "deny", "no_active_consent")
        return {"result": "deny", "reason": "no_active_consent", "clinical_body": False}
    _audit(connection, actor, patient_id, purpose, "withdrawn", "consent_withdrawn")
    after = connection.execute("SELECT count(*) FROM clinical.audit_events").fetchone()[0]
    if after < before:
        raise RuntimeError("відкликання стерло журнал")
    return {"result": "withdrawn", "purpose": purpose, "clinical_body": False}


def list_consents(connection, actor):
    patient_id = _patient_id(connection, actor)
    if patient_id is None:
        return {"result": "deny", "reason": "not_own_patient", "clinical_body": False}
    rows = connection.execute(
        """
        SELECT purpose, categories, status
        FROM clinical.consents
        WHERE patient_id = %s AND status = 'active'
        ORDER BY purpose
        """,
        (patient_id,),
    ).fetchall()
    return {
        "result": "allow",
        "consents": [
            {"purpose": row[0], "categories": list(row[1]), "status": row[2]} for row in rows
        ],
        "clinical_body": False,
    }
