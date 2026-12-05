"""Таблиці, яких немає в схемі PIS-31: зв'язок пацієнта з обліковим записом і збережений знімок.

Секрет HMAC у vault.hmac_secrets не читаю і права на нього не додаю.
"""

def ensure_extra(connection):
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS clinical.patient_accounts (
            user_id uuid PRIMARY KEY REFERENCES clinical.users (id),
            patient_id uuid NOT NULL REFERENCES clinical.patients (id)
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS clinical.research_snapshots (
            id uuid PRIMARY KEY,
            permit_id uuid NOT NULL UNIQUE,
            csv_text text NOT NULL,
            patient_count integer NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    connection.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON clinical.patient_accounts TO pis_app")
    connection.execute("GRANT SELECT, INSERT ON clinical.research_snapshots TO pis_app")
    connection.commit()

