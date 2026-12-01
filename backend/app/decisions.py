"""PIS-32. Роль із токена не достатня: рішення дивляться мету і атрибути згоди."""

CLINICAL_CATEGORIES = ("алергії", "стани", "ліки", "спостереження")
EMERGENCY_AGREED = ("алергії", "стани", "ліки")
EMERGENCY_UNRESOLVED = ("спостереження",)


def decide(actor, purpose, categories, attributes):
    """Повертає рішення без клінічних полів.

    actor: role, active, organization_id
    attributes: episode_organization_id, consent_categories, reason
    """
    requested = list(categories or [])
    base = {
        "result": "deny",
        "reason": "role_purpose_mismatch",
        "categories_allowed": [],
        "categories_denied": requested,
        "unresolved_categories": [],
        "clinical_body": False,
    }
    if not actor.get("active"):
        base["reason"] = "inactive"
        return base
    role = actor.get("role")
    if role == "DOC" and purpose == "RESEARCH":
        base["reason"] = "doctor_has_no_research_access"
        return base
    if role == "RES" and purpose in ("TREAT", "EMERG"):
        base["reason"] = "researcher_has_no_treatment_access"
        return base
    if role == "PAT" and purpose in ("TREAT", "EMERG", "RESEARCH"):
        base["reason"] = "patient_cannot_export_clinical"
        return base
    if role != "DOC" or purpose not in ("TREAT", "EMERG"):
        return base
    if attributes.get("episode_organization_id") != actor.get("organization_id"):
        base["reason"] = "no_episode"
        return base
    if purpose == "EMERG":
        if not (attributes.get("reason") or "").strip():
            base["reason"] = "emergency_reason_required"
            return base
        return {
            "result": "unresolved",
            "reason": "emergency_observation_scope",
            "categories_allowed": list(EMERGENCY_AGREED),
            "categories_denied": [],
            "unresolved_categories": list(EMERGENCY_UNRESOLVED),
            "clinical_body": False,
        }
    covered = set(attributes.get("consent_categories") or [])
    allowed = [item for item in requested if item in covered]
    denied = [item for item in requested if item not in covered]
    if not allowed:
        base["reason"] = "no_consent"
        base["categories_denied"] = requested
        return base
    if denied:
        return {
            "result": "partial",
            "reason": "partial_consent",
            "categories_allowed": allowed,
            "categories_denied": denied,
            "unresolved_categories": [],
            "clinical_body": False,
        }
    return {
        "result": "allow",
        "reason": "consent_covers_categories",
        "categories_allowed": allowed,
        "categories_denied": [],
        "unresolved_categories": [],
        "clinical_body": False,
    }
