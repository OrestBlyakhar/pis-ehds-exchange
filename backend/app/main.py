import os
from uuid import UUID

import bcrypt
import jwt
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.db import connect, connect_app, load_attributes
from app.decisions import decide
from app.exchange import treatment_exchange as run_treatment_exchange

app = FastAPI(title="ПІС, доступ")


class LoginBody(BaseModel):
    email: str
    password: str


class CheckBody(BaseModel):
    patient_id: UUID
    purpose: str
    categories: list[str]
    reason: str | None = None


class ExchangeBody(BaseModel):
    patient_id: UUID
    purpose: str
    categories: list[str]
    reason: str | None = None


def auth_secret():
    return os.environ.get("AUTH_SECRET", "local-dev-only-change-me")


def db_unavailable():
    return JSONResponse(
        status_code=503,
        content={"result": "unavailable", "clinical_body": False},
    )


@app.get("/health")
def health():
    try:
        with connect() as connection:
            connection.execute("SELECT 1")
    except Exception:
        return JSONResponse(status_code=503, content={"status": "db_unavailable"})
    return {"status": "ok"}


@app.post("/auth/login")
def login(body: LoginBody):
    try:
        with connect() as connection:
            row = connection.execute(
                """
                SELECT id, password_hash, role, organization_id, active
                FROM clinical.users
                WHERE email = %s
                """,
                (body.email,),
            ).fetchone()
    except Exception:
        return db_unavailable()
    if row is None or not row[4]:
        return JSONResponse(status_code=401, content={"clinical_body": False})
    password_hash = row[1]
    if isinstance(password_hash, str):
        password_hash = password_hash.encode("utf-8")
    if not bcrypt.checkpw(body.password.encode("utf-8"), password_hash):
        return JSONResponse(status_code=401, content={"clinical_body": False})
    token = jwt.encode(
        {
            "sub": str(row[0]),
            "role": row[2],
            "organization_id": None if row[3] is None else str(row[3]),
        },
        auth_secret(),
        algorithm="HS256",
    )
    return {"token": token, "clinical_body": False}


def actor_from_token(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        payload = jwt.decode(authorization.removeprefix("Bearer ").strip(), auth_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    organization_id = payload.get("organization_id")
    return {
        "id": payload.get("sub"),
        "role": payload.get("role"),
        "organization_id": None if organization_id is None else UUID(organization_id),
        "active": True,
    }


@app.post("/access/check")
def access_check(body: CheckBody, authorization: str | None = Header(default=None)):
    actor = actor_from_token(authorization)
    if actor is None:
        return JSONResponse(status_code=401, content={"result": "deny", "clinical_body": False})
    try:
        with connect() as connection:
            active = connection.execute(
                "SELECT active FROM clinical.users WHERE id = %s",
                (actor["id"],),
            ).fetchone()
            if active is None or not active[0]:
                actor["active"] = False
            attributes = load_attributes(connection, body.patient_id)
    except Exception:
        return db_unavailable()
    attributes["reason"] = body.reason
    decision = decide(actor, body.purpose, body.categories, attributes)
    return decision


@app.post("/exchange/treatment")
def exchange_treatment(body: ExchangeBody, authorization: str | None = Header(default=None)):
    actor = actor_from_token(authorization)
    if actor is None:
        return JSONResponse(status_code=401, content={"result": "deny", "clinical_body": False})
    try:
        with connect_app() as connection:
            active = connection.execute(
                "SELECT active FROM clinical.users WHERE id = %s",
                (actor["id"],),
            ).fetchone()
            if active is None or not active[0]:
                actor["active"] = False
            with connection.transaction():
                payload = run_treatment_exchange(
                    connection,
                    actor,
                    body.patient_id,
                    body.purpose,
                    body.categories,
                    body.reason,
                )
    except Exception:
        return db_unavailable()
    return payload
