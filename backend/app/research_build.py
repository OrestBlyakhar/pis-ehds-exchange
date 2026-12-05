"""PIS-35. Псевдонім, CSV і поріг 5. Спосіб дати і код організації не обираю.

A-17 не дає читати секрет HMAC жодній ролі, клас K5 віддає його DG.
Тому цей модуль не читає vault.hmac_secrets. Псевдонім рахується з
PSEUDONYM_SECRET середовища і ідентифікатора дозволу. Таблицю секретів не відкриваю.
"""

import csv
import hashlib
import hmac
import io
from datetime import date

CATEGORIES = ("алергії", "стани", "ліки", "спостереження")
RESOURCE_FOR = {
    "алергії": "AllergyIntolerance",
    "стани": "Condition",
    "ліки": "MedicationStatement",
    "спостереження": "Observation",
}
GENDERS = ("male", "female", "other", "unknown")
CSV_HEADER = ("pseudonym", "gender", "age_group", "resource", "code")


def age_group(birth, on):
    years = on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))
    if years < 0:
        years = 0
    start = (years // 5) * 5
    return f"{start}-{start + 4}"


def pseudonym(secret, permit_id, patient_id):
    message = f"{permit_id}|{patient_id}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return digest[:32]


def apply_cohort_filter(patients, cohort_filter):
    if cohort_filter is None or cohort_filter == "":
        return patients, None
    if not cohort_filter.startswith("gender:"):
        return None, "unresolved_cohort_filter"
    gender = cohort_filter.split(":", 1)[1]
    if gender not in GENDERS:
        return None, "unresolved_cohort_filter"
    return [patient for patient in patients if patient["gender"] == gender], None


def threshold_result(patient_ids):
    if len(set(patient_ids)) < 5:
        return "denied_small_cell"
    return "allow"


def build_rows(patients, permit_id, secret, on):
    rows = []
    for patient in patients:
        value = pseudonym(secret, permit_id, patient["id"])
        group = age_group(patient["birth_date"], on)
        facts = patient["facts"] or [("", "")]
        for resource, code in facts:
            rows.append(
                {
                    "pseudonym": value,
                    "gender": patient["gender"],
                    "age_group": group,
                    "resource": resource,
                    "code": code,
                }
            )
    return rows


def to_csv(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_HEADER, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row[key] for key in CSV_HEADER})
    text = buffer.getvalue()
    for column in ("organization", "managingOrganization", "birthDate", "recordedDate", "name", "identifier"):
        if column in text.split("\n", 1)[0]:
            raise RuntimeError("спірне поле потрапило в заголовок CSV")
    return text


def snapshot_meta():
    return {
        "date_generalization": "unresolved",
        "organization_code_in_snapshot": "unresolved",
        "hmac_secret_reader": "unresolved",
        "clinical_body": False,
    }


def today_or(value):
    return value or date.today()
