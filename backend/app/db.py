import os
from pathlib import Path

import psycopg

DEFAULT_URL = "postgresql://pis:pis@127.0.0.1:5432/pis"
APP_URL = "postgresql://pis_app:pis@127.0.0.1:5432/pis"
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def database_url():
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def app_database_url():
    return os.environ.get("APP_DATABASE_URL", APP_URL)


def connect():
    return psycopg.connect(database_url())


def connect_app():
    return psycopg.connect(app_database_url())


def apply_schema(connection):
    script = SCHEMA_PATH.read_text(encoding="utf-8")
    connection.commit()
    pgconn = connection.pgconn
    pgconn.send_query(script.encode("utf-8"))
    errors = []
    while True:
        result = pgconn.get_result()
        if result is None:
            break
        if result.status not in (1, 2, 3):
            message = result.error_message
            if isinstance(message, bytes):
                message = message.decode("utf-8", errors="replace")
            errors.append(message or f"status {result.status}")
    if errors:
        connection.rollback()
        raise RuntimeError("\n".join(errors))
    connection.commit()


def load_attributes(connection, patient_id):
    consent = connection.execute(
        """
        SELECT categories
        FROM clinical.consents
        WHERE patient_id = %s
          AND purpose = 'treatment'
          AND status = 'active'
          AND (valid_until IS NULL OR valid_until >= CURRENT_DATE)
        """,
        (patient_id,),
    ).fetchall()
    categories = []
    for (row_categories,) in consent:
        categories.extend(row_categories or [])
    episode = connection.execute(
        """
        SELECT organization_id
        FROM clinical.episodes
        WHERE patient_id = %s AND active
        ORDER BY id
        LIMIT 1
        """,
        (patient_id,),
    ).fetchone()
    return {
        "consent_categories": categories,
        "episode_organization_id": None if episode is None else episode[0],
    }
