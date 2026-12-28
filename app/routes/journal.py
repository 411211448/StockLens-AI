import re
import sqlite3
import hmac

from flask import g, session, redirect, url_for
from app.routes.auth import get_current_user, get_csrf_token

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from flask import Blueprint, request, jsonify, render_template
from app.journal_db import get_db
from app.services.portfolio import get_portfolio_summary

journal_bp = Blueprint("journal", __name__)


class JournalError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@journal_bp.errorhandler(JournalError)
def handle_journal_error(error):
    return jsonify({
        "status": "error",
        "message": str(error)
    }), error.status


@journal_bp.errorhandler(sqlite3.Error)
def handle_database_error(error):
    return jsonify({
        "status": "error",
        "message": "目前無法操作交易日誌資料庫"
    }), 503

@journal_bp.before_request
def require_journal_account():
    user = get_current_user()

    if user is None:
        if request.path.startswith("/api/"):
            raise JournalError("請先登入帳號", 401)

        return redirect(url_for("auth.login"))

    g.journal_account_id = user["id"]

    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        expected = session.get("_csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token", "")

        if not expected or not hmac.compare_digest(
            expected.encode(),
            supplied.encode()
        ):
            raise JournalError(
                "表單驗證失敗，請重新整理頁面",
                403
            )


@journal_bp.after_request
def prevent_journal_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response

def validate_trade(data):
    if not isinstance(data, dict):
        raise JournalError("請提供有效的 JSON 資料")

    required = {
        "stock_code",
        "stock_name",
        "trade_date",
        "side",
        "unit_price",
        "quantity"
    }

    optional = {"strategy", "reason", "note"}

    if not required.issubset(data):
        raise JournalError("缺少必要交易資料")

    if set(data) - required - optional:
        raise JournalError("存在不允許的欄位")

    stock_code = data["stock_code"]

    if not isinstance(stock_code, str):
        raise JournalError("股票代號必須為字串")

    stock_code = stock_code.strip().upper()

    if not re.fullmatch(r"[0-9]{4,6}[A-Z]?", stock_code):
        raise JournalError("股票代號格式不正確")

    stock_name = data["stock_name"]

    if not isinstance(stock_name, str):
        raise JournalError("股票名稱格式不正確")

    stock_name = stock_name.strip()

    if not 1 <= len(stock_name) <= 50:
        raise JournalError("股票名稱長度不正確")

    trade_date = data["trade_date"]

    if not isinstance(trade_date, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", trade_date
    ):
        raise JournalError("交易日期格式不正確")

    try:
        parsed_date = date.fromisoformat(trade_date)
    except ValueError:
        raise JournalError("交易日期無效")

    today = datetime.now(
        timezone(timedelta(hours=8))
    ).date()

    if parsed_date > today:
        raise JournalError("交易日期不得晚於今天")

    side = data["side"]

    if side not in ("BUY", "SELL"):
        raise JournalError("交易類型不正確")

    price = data["unit_price"]

    if not isinstance(price, str) or not re.fullmatch(
        r"[0-9]{1,9}(?:\.[0-9]{1,6})?", price
    ):
        raise JournalError("成交價格格式不正確")

    price_micros = int(Decimal(price) * 1000000)

    if price_micros <= 0:
        raise JournalError("成交價格必須大於零")

    quantity = data["quantity"]

    if type(quantity) is not int or not 1 <= quantity <= 1000000000:
        raise JournalError("交易股數超出有效範圍")

    texts = {}

    for field, limit in (
        ("strategy", 100),
        ("reason", 1000),
        ("note", 2000)
    ):
        value = data.get(field, "")

        if not isinstance(value, str) or len(value) > limit:
            raise JournalError(f"{field} 欄位格式不正確")

        texts[field] = value.strip()

    return (
        stock_code,
        stock_name,
        trade_date,
        side,
        price_micros,
        quantity,
        texts["strategy"],
        texts["reason"],
        texts["note"]
    )


def serialize_trade(row):
    result = dict(row)

    price = Decimal(
        result.pop("unit_price_micros")
    ) / Decimal(1000000)

    result["unit_price"] = format(price, "f")
    result.pop("account_id", None)

    return result


def check_holdings(db):
    holdings = {}

    rows = db.execute("""
        SELECT stock_code, side, quantity
        FROM journal_trades
        WHERE account_id = ?
        ORDER BY trade_date, id
    """, (g.journal_account_id,)).fetchall()

    for row in rows:
        code = row["stock_code"]
        quantity = row["quantity"]

        if row["side"] == "BUY":
            holdings[code] = holdings.get(code, 0) + quantity
        else:
            holdings[code] = holdings.get(code, 0) - quantity

        if holdings[code] < 0:
            raise JournalError(
                f"{code} 的賣出股數超過當時持有股數",
                409
            )


@journal_bp.get("/api/journal/trades")
def list_trades():
    db = get_db()

    rows = db.execute("""
        SELECT *
        FROM journal_trades
        WHERE account_id = ?
        ORDER BY trade_date DESC, id DESC
        LIMIT 200
    """, (g.journal_account_id,)).fetchall()

    total = db.execute("""
        SELECT COUNT(*)
        FROM journal_trades
        WHERE account_id = ?
    """, (g.journal_account_id,)).fetchone()[0]

    return jsonify({
        "status": "ok",
        "total": total,
        "data": [serialize_trade(row) for row in rows]
    })


@journal_bp.post("/api/journal/trades")
def create_trade():
    values = validate_trade(
        request.get_json(silent=True)
    )

    db = get_db()

    with db:
        db.execute("BEGIN IMMEDIATE")

        cursor = db.execute("""
            INSERT INTO journal_trades (
                account_id,
                stock_code,
                stock_name,
                trade_date,
                side,
                unit_price_micros,
                quantity,
                strategy,
                reason,
                note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (g.journal_account_id,) + values)

        check_holdings(db)

        trade_id = cursor.lastrowid

    return jsonify({
        "status": "ok",
        "message": "交易紀錄新增成功",
        "id": trade_id
    }), 201


@journal_bp.put("/api/journal/trades/<int:trade_id>")
def update_trade(trade_id):
    values = validate_trade(
        request.get_json(silent=True)
    )

    db = get_db()

    with db:
        db.execute("BEGIN IMMEDIATE")

        cursor = db.execute("""
            UPDATE journal_trades
            SET
                stock_code = ?,
                stock_name = ?,
                trade_date = ?,
                side = ?,
                unit_price_micros = ?,
                quantity = ?,
                strategy = ?,
                reason = ?,
                note = ?,
                updated_at = strftime(
                    '%Y-%m-%dT%H:%M:%SZ', 'now'
                )
            WHERE id = ? AND account_id = ?
        """, values + (trade_id, g.journal_account_id))

        if cursor.rowcount == 0:
            raise JournalError("查無交易紀錄", 404)

        check_holdings(db)

    return jsonify({
        "status": "ok",
        "message": "交易紀錄更新成功"
    })


@journal_bp.delete("/api/journal/trades/<int:trade_id>")
def delete_trade(trade_id):
    db = get_db()

    with db:
        db.execute("BEGIN IMMEDIATE")

        cursor = db.execute("""
            DELETE FROM journal_trades
            WHERE id = ? AND account_id = ?
        """, (trade_id, g.journal_account_id))

        if cursor.rowcount == 0:
            raise JournalError("查無交易紀錄", 404)

        check_holdings(db)

    return jsonify({
        "status": "ok",
        "message": "交易紀錄刪除成功"
    })
    
@journal_bp.get("/journal")
def journal_page():
    return render_template(
        "journal.html",
        csrf_token=get_csrf_token()
    )

@journal_bp.get("/api/journal/portfolio")
def portfolio_summary():
    try:
        result = get_portfolio_summary(g.journal_account_id)

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 409

    return jsonify({
        "status": "ok",
        "data": result
    })

# Read-only journal trade assistance; uses existing journal account + CSRF hooks.
from app.services.trade_context import context_for, preview_for, reference_quote


def _trade_context_edit_id(raw):
    if raw is None:
        return None
    if type(raw) is int and 0 < raw <= 9223372036854775807:
        return raw
    if isinstance(raw, str) and re.fullmatch(r"[1-9][0-9]{0,18}", raw):
        value = int(raw)
        if value <= 9223372036854775807:
            return value
    raise JournalError("交易編號不正確")


@journal_bp.get("/api/journal/trade-context")
def trade_context():
    try:
        data = context_for(get_db(), g.journal_account_id,
                           request.args.get("date"), _trade_context_edit_id(request.args.get("edit_id")))
    except LookupError:
        raise JournalError("查無交易紀錄", 404) from None
    except ValueError as error:
        raise JournalError(str(error), 409) from None
    return jsonify(status="ok", data=data)


@journal_bp.get("/api/journal/reference-quote")
def trade_reference_quote():
    try:
        data = reference_quote(request.args.get("code"))
    except ValueError as error:
        raise JournalError(str(error)) from None
    return jsonify(status="ok", data=data)


@journal_bp.post("/api/journal/trade-preview")
def trade_preview():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) != {"trade", "edit_id"}:
        raise JournalError("試算資料格式不正確")
    values = validate_trade(body["trade"])
    try:
        data = preview_for(get_db(), g.journal_account_id, values,
                           _trade_context_edit_id(body["edit_id"]))
    except LookupError:
        raise JournalError("查無交易紀錄", 404) from None
    except ValueError as error:
        raise JournalError(str(error), 409) from None
    return jsonify(status="ok", data=data)

