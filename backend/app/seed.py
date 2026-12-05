"""PIS-37. 12 синтетичних пацієнтів, два заклади, одна лабораторія.

Пароль облікових записів — навчальна фікстура local-demo-password, як пароль у тестах доступу.
Це не секрет розгортання. PSEUDONYM_SECRET у код не вшиваю.
"""

import uuid

import bcrypt

from app.extra import ensure_extra

DEMO_PASSWORD = "local-demo-password"
FACILITY_RECEIVER = "10000000-0000-4000-8000-000000000001"
FACILITY_SOURCE = "10000000-0000-4000-8000-000000000002"
LABORATORY = "10000000-0000-4000-8000-000000000003"
USER_PATIENT = "30000000-0000-4000-8000-000000000001"
USER_DOCTOR = "30000000-0000-4000-8000-000000000002"
USER_RESEARCHER = "30000000-0000-4000-8000-000000000003"
USER_DG = "30000000-0000-4000-8000-000000000004"
PERMIT_BROAD = "40000000-0000-4000-8000-000000000001"
PERMIT_NARROW = "40000000-0000-4000-8000-000000000002"
ALL_CATEGORIES = ["алергії", "стани", "ліки", "спостереження"]


def patient_id(number):
    return f"20000000-0000-4000-8000-{number:012d}"


def public_fixtures():
    return {
        "password_hint": DEMO_PASSWORD,
        "accounts": [
            {"email": "patient@example.test", "role": "PAT"},
            {"email": "doctor@example.test", "role": "DOC"},
            {"email": "researcher@example.test", "role": "RES"},
            {"email": "governor@example.test", "role": "DG"},
        ],
        "patients": [
            {"id": patient_id(1), "label": "Синтетичний 1, повна лікувальна згода"},
            {"id": patient_id(2), "label": "Синтетичний 2, лише алергії"},
            {"id": patient_id(3), "label": "Синтетичний 3, без лікувальної згоди"},
        ],
        "permits": [
            {"id": PERMIT_BROAD, "label": "Дозвіл без вузького фільтра"},
            {"id": PERMIT_NARROW, "label": "Дозвіл gender:female, очікується відмова порога"},
        ],
    }


def load_demo(connection):
    ensure_extra(connection)
    if connection.execute("SELECT 1 FROM clinical.patients WHERE id = %s", (patient_id(1),)).fetchone():
        return "already"
    password_hash = bcrypt.hashpw(DEMO_PASSWORD.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    connection.execute(
        """
        INSERT INTO clinical.organizations (id, name, kind) VALUES
        (%s, 'Синтетичний заклад отримувач', 'facility'),
        (%s, 'Синтетичний заклад джерело', 'facility'),
        (%s, 'Синтетична лабораторія', 'laboratory')
        """,
        (FACILITY_RECEIVER, FACILITY_SOURCE, LABORATORY),
    )
    connection.execute(
        """
        INSERT INTO clinical.users (id, email, password_hash, role, organization_id) VALUES
        (%s, 'patient@example.test', %s, 'PAT', NULL),
        (%s, 'doctor@example.test', %s, 'DOC', %s),
        (%s, 'researcher@example.test', %s, 'RES', %s),
        (%s, 'governor@example.test', %s, 'DG', NULL)
        """,
        (
            USER_PATIENT,
            password_hash,
            USER_DOCTOR,
            password_hash,
            FACILITY_RECEIVER,
            USER_RESEARCHER,
            password_hash,
            FACILITY_SOURCE,
            USER_DG,
            password_hash,
        ),
    )
    genders = ["male", "male", "male", "male", "female", "female", "male", "female", "unknown", "other", "male", "female"]
    for number in range(1, 13):
        managing = LABORATORY if number % 2 == 0 else FACILITY_SOURCE
        connection.execute(
            """
            INSERT INTO clinical.patients (
                id, identifier, active, family_name, given_name, gender, birth_date,
                address_city, managing_organization_id
            ) VALUES (%s, %s, true, %s, %s, %s, %s, 'Навчальне', %s)
            """,
            (
                patient_id(number),
                f"synthetic-{number}",
                "Синтетичний",
                f"Пацієнт{number}",
                genders[number - 1],
                f"{1970 + number}-0{(number % 9) + 1}-15",
                managing,
            ),
        )
        connection.execute(
            """
            INSERT INTO clinical.episodes (id, patient_id, organization_id, active)
            VALUES (%s, %s, %s, true)
            """,
            (str(uuid.uuid4()), patient_id(number), FACILITY_RECEIVER),
        )
    connection.execute(
        "INSERT INTO clinical.patient_accounts (user_id, patient_id) VALUES (%s, %s)",
        (USER_PATIENT, patient_id(1)),
    )
    connection.execute(
        """
        INSERT INTO clinical.consents (id, patient_id, purpose, categories, status, valid_until)
        VALUES (%s, %s, 'treatment', %s, 'active', CURRENT_DATE + 180)
        """,
        (str(uuid.uuid4()), patient_id(1), ALL_CATEGORIES),
    )
    connection.execute(
        """
        INSERT INTO clinical.consents (id, patient_id, purpose, categories, status, valid_until)
        VALUES (%s, %s, 'treatment', %s, 'active', CURRENT_DATE + 180)
        """,
        (str(uuid.uuid4()), patient_id(2), ["алергії"]),
    )
    for number in range(1, 7):
        connection.execute(
            """
            INSERT INTO clinical.consents (id, patient_id, purpose, categories, status, valid_until)
            VALUES (%s, %s, 'research', %s, 'active', NULL)
            """,
            (str(uuid.uuid4()), patient_id(number), ALL_CATEGORIES),
        )
    connection.execute(
        """
        INSERT INTO clinical.allergy_intolerances (
            id, patient_id, clinical_status, verification_status, category, criticality, code, recorded_date
        ) VALUES (%s, %s, 'active', 'confirmed', 'food', 'low', 'https://pis.local/allergy|peanut', now() - interval '2 days')
        """,
        (str(uuid.uuid4()), patient_id(1)),
    )
    connection.execute(
        """
        INSERT INTO clinical.allergy_intolerances (
            id, patient_id, clinical_status, verification_status, category, criticality, code, recorded_date
        ) VALUES (%s, %s, 'active', 'confirmed', 'food', 'low', 'https://pis.local/allergy|peanut', now() - interval '2 days')
        """,
        (str(uuid.uuid4()), patient_id(2)),
    )
    connection.execute(
        """
        INSERT INTO clinical.observations (
            id, patient_id, status, category, code, effective_at, value_quantity, value_unit
        ) VALUES (%s, %s, 'final', 'laboratory', 'http://loinc.org|718-7', now() - interval '2 days', 12, 'g/dL')
        """,
        (str(uuid.uuid4()), patient_id(1)),
    )
    connection.execute(
        """
        INSERT INTO clinical.permits (
            id, researcher_id, organization_id, purpose_text, cohort_filter, categories, status, expires_at
        ) VALUES
        (%s, %s, %s, 'Навчальний широкий знімок', NULL, %s, 'approved', CURRENT_DATE + 30),
        (%s, %s, %s, 'Навчальний вузький знімок', 'gender:female', %s, 'approved', CURRENT_DATE + 30)
        """,
        (
            PERMIT_BROAD,
            USER_RESEARCHER,
            FACILITY_SOURCE,
            ALL_CATEGORIES,
            PERMIT_NARROW,
            USER_RESEARCHER,
            FACILITY_SOURCE,
            ALL_CATEGORIES,
        ),
    )
    connection.commit()
    return "loaded"
