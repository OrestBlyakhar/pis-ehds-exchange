"""PIS-35. Дослідницький знімок: псевдонім, CSV, відмова якщо пацієнтів менше ніж 5."""

import os
from datetime import date
from uuid import uuid4

from app.research_build import (
    RESOURCE_FOR,
    apply_cohort_filter,
    build_rows,
    snapshot_meta,
    threshold_result,
    to_csv,
)

CODE_SYSTEMS = {
    "AllergyIntolerance": "https://pis.local/allergy",
    "Condition": "http://hl7.org/fhir/sid/icd-10",
    "MedicationStatement": "http://www.whocc.no/atc",
    "Observation": "http://loinc.org",
}


def _secret():
    return os.environ.get("PSEUDONYM_SECRET", "").strip()


def _audit(connection, actor, permit_id, result, reason, patient_count):
    connection.execute(
        """
        INSERT INTO clinical.audit_events (
            id, time_utc, actor_id, role, organization_id, action, purpose,
            permit_id, result, reason, correlation_id, break_glass
        ) VALUES (%s, now(), %s, %s, %s, 'research.snapshot', 'RESEARCH', %s, %s, %s, %s, false)
        """,
        (
            uuid4(),
            actor.get("id"),
            actor.get("role"),
            actor.get("organization_id"),
            permit_id,
            result,
            f"{reason};patients={patient_count}",
            uuid4(),
        ),
    )


def _deny(result, reason):
    body = {"result": result, "reason": reason, "csv": None, "patient_count": 0}
    body.update(snapshot_meta())
    return body


def _code_only(resource, raw):
    if not raw or "|" not in raw:
        return None
    system, code = raw.split("|", 1)
    if system != CODE_SYSTEMS[resource] or not code:
        return None
    return code


def _facts(connection, patient_id, categories):
    facts = []
    if "алергії" in categories:
        rows = connection.execute(
            "SELECT code FROM clinical.allergy_intolerances WHERE patient_id = %s",
            (patient_id,),
        ).fetchall()
        for (raw,) in rows:
            code = _code_only("AllergyIntolerance", raw)
            if code:
                facts.append((RESOURCE_FOR["алергії"], code))
    if "стани" in categories:
        rows = connection.execute(
            "SELECT code FROM clinical.conditions WHERE patient_id = %s",
            (patient_id,),
        ).fetchall()
        for (raw,) in rows:
            code = _code_only("Condition", raw)
            if code:
                facts.append((RESOURCE_FOR["стани"], code))
    if "ліки" in categories:
        rows = connection.execute(
            "SELECT medication_code FROM clinical.medication_statements WHERE patient_id = %s",
            (patient_id,),
        ).fetchall()
        for (raw,) in rows:
            code = _code_only("MedicationStatement", raw)
            if code:
                facts.append((RESOURCE_FOR["ліки"], code))
    if "спостереження" in categories:
        rows = connection.execute(
            """
            SELECT code FROM clinical.observations
            WHERE patient_id = %s AND status <> 'cancelled'
            """,
            (patient_id,),
        ).fetchall()
        for (raw,) in rows:
            code = _code_only("Observation", raw)
            if code:
                facts.append((RESOURCE_FOR["спостереження"], code))
    return facts


def _load_cohort(connection, categories):
    rows = connection.execute(
        """
        SELECT p.id, p.gender, p.birth_date
        FROM clinical.patients p
        JOIN clinical.consents c ON c.patient_id = p.id
        WHERE p.active
          AND c.purpose = 'research'
          AND c.status = 'active'
          AND c.categories @> %s::text[]
        """,
        (list(categories),),
    ).fetchall()
    patients = []
    for row in rows:
        patients.append(
            {
                "id": row[0],
                "gender": row[1],
                "birth_date": row[2],
                "facts": _facts(connection, row[0], categories),
            }
        )
    return patients


def research_snapshot(connection, actor, permit_id, on=None):
    if not actor.get("active") or actor.get("role") != "RES":
        return _deny("deny", "researcher_only")
    secret = _secret()
    if not secret:
        return _deny("unavailable", "pseudonym_secret_unset")
    permit = connection.execute(
        """
        SELECT researcher_id, status, expires_at, categories, cohort_filter
        FROM clinical.permits
        WHERE id = %s
        """,
        (permit_id,),
    ).fetchone()
    if permit is None or str(permit[0]) != str(actor["id"]) or permit[1] != "approved" or permit[2] < date.today():
        _audit(connection, actor, permit_id, "deny", "permit_rejected", 0)
        return _deny("deny", "permit_rejected")
    stored = connection.execute(
        "SELECT csv_text, patient_count FROM clinical.research_snapshots WHERE permit_id = %s",
        (permit_id,),
    ).fetchone()
    if stored is not None:
        _audit(connection, actor, permit_id, "repeat", "same_file", stored[1])
        body = {
            "result": "repeat",
            "reason": "same_file",
            "csv": stored[0],
            "patient_count": stored[1],
        }
        body.update(snapshot_meta())
        return body
    patients, filter_problem = apply_cohort_filter(
        _load_cohort(connection, list(permit[3])),
        permit[4],
    )
    if filter_problem:
        _audit(connection, actor, permit_id, "deny", filter_problem, 0)
        return _deny("deny", filter_problem)
    outcome = threshold_result([patient["id"] for patient in patients])
    if outcome == "denied_small_cell":
        _audit(connection, actor, permit_id, "denied_small_cell", "group_below_5", len(patients))
        body = _deny("denied_small_cell", "group_below_5")
        body["patient_count"] = len({patient["id"] for patient in patients})
        return body
    moment = on or date.today()
    rows = build_rows(patients, permit_id, secret, moment)
    csv_text = to_csv(rows)
    for patient in patients:
        connection.execute(
            """
            INSERT INTO vault.pseudonyms (id, permit_id, patient_id, value)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (permit_id, patient_id) DO NOTHING
            """,
            (uuid4(), permit_id, patient["id"], _value(secret, permit_id, patient["id"])),
        )
    count = len({patient["id"] for patient in patients})
    connection.execute(
        """
        INSERT INTO clinical.research_snapshots (id, permit_id, csv_text, patient_count)
        VALUES (%s, %s, %s, %s)
        """,
        (uuid4(), permit_id, csv_text, count),
    )
    _audit(connection, actor, permit_id, "allow", "snapshot_written", count)
    body = {
        "result": "allow",
        "reason": "snapshot_written",
        "csv": csv_text,
        "patient_count": count,
    }
    body.update(snapshot_meta())
    return body


def _value(secret, permit_id, patient_id):
    from app.research_build import pseudonym

    return pseudonym(secret, permit_id, patient_id)
