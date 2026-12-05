"""PIS-42. Пацієнт бачить лише свої події. DG бачить усі. Секрет HMAC не віддається."""

from uuid import uuid4


def _own_patient(connection, actor):
    row = connection.execute(
        "SELECT patient_id FROM clinical.patient_accounts WHERE user_id = %s",
        (actor["id"],),
    ).fetchone()
    if row is None:
        return None
    return row[0]


def read_audit(connection, actor):
    if not actor.get("active"):
        return {"result": "deny", "reason": "inactive", "clinical_body": False}
    role = actor.get("role")
    if role == "PAT":
        patient_id = _own_patient(connection, actor)
        if patient_id is None:
            return {"result": "deny", "reason": "not_own_patient", "clinical_body": False}
        rows = connection.execute(
            """
            SELECT a.time_utc, a.role, o.name, a.purpose, a.result
            FROM clinical.audit_events a
            LEFT JOIN clinical.organizations o ON o.id = a.organization_id
            WHERE a.patient_id = %s
            ORDER BY a.time_utc
            """,
            (patient_id,),
        ).fetchall()
        scope = "own"
    elif role == "DG":
        rows = connection.execute(
            """
            SELECT a.time_utc, a.role, o.name, a.purpose, a.result, a.patient_id, a.action
            FROM clinical.audit_events a
            LEFT JOIN clinical.organizations o ON o.id = a.organization_id
            ORDER BY a.time_utc
            """
        ).fetchall()
        scope = "all"
    else:
        return {"result": "deny", "reason": "audit_not_for_role", "clinical_body": False}
    connection.execute(
        """
        INSERT INTO clinical.audit_events (
            id, time_utc, actor_id, role, organization_id, action, purpose,
            patient_id, result, reason, correlation_id, break_glass
        ) VALUES (%s, now(), %s, %s, %s, 'audit.read', 'AUDIT', %s, 'allow', 'audit_opened', %s, false)
        """,
        (
            uuid4(),
            actor.get("id"),
            role,
            actor.get("organization_id"),
            _own_patient(connection, actor) if role == "PAT" else None,
            uuid4(),
        ),
    )
    events = []
    for row in rows:
        item = {
            "time": row[0].isoformat(),
            "role": row[1],
            "organization": row[2],
            "purpose": row[3],
            "result": row[4],
        }
        if scope == "all":
            item["patient_id"] = None if row[5] is None else str(row[5])
            item["action"] = row[6]
        events.append(item)
    return {"result": "allow", "scope": scope, "events": events, "clinical_body": False}
