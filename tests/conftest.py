import secrets
import pytest

from uuid import uuid4
from werkzeug.security import generate_password_hash
from app import create_app
from app.journal_db import get_db


@pytest.fixture
def journal_app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-only-secret-key",
        "JOURNAL_DATABASE": str(
            tmp_path / "test_journal.sqlite3"
        )
    })


@pytest.fixture
def make_member_client(journal_app):

    def make_client(email):
        account_id = str(uuid4())

        with journal_app.app_context():
            db = get_db()

            db.execute("""
                INSERT INTO users (
                    id,
                    display_name,
                    email,
                    password_hash
                )
                VALUES (?, ?, ?, ?)
            """, (
                account_id,
                "測試會員",
                email,
                generate_password_hash("TestPassword123")
            ))

            db.commit()

        client = journal_app.test_client()
        csrf_token = secrets.token_hex(32)

        with client.session_transaction() as session:
            session["account_id"] = account_id
            session["_csrf_token"] = csrf_token

        client.environ_base["HTTP_X_CSRF_TOKEN"] = csrf_token

        return client

    return make_client


@pytest.fixture
def journal_client(make_member_client):
    return make_member_client("journal@example.test")