-- PIS-31. Схема прототипу: користувачі, згоди, дозволи, аудит, vault, клінічний мінімум.
-- Локальний приклад пароля ролі pis_app — той самий, що в .env.example (pis), не прод-секрет.
-- A-17 проти K5 не вирішую: SELECT на vault.hmac_secrets не видаю ні pis_app, ні окремій ролі DG.
-- Спосіб узагальнення дат не обираю, тому колонки зміщення немає.
-- managing_organization є в клінічному Patient, бо так у словнику FHIR.
-- Чи копіювати код закладу в дослідницький знімок, ця схема не вирішує: знімка тут немає.

CREATE SCHEMA IF NOT EXISTS clinical;
CREATE SCHEMA IF NOT EXISTS vault;

CREATE TABLE IF NOT EXISTS clinical.organizations (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('facility', 'laboratory'))
);

CREATE TABLE IF NOT EXISTS clinical.users (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    role text NOT NULL CHECK (role IN ('PAT', 'DOC', 'RES', 'DG')),
    organization_id uuid REFERENCES clinical.organizations (id),
    active boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS clinical.patients (
    id uuid PRIMARY KEY,
    identifier text NOT NULL,
    active boolean NOT NULL,
    family_name text NOT NULL,
    given_name text NOT NULL,
    gender text NOT NULL CHECK (gender IN ('male', 'female', 'other', 'unknown')),
    birth_date date NOT NULL,
    address_city text,
    managing_organization_id uuid NOT NULL REFERENCES clinical.organizations (id)
);

CREATE TABLE IF NOT EXISTS clinical.episodes (
    id uuid PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES clinical.patients (id),
    organization_id uuid NOT NULL REFERENCES clinical.organizations (id),
    active boolean NOT NULL
);

CREATE TABLE IF NOT EXISTS clinical.consents (
    id uuid PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES clinical.patients (id),
    purpose text NOT NULL CHECK (purpose IN ('treatment', 'research')),
    categories text[] NOT NULL,
    status text NOT NULL CHECK (status IN ('active', 'withdrawn', 'expired')),
    granted_on date NOT NULL DEFAULT CURRENT_DATE,
    valid_until date,
    CHECK (
        purpose <> 'treatment'
        OR valid_until IS NULL
        OR valid_until <= granted_on + 180
    )
);

CREATE TABLE IF NOT EXISTS clinical.permits (
    id uuid PRIMARY KEY,
    researcher_id uuid NOT NULL REFERENCES clinical.users (id),
    organization_id uuid REFERENCES clinical.organizations (id),
    purpose_text text NOT NULL,
    cohort_filter text,
    categories text[] NOT NULL,
    status text NOT NULL CHECK (status IN ('approved', 'revoked')),
    created_on date NOT NULL DEFAULT CURRENT_DATE,
    expires_at date NOT NULL,
    CHECK (expires_at <= created_on + 90)
);

CREATE TABLE IF NOT EXISTS clinical.allergy_intolerances (
    id uuid PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES clinical.patients (id),
    clinical_status text NOT NULL,
    verification_status text NOT NULL,
    category text NOT NULL,
    criticality text,
    code text NOT NULL,
    reaction_manifestation text,
    recorded_date timestamptz
);

CREATE TABLE IF NOT EXISTS clinical.conditions (
    id uuid PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES clinical.patients (id),
    clinical_status text NOT NULL,
    verification_status text NOT NULL,
    code text NOT NULL,
    onset_at timestamptz,
    recorded_date timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS clinical.medication_statements (
    id uuid PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES clinical.patients (id),
    status text NOT NULL,
    medication_code text NOT NULL,
    effective_start timestamptz,
    effective_end timestamptz,
    dosage_text text
);

CREATE TABLE IF NOT EXISTS clinical.observations (
    id uuid PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES clinical.patients (id),
    status text NOT NULL,
    category text NOT NULL CHECK (category IN ('vital-signs', 'laboratory')),
    code text NOT NULL,
    effective_at timestamptz NOT NULL,
    value_quantity numeric,
    value_unit text,
    value_string text,
    CHECK (value_quantity IS NOT NULL OR value_string IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS clinical.audit_events (
    id uuid PRIMARY KEY,
    time_utc timestamptz NOT NULL,
    actor_id uuid,
    role text,
    organization_id uuid,
    action text NOT NULL,
    purpose text,
    patient_id uuid,
    snapshot_id uuid,
    resource_types text[],
    consent_id uuid,
    permit_id uuid,
    result text NOT NULL,
    reason text,
    correlation_id uuid,
    break_glass boolean NOT NULL DEFAULT false
);

CREATE OR REPLACE FUNCTION clinical.reject_audit_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'audit is append-only';
END;
$$;

DROP TRIGGER IF EXISTS audit_events_append_only ON clinical.audit_events;
CREATE TRIGGER audit_events_append_only
    BEFORE UPDATE OR DELETE ON clinical.audit_events
    FOR EACH ROW
    EXECUTE FUNCTION clinical.reject_audit_mutation();

CREATE TABLE IF NOT EXISTS vault.pseudonyms (
    id uuid PRIMARY KEY,
    permit_id uuid NOT NULL,
    patient_id uuid NOT NULL,
    value text NOT NULL,
    UNIQUE (permit_id, patient_id)
);

CREATE TABLE IF NOT EXISTS vault.hmac_secrets (
    permit_id uuid PRIMARY KEY,
    secret bytea NOT NULL
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pis_app') THEN
        CREATE ROLE pis_app LOGIN PASSWORD 'pis';
    END IF;
END
$$;

GRANT USAGE ON SCHEMA clinical TO pis_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA clinical TO pis_app;
REVOKE UPDATE, DELETE ON clinical.audit_events FROM pis_app;
GRANT INSERT, SELECT ON clinical.audit_events TO pis_app;

GRANT USAGE ON SCHEMA vault TO pis_app;
GRANT SELECT, INSERT ON vault.pseudonyms TO pis_app;
REVOKE ALL ON vault.hmac_secrets FROM pis_app;
