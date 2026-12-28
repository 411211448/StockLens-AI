import pytest

from app import create_app
from app.journal_db import get_db
from werkzeug.security import check_password_hash


@pytest.fixture
def client(tmp_path):

    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-only-secret-key",
        "JOURNAL_DATABASE": str(
            tmp_path / "test_auth.sqlite3"
        )
    })

    return app.test_client()


def get_csrf(client, path):

    response = client.get(path)

    assert response.status_code == 200

    with client.session_transaction() as session:
        return session["_csrf_token"]


def register(client):

    return client.post(
        "/register",
        data={
            "csrf_token": get_csrf(client, "/register"),
            "display_name": "測試會員",
            "email": "demo@example.test",
            "password": "TestPassword123",
            "confirm_password": "TestPassword123"
        }
    )


def test_register_login_logout(client):

    response = register(client)

    assert response.status_code == 302

    with client.application.app_context():

        user = get_db().execute(
            "SELECT * FROM users WHERE email = ?",
            ("demo@example.test",)
        ).fetchone()

        assert user is not None
        assert user["password_hash"] != "TestPassword123"

        assert check_password_hash(
            user["password_hash"],
            "TestPassword123"
        )

    response = client.post(
        "/login",
        data={
            "csrf_token": get_csrf(client, "/login"),
            "email": "demo@example.test",
            "password": "TestPassword123"
        }
    )

    assert response.status_code == 302

    assert client.get("/account").status_code == 200

    response = client.post(
        "/logout",
        data={
            "csrf_token": get_csrf(client, "/account")
        }
    )

    assert response.status_code == 302
    assert client.get("/account").status_code == 302


def test_duplicate_email(client):

    assert register(client).status_code == 302

    assert register(client).status_code == 409


def test_wrong_password(client):

    register(client)

    response = client.post(
        "/login",
        data={
            "csrf_token": get_csrf(client, "/login"),
            "email": "demo@example.test",
            "password": "WrongPassword123"
        }
    )

    assert response.status_code == 401


def test_missing_csrf(client):

    response = client.post(
        "/login",
        data={
            "email": "demo@example.test",
            "password": "TestPassword123"
        }
    )

    assert response.status_code == 400