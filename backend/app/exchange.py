"""PIS-34 і PIS-36. Видача лікування і рядок аудиту в одній транзакції.

Роль pis_app лише вставляє журнал. Оновлення і видалення їй не видані.
A-07 проти UC-04 не закриваю: спостереження в аварійний Bundle не кладу
і позначаю це як невирішене, а не як остаточне правило.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.db import load_attributes
from app.decisions import decide

CODE_SYSTEMS = {
    "алергії": "https://pis.local/allergy",
    "стани": "http://hl7.org/fhir/sid/icd-10",
    "ліки": "http://www.whocc.no/atc",
    "спостереження": "http://loinc.org",
}
STALE_AFTER = timedelta(days=365)


def treatment_exchange(connection, actor, patient_id, purpose, categories, reason):
    attributes = load_attributes(connection, patient_id)
    attributes["reason"] = reason
    decision = decide(actor, purpose, categories, attributes)
    correlation_id = uuid4()
    emergency = decision["result"] == "unresolved"
    if decision["result"] == "deny":
        _insert_audit(
            connection,
            actor,
            patient_id,
            purpose,
            "deny",
            decision["reason"],
            correlation_id,
            False,
            [],
        )
        return _without_bundle(decision["result"], decision["reason"], correlation_id, emergency)

    patient = connection.execute(
        """
        SELECT id, identifier, active, family_name, given_name, gender, birth_date,
               address_city, managing_organization_id
        FROM clinical.patients
        WHERE id = %s
        """,
        (patient_id,),
    ).fetchone()
    if patient is None or not patient[2] or not (patient[1] or "").strip():
        _insert_audit(
            connection,
            actor,
            patient_id,
            purpose,
            "rejected_quality",
            "missing_identifier",
            correlation_id,
            emergency,
            [],
        )
        return _without_bundle("rejected_quality", "missing_identifier", correlation_id, emergency)

    resources, problem = _clinical_resources(connection, patient, decision["categories_allowed"])
    if problem:
        _insert_audit(
            connection,
            actor,
            patient_id,
            purpose,
            "rejected_quality",
            problem,
            correlation_id,
            emergency,
            [],
        )
        return _without_bundle("rejected_quality", problem, correlation_id, emergency)

    audit_result = "break_glass" if emergency else decision["result"]
    resource_types = [item["resource"]["resourceType"] for item in resources]
    _insert_audit(
        connection,
        actor,
        patient_id,
        purpose,
        audit_result,
        decision["reason"],
        correlation_id,
        emergency,
        resource_types,
    )
    stale = any(item["resource"].get("meta") for item in resources if item["resource"]["resourceType"] != "Patient")
    body = {
        "result": audit_result,
        "reason": decision["reason"],
        "correlation_id": str(correlation_id),
        "categories_allowed": decision["categories_allowed"],
        "categories_denied": decision["categories_denied"],
        "clinical_body": True,
        "quality": "stale" if stale else "ok",
        "bundle": {
            "resourceType": "Bundle",
            "type": "collection",
            "id": str(correlation_id),
            "entry": resources,
        },
    }
    if emergency:
        body["observation_scope"] = "unresolved"
        body["observation_included"] = False
    return body


def _without_bundle(result, reason, correlation_id, emergency):
    body = {
        "result": result,
        "reason": reason,
        "correlation_id": str(correlation_id),
        "clinical_body": False,
    }
    if emergency:
        body["observation_scope"] = "unresolved"
        body["observation_included"] = False
    return body


def _clinical_resources(connection, patient, categories):
    now = datetime.now(timezone.utc)
    patient_resource = {
        "resourceType": "Patient",
        "id": str(patient[0]),
        "identifier": [{"value": patient[1]}],
        "active": patient[2],
        "name": [{"family": patient[3], "given": [patient[4]]}],
        "gender": patient[5],
        "birthDate": patient[6].isoformat(),
        "managingOrganization": {"reference": f"Organization/{patient[8]}"},
    }
    if patient[7]:
        patient_resource["address"] = [{"city": patient[7]}]
    entries = [{"resource": patient_resource}]
    loaders = {
        "алергії": _allergies,
        "стани": _conditions,
        "ліки": _medications,
        "спостереження": _observations,
    }
    for category in categories:
        loader = loaders.get(category)
        if loader is None:
            continue
        loaded, problem = loader(connection, patient[0], now)
        if problem:
            return [], problem
        entries.extend(loaded)
    clinical = [item for item in entries if item["resource"]["resourceType"] != "Patient"]
    if not clinical:
        return [], "empty_bundle"
    return entries, None


def _split_code(raw, category):
    if not raw or "|" not in raw:
        return None
    system, code = raw.split("|", 1)
    if system != CODE_SYSTEMS[category] or not code:
        return None
    return system, code


def _mark(resource, moment, now):
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if moment > now:
        return "future_date"
    if moment < now - STALE_AFTER:
        resource["meta"] = {"tag": [{"system": "https://pis.local/quality", "code": "stale"}]}
    return None


def _allergies(connection, patient_id, now):
    rows = connection.execute(
        """
        SELECT id, clinical_status, verification_status, category, criticality, code,
               reaction_manifestation, recorded_date
        FROM clinical.allergy_intolerances
        WHERE patient_id = %s
        """,
        (patient_id,),
    ).fetchall()
    entries = []
    for row in rows:
        parsed = _split_code(row[5], "алергії")
        if parsed is None:
            return [], "unknown_code_system"
        resource = {
            "resourceType": "AllergyIntolerance",
            "id": str(row[0]),
            "patient": {"reference": f"Patient/{patient_id}"},
            "clinicalStatus": {"coding": [{"code": row[1]}]},
            "verificationStatus": {"coding": [{"code": row[2]}]},
            "category": [row[3]],
            "code": {"coding": [{"system": parsed[0], "code": parsed[1]}]},
        }
        if row[4]:
            resource["criticality"] = row[4]
        if row[6]:
            resource["reaction"] = [{"manifestation": [{"text": row[6]}]}]
        if row[7] is not None:
            problem = _mark(resource, row[7], now)
            if problem:
                return [], problem
            resource["recordedDate"] = row[7].isoformat()
        entries.append({"resource": resource})
    return entries, None


def _conditions(connection, patient_id, now):
    rows = connection.execute(
        """
        SELECT id, clinical_status, verification_status, code, onset_at, recorded_date
        FROM clinical.conditions
        WHERE patient_id = %s
        """,
        (patient_id,),
    ).fetchall()
    entries = []
    for row in rows:
        parsed = _split_code(row[3], "стани")
        if parsed is None:
            return [], "unknown_code_system"
        resource = {
            "resourceType": "Condition",
            "id": str(row[0]),
            "patient": {"reference": f"Patient/{patient_id}"},
            "clinicalStatus": {"coding": [{"code": row[1]}]},
            "verificationStatus": {"coding": [{"code": row[2]}]},
            "code": {"coding": [{"system": parsed[0], "code": parsed[1]}]},
        }
        for moment in (row[4], row[5]):
            problem = _mark(resource, moment, now)
            if problem:
                return [], problem
        if row[4] is not None:
            resource["onsetDateTime"] = row[4].isoformat()
        resource["recordedDate"] = row[5].isoformat()
        entries.append({"resource": resource})
    return entries, None


def _medications(connection, patient_id, now):
    rows = connection.execute(
        """
        SELECT id, status, medication_code, effective_start, effective_end, dosage_text
        FROM clinical.medication_statements
        WHERE patient_id = %s
        """,
        (patient_id,),
    ).fetchall()
    entries = []
    for row in rows:
        parsed = _split_code(row[2], "ліки")
        if parsed is None:
            return [], "unknown_code_system"
        resource = {
            "resourceType": "MedicationStatement",
            "id": str(row[0]),
            "patient": {"reference": f"Patient/{patient_id}"},
            "status": row[1],
            "medicationCodeableConcept": {"coding": [{"system": parsed[0], "code": parsed[1]}]},
        }
        for moment in (row[3], row[4]):
            problem = _mark(resource, moment, now)
            if problem:
                return [], problem
        if row[3] is not None or row[4] is not None:
            period = {}
            if row[3] is not None:
                period["start"] = row[3].isoformat()
            if row[4] is not None:
                period["end"] = row[4].isoformat()
            resource["effectivePeriod"] = period
        if row[5]:
            resource["dosage"] = [{"text": row[5]}]
        entries.append({"resource": resource})
    return entries, None


def _observations(connection, patient_id, now):
    rows = connection.execute(
        """
        SELECT id, status, category, code, effective_at, value_quantity, value_unit, value_string
        FROM clinical.observations
        WHERE patient_id = %s
        """,
        (patient_id,),
    ).fetchall()
    entries = []
    for row in rows:
        parsed = _split_code(row[3], "спостереження")
        if parsed is None:
            return [], "unknown_code_system"
        resource = {
            "resourceType": "Observation",
            "id": str(row[0]),
            "patient": {"reference": f"Patient/{patient_id}"},
            "status": row[1],
            "category": [{"coding": [{"code": row[2]}]}],
            "code": {"coding": [{"system": parsed[0], "code": parsed[1]}]},
        }
        problem = _mark(resource, row[4], now)
        if problem:
            return [], problem
        resource["effectiveDateTime"] = row[4].isoformat()
        if row[5] is not None:
            resource["valueQuantity"] = {"value": float(row[5]), "unit": row[6]}
        elif row[7]:
            resource["valueString"] = row[7]
        entries.append({"resource": resource})
    return entries, None


def _insert_audit(connection, actor, patient_id, purpose, result, reason, correlation_id, emergency, resource_types):
    connection.execute(
        """
        INSERT INTO clinical.audit_events (
            id, time_utc, actor_id, role, organization_id, action, purpose,
            patient_id, resource_types, result, reason, correlation_id, break_glass
        ) VALUES (%s, now(), %s, %s, %s, 'exchange.treatment', %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            uuid4(),
            actor.get("id"),
            actor.get("role"),
            actor.get("organization_id"),
            purpose,
            patient_id,
            resource_types,
            result,
            reason,
            correlation_id,
            emergency,
        ),
    )
