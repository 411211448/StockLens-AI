import re
import hmac
import secrets
import sqlite3

from uuid import uuid4

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    abort,
    g
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from app.journal_db import get_db


auth_bp = Blueprint("auth", __name__)


def get_csrf_token():

    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)

    return session["_csrf_token"]


def validate_csrf():

    expected = session.get("_csrf_token", "")
    supplied = request.form.get("csrf_token", "")

    if not expected or not hmac.compare_digest(
        expected.encode(),
        supplied.encode()
    ):
        abort(400, description="表單驗證失敗，請重新整理頁面。")


def get_current_user():

    if "current_user" not in g:

        account_id = session.get("account_id")

        g.current_user = None

        if account_id:

            g.current_user = get_db().execute(
                """
                SELECT id, display_name, email, created_at
                FROM users
                WHERE id = ?
                """,
                (account_id,)
            ).fetchone()

    return g.current_user


def auth_page(mode, error=None, status=200, user=None):

    return render_template(
        "auth.html",
        mode=mode,
        error=error,
        csrf_token=get_csrf_token(),
        user=user
    ), status


@auth_bp.after_request
def prevent_auth_cache(response):

    response.headers["Cache-Control"] = "no-store"

    return response


@auth_bp.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "GET":
        return auth_page("register")

    validate_csrf()

    display_name = request.form.get(
        "display_name", ""
    ).strip()

    email = request.form.get(
        "email", ""
    ).strip().lower()

    password = request.form.get("password", "")

    confirm_password = request.form.get(
        "confirm_password", ""
    )

    if not 1 <= len(display_name) <= 40:

        return auth_page(
            "register",
            "請輸入 1 至 40 字元的會員名稱。",
            400
        )

    if len(email) > 254 or not re.fullmatch(
        r"[^\s@]+@[^\s@]+\.[^\s@]+",
        email
    ):

        return auth_page(
            "register",
            "請輸入有效的電子郵件。",
            400
        )

    if not 8 <= len(password) <= 128:

        return auth_page(
            "register",
            "密碼長度必須介於 8 至 128 字元。",
            400
        )

    if password != confirm_password:

        return auth_page(
            "register",
            "兩次輸入的密碼不一致。",
            400
        )

    account_id = str(uuid4())

    password_hash = generate_password_hash(
        password,
        method="scrypt"
    )

    db = get_db()

    try:

        with db:

            db.execute(
                """
                INSERT INTO users (
                    id,
                    display_name,
                    email,
                    password_hash
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    account_id,
                    display_name,
                    email,
                    password_hash
                )
            )

    except sqlite3.IntegrityError:

        return auth_page(
            "register",
            "無法註冊，電子郵件可能已被使用。",
            409
        )

    session.clear()

    return redirect(url_for("auth.login"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "GET":
        return auth_page("login")

    validate_csrf()

    email = request.form.get(
        "email", ""
    ).strip().lower()

    password = request.form.get("password", "")

    if len(email) > 254 or not 1 <= len(password) <= 128:

        return auth_page(
            "login",
            "電子郵件或密碼錯誤。",
            401
        )

    user = get_db().execute(
        """
        SELECT id, password_hash
        FROM users
        WHERE email = ?
        """,
        (email,)
    ).fetchone()

    if user is None or not check_password_hash(
        user["password_hash"],
        password
    ):

        return auth_page(
            "login",
            "電子郵件或密碼錯誤。",
            401
        )

    session.clear()

    session["account_id"] = user["id"]

    return redirect(url_for("index"))


@auth_bp.get("/account")
def account():

    user = get_current_user()

    if user is None:

        session.clear()

        return redirect(url_for("auth.login"))

    return auth_page(
        "account",
        user=user
    )


@auth_bp.post("/logout")
def logout():

    validate_csrf()

    session.clear()

    return redirect(url_for("auth.login"))