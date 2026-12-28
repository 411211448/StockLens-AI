from flask import current_app
from itsdangerous import URLSafeTimedSerializer, BadData
from app.journal_db import get_db


TOKEN_MAX_AGE = 180


def get_serializer():
    return URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="stocklens-agent-portfolio-v1"
    )


def issue_account_token(account_id):
    return get_serializer().dumps({
        "account_id": account_id,
        "scope": "research-read"
    })


def _resolve_scoped_account_token(token, allowed_scopes):
    if not isinstance(token, str) or not token:
        return None

    if len(token) > 2048:
        return None

    try:
        payload = get_serializer().loads(
            token,
            max_age=TOKEN_MAX_AGE
        )

    except BadData:
        return None

    if not isinstance(payload, dict):
        return None

    if not isinstance(payload.get("scope"), str) or payload["scope"] not in allowed_scopes:
        return None

    account_id = payload.get("account_id")

    if not isinstance(account_id, str):
        return None

    user = get_db().execute("""
        SELECT id
        FROM users
        WHERE id = ?
    """, (account_id,)).fetchone()

    if user is None:
        return None

    return user["id"]


def resolve_account_token(token):
    # Existing portfolio calls still support unexpired old portfolio-only tokens.
    return _resolve_scoped_account_token(token, {"portfolio-read", "research-read"})


def resolve_research_account_token(token):
    # New private aggregates require the explicit research capability.
    return _resolve_scoped_account_token(token, {"research-read"})
