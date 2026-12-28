
import math
import hmac
import sqlite3

from datetime import datetime, timezone
from flask import Blueprint, request, jsonify, render_template, redirect, url_for

from app.journal_db import get_db
from app.routes.auth import get_current_user, get_csrf_token
from app.services.market import normalize_stock_code, search_stocks
from app.services.radar_data import get_radar_condition, get_radar_market_state


radar_bp = Blueprint("radar", __name__)


def check_access(write=False):
    user = get_current_user()

    if user is None:
        return None, (jsonify(error="請先登入"), 401)

    if write:
        expected = get_csrf_token()
        supplied = request.headers.get("X-CSRF-Token", "")

        if not hmac.compare_digest(
            expected.encode(),
            supplied.encode()
        ):
            return None, (
                jsonify(error="安全驗證失敗，請重新整理"),
                403
            )

    return user["id"], None


def serialize_rule(row):
    data = dict(row)
    data.pop("account_id", None)

    actual = data.get("last_actual_value")

    data["difference"] = (
        round(actual - data["threshold"], 4)
        if actual is not None
        else None
    )

    return data


@radar_bp.get("/api/radar/rules")
def list_rules():
    account_id, error = check_access()

    if error:
        return error

    rows = get_db().execute(
        """
        SELECT *
        FROM radar_rules
        WHERE account_id = ?
        ORDER BY id DESC
        """,
        (account_id,)
    ).fetchall()

    return jsonify(
        data=[serialize_rule(row) for row in rows]
    )


@radar_bp.post("/api/radar/rules")
def create_rule():
    account_id, error = check_access(write=True)

    if error:
        return error

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="資料格式錯誤"), 400

    try:
        if not isinstance(data.get("stock_code"), str):
            raise ValueError("請選擇股票或 ETF")

        code = normalize_stock_code(
            data["stock_code"]
        )

        metric = data.get("metric")
        operator = data.get("operator")
        period = data.get("period", "3mo")
        threshold = data.get("threshold", 0)

        if type(threshold) not in (int, float):
            raise ValueError("目標數值格式錯誤")

        if not math.isfinite(threshold):
            raise ValueError("目標數值必須為有限數字")

        if abs(threshold) > 1000000000000:
            raise ValueError("目標數值超出範圍")

        if metric == "close_price":

            if threshold <= 0:
                raise ValueError("股價必須大於零")

            if operator not in ("gt", "gte", "lt", "lte"):
                raise ValueError("不支援的比較方向")

            period = "3mo"

        elif metric == "period_return_pct":

            if not (
                (operator == "gte" and threshold >= 0)
                or
                (operator == "lte" and -100 <= threshold <= 0)
            ):
                raise ValueError("漲跌幅方向或數值錯誤")

        elif metric == "ma20_gap_pct":

            if operator not in ("gt", "lt") or threshold != 0:
                raise ValueError("均價比較條件錯誤")

            period = "3mo"

        else:
            raise ValueError("不支援的追蹤條件")

        if period not in ("1mo", "3mo", "6mo", "1y"):
            raise ValueError("不支援的追蹤期間")

    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    try:
        matches = [
            stock for stock in search_stocks(code)
            if stock["stock_code"] == code
        ]
    except Exception:
        return jsonify(error="股票資料暫時無法取得"), 503

    if not matches:
        return jsonify(error="找不到此股票或 ETF"), 404

    stock_name = matches[0]["stock_name"]
    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        count = db.execute(
            """
            SELECT COUNT(*)
            FROM radar_rules
            WHERE account_id = ?
            """,
            (account_id,)
        ).fetchone()[0]

        if count >= 30:
            db.rollback()
            return jsonify(error="最多可建立30筆追蹤條件"), 400

        cursor = db.execute(
            """
            INSERT INTO radar_rules (
                account_id, stock_code, stock_name,
                metric, operator, threshold, period
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_id, code, stock_name,
                metric, operator, threshold, period
            )
        )

        db.commit()

    except sqlite3.IntegrityError:
        db.rollback()
        return jsonify(error="無法儲存，請確認條件是否重複"), 409

    return jsonify(
        message="成功新增追蹤條件",
        id=cursor.lastrowid
    ), 201


@radar_bp.delete("/api/radar/rules/<int:rule_id>")
def delete_rule(rule_id):
    account_id, error = check_access(write=True)

    if error:
        return error

    db = get_db()

    cursor = db.execute(
        """
        DELETE FROM radar_rules
        WHERE id = ? AND account_id = ?
        """,
        (rule_id, account_id)
    )

    db.commit()

    if cursor.rowcount == 0:
        return jsonify(error="找不到追蹤條件"), 404

    return jsonify(message="已刪除追蹤條件")


def update_rule(row, account_id):
    db = get_db()
    checked_at = datetime.now(timezone.utc).isoformat()

    try:
        result = get_radar_condition(
            row["stock_code"],
            row["metric"],
            row["operator"],
            row["threshold"],
            row["period"]
        )

        db.execute(
            """
            UPDATE radar_rules
            SET last_result = ?,
                last_actual_value = ?,
                last_data_date = ?,
                last_source = ?,
                last_checked_at = ?,
                last_error = ?
            WHERE id = ? AND account_id = ?
            """,
            (
                result["result"],
                result["actual_value"],
                result["data_date"],
                result["source"],
                checked_at,
                result.get("note", "") if result["result"] == "unavailable" else "",
                row["id"],
                account_id
            )
        )

        db.commit()

    except Exception:
        db.rollback()

        db.execute(
            """
            UPDATE radar_rules
            SET last_result = 'error',
                last_error = '行情更新失敗，請稍後再試',
                last_checked_at = ?
            WHERE id = ? AND account_id = ?
            """,
            (checked_at, row["id"], account_id)
        )

        db.commit()


@radar_bp.post("/api/radar/rules/<int:rule_id>/refresh")
def refresh_rule(rule_id):
    account_id, error = check_access(write=True)

    if error:
        return error

    row = get_db().execute(
        """
        SELECT *
        FROM radar_rules
        WHERE id = ? AND account_id = ?
        """,
        (rule_id, account_id)
    ).fetchone()

    if row is None:
        return jsonify(error="找不到追蹤條件"), 404

    update_rule(row, account_id)

    return list_rules()


@radar_bp.post("/api/radar/rules/refresh")
def refresh_all_rules():
    account_id, error = check_access(write=True)

    if error:
        return error

    rows = get_db().execute(
        """
        SELECT *
        FROM radar_rules
        WHERE account_id = ?
        ORDER BY id
        """,
        (account_id,)
    ).fetchall()

    for row in rows:
        update_rule(row, account_id)

    return list_rules()

@radar_bp.get("/radar")
def radar_page():
    if get_current_user() is None:
        return redirect(url_for("auth.login"))

    return render_template(
        "radar.html",
        csrf_token=get_csrf_token()
    )

@radar_bp.get("/api/radar/market-state")
def radar_market_state():
    account_id, error = check_access()
    if error:
        return error
    try:
        code = normalize_stock_code(request.args.get("code", ""))
    except ValueError:
        return jsonify(error="請選擇有效的股票或 ETF"), 400
    try:
        return jsonify(data=get_radar_market_state(code))
    except ValueError as exc:
        known = (
            "行情日期重複且數值衝突",
            "行情與交易日曆不一致，請查核實際休市資訊",
            "行情資料日超出收盤截止日",
            "沒有有效收盤價",
            "查無歷史資料",
            "交易日曆無有效日期"
        )
        message = str(exc) if str(exc) in known else "市場狀態資料不足或無法核對，請稍後重試"
        return jsonify(error=message), 422
    except Exception:
        return jsonify(error="市場行情暫時無法取得，請稍後重試"), 503
