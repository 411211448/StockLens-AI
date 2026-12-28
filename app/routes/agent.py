import requests
import json
import re
import hashlib
import hmac
import sqlite3
import math
from threading import Lock
from time import perf_counter
from uuid import UUID, uuid4
from flask import Blueprint, request, jsonify, current_app
from flask import session
from app.routes.auth import get_current_user
from app.services.agent_context import issue_account_token
from app.services.agent_presentation import extract_learning_snapshot
from app.services.chat_history import (
    create_conversation,
    get_conversation,
    list_conversations,
    get_messages,
    save_message,
    rename_conversation,
    delete_conversation,
    build_agent_prompt
)

agent_bp = Blueprint("agent", __name__, url_prefix="/api/agent")

# Local Flask serves requests in threads. Reject a second request to the same
# conversation while one is active. A multi-process deployment would need a
# shared lock/queue; this is intentionally scoped to the local demo.
_active_guard = Lock()
_active_chats = set()

TOOL_LABELS = {
    "get_stock_quote": "股票報價查詢",
    "get_fundamentals": "基本面分析",
    "get_technical_analysis": "技術面分析",
    "http_request1": "持股損益計算",
    "http_request_1": "持股損益計算",
    "calculate_position": "持股損益計算",
    "calculator": "數學計算",
    "get_portfolio_summary": "個人投資組合查詢",
    "get_stock_comparison": "股票與 ETF 量化比較",
    "search_stocks": "股票名稱與代號搜尋",
    "get_learning_report": "個人投資學習報告",
    "get_radar_summary": "個人投資雷達追蹤",
    "verify_investment_condition": "投資條件驗證",
}


def get_tool_status(observation, depth=0, *, tool=None):
    if depth > 5:
        return "called"

    if isinstance(observation, str):
        if len(observation) > 200000:
            return "called"
        try:
            observation = json.loads(observation)
        except (ValueError, TypeError, RecursionError):
            return "called"

    # Calculator may return a bare finite number instead of the Flask
    # {status, data} envelope. Never apply this rule to financial tools.
    if tool == "calculator" and type(observation) in (int, float):
        try:
            return "success" if math.isfinite(observation) else "called"
        except OverflowError:
            return "called"

    if isinstance(observation, list):
        if len(observation) > 50:
            return "called"
        statuses = [
            get_tool_status(item, depth + 1, tool=tool)
            for item in observation
        ]
        if "error" in statuses:
            return "error"
        if statuses and all(status == "success" for status in statuses):
            return "success"

    if isinstance(observation, dict):
        if (
            observation.get("status") == "error"
            or observation.get("error")
            or any(type(observation.get(key)) is int and observation[key] >= 400
                   for key in ("statusCode", "status_code"))
        ):
            return "error"

        if (
            observation.get("status") == "ok"
            and isinstance(observation.get("data"), (dict, list))
        ):
            return "success"

        statuses = [
            get_tool_status(observation[key], depth + 1, tool=tool)
            for key in ("response", "output", "body", "json")
            if key in observation
        ]
        if "error" in statuses:
            return "error"
        if statuses and all(status == "success" for status in statuses):
            return "success"

    return "called"


def extract_tool_calls(result):
    steps = result.get("intermediateSteps")

    if not isinstance(steps, list):
        return []

    tool_calls = []

    for step in steps:
        if not isinstance(step, dict):
            continue

        action = step.get("action")

        if not isinstance(action, dict):
            continue

        raw_name = action.get("tool")

        if not isinstance(raw_name, str):
            continue

        tool_name = re.sub(
            r"[^a-zA-Z0-9_]+",
            "_",
            raw_name
        ).strip("_").lower()

        label = TOOL_LABELS.get(tool_name)

        if not label:
            continue

        tool_calls.append({
            "tool": tool_name,
            "label": label,
            "status": get_tool_status(
                step.get("observation"), tool=tool_name
            )
        })

    return tool_calls


@agent_bp.before_request
def validate_agent_csrf():
    if request.method in ("POST", "PATCH", "DELETE"):
        expected = session.get("_csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token", "")

        if not expected or not hmac.compare_digest(
            expected.encode("utf-8"),
            supplied.encode("utf-8")
        ):
            return jsonify({
                "status": "error",
                "message": "安全驗證失敗，請重新整理頁面"
            }), 403


@agent_bp.get("/conversations")
def conversation_list():
    user = get_current_user()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "請先登入帳號"
        }), 401

    keyword = request.args.get("q", "")

    return jsonify({
        "status": "ok",
        "conversations": list_conversations(
            user["id"], keyword
        )
    })


@agent_bp.get("/conversations/<uuid:conversation_id>")
def conversation_detail(conversation_id):
    user = get_current_user()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "請先登入帳號"
        }), 401

    conversation_id = str(conversation_id)

    conversation = get_conversation(
        user["id"], conversation_id
    )

    if conversation is None:
        return jsonify({
            "status": "error",
            "message": "找不到此對話"
        }), 404

    return jsonify({
        "status": "ok",
        "conversation": conversation,
        "messages": get_messages(
            user["id"], conversation_id
        )
    })


@agent_bp.patch("/conversations/<uuid:conversation_id>")
def conversation_rename(conversation_id):
    user = get_current_user()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "請先登入帳號"
        }), 401

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "無效的請求資料"
        }), 400

    try:
        updated = rename_conversation(
            user["id"],
            str(conversation_id),
            data.get("title")
        )

    except ValueError:
        return jsonify({
            "status": "error",
            "message": "標題必須介於 1 至 80 字元"
        }), 400

    if not updated:
        return jsonify({
            "status": "error",
            "message": "找不到此對話"
        }), 404

    return jsonify({"status": "ok"})


@agent_bp.delete("/conversations/<uuid:conversation_id>")
def conversation_delete(conversation_id):
    user = get_current_user()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "請先登入帳號"
        }), 401

    with _active_guard:
        if (user["id"], str(conversation_id)) in _active_chats:
            return jsonify({
                "status": "error",
                "message": "此對話正在處理問題，請等待完成再刪除"
            }), 409
        deleted = delete_conversation(user["id"], str(conversation_id))

    if not deleted:
        return jsonify({
            "status": "error",
            "message": "找不到此對話"
        }), 404

    return jsonify({"status": "ok"})


@agent_bp.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "請提供有效的 JSON 資料"
        }), 400

    message = data.get("message")

    if not isinstance(message, str) or not message.strip():
        return jsonify({
            "status": "error",
            "message": "請輸入訊息"
        }), 400

    message = message.strip()

    if len(message) > 2000:
        return jsonify({
            "status": "error",
            "message": "訊息長度不得超過 2000 字元"
        }), 400

    session_id = data.get("session_id")

    if session_id is None:
        session_id = str(uuid4())
    else:
        try:
            session_id = str(UUID(session_id))
        except (ValueError, TypeError, AttributeError):
            return jsonify({
                "status": "error",
                "message": "無效的對話識別碼"
            }), 400
            
    user = get_current_user()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "請先登入帳號"
        }), 401


    account_id = user["id"]
    conversation_id = session_id
    key = (account_id, conversation_id)
    with _active_guard:
        if key in _active_chats:
            return jsonify({
                "status": "error",
                "message": "此對話正在處理另一個問題，請等待完成"
            }), 409
        _active_chats.add(key)

    try:
        return run_agent_chat(account_id, conversation_id, message)
    finally:
        with _active_guard:
            _active_chats.discard(key)


def run_agent_chat(account_id, conversation_id, message):
    webhook_url = current_app.config.get("AGENT_WEBHOOK_URL")
    webhook_key = current_app.config.get("AGENT_WEBHOOK_KEY")
    if not webhook_url or not webhook_key:
        return jsonify({
            "status": "error",
            "message": "AI 服務尚未完成設定"
        }), 503

    try:
        conversation = get_conversation(account_id, conversation_id)
        if conversation is None:
            try:
                create_conversation(account_id, conversation_id)
            except sqlite3.IntegrityError:
                return jsonify({
                    "status": "error",
                    "message": "無法存取此對話"
                }), 404

        # Build history before saving this question, to avoid duplicating it.
        agent_prompt = build_agent_prompt(account_id, conversation_id, message)
        account_token = issue_account_token(account_id)
        save_message(account_id, conversation_id, role="user", content=message)
    except PermissionError:
        return jsonify({
            "status": "error",
            "message": "無法存取此對話"
        }), 404
    except sqlite3.Error:
        current_app.logger.warning("Agent conversation storage unavailable")
        return jsonify({
            "status": "error",
            "message": "無法儲存研究訊息"
        }), 503

    session_id = hashlib.sha256(
        f"{account_id}:{conversation_id}".encode("utf-8")
    ).hexdigest()

    started = perf_counter()

    def failed(message, code, http_status):
        # Preserve safe failure text in history, never raw provider messages.
        try:
            save_message(
                account_id, conversation_id, role="assistant",
                content=message, status="error",
                elapsed_ms=round((perf_counter() - started) * 1000)
            )
        except (sqlite3.Error, PermissionError):
            current_app.logger.warning("Agent could not save safe failure status")
        return jsonify({
            "status": "error", "message": message, "error_code": code,
            "conversation_id": conversation_id
        }), http_status

    try:
        response = requests.post(
            webhook_url,
            headers={"X-Agent-Key": webhook_key},
            json={
                "message": message,
                "agent_prompt": agent_prompt,
                "session_id": session_id,
                "account_token": account_token
            },
            timeout=(3, 90),
            allow_redirects=False
        )

        if response.status_code != 200:
            current_app.logger.warning("Agent upstream HTTP %s", response.status_code)
            # n8n may wrap a Gemini error as a generic HTTP 500. Recognise
            # this specific error only if the upstream response contains it.
            detail = response.text[:20000].lower()
            if "function call turn comes immediately" in detail:
                return failed(
                    "AI 模型拒絕對話與工具訊息格式，請檢查代理人設定後再試",
                    "model_message_sequence", 502
                )
            if response.status_code == 429:
                return failed("AI 服務使用量受限，請稍後再試", "upstream_rate_limit", 503)
            return failed("AI 服務回應異常，請稍後再試", "upstream_error", 502)

        result = response.json()
        output = result.get("output") if isinstance(result, dict) else None
        if not isinstance(output, str) or not output.strip():
            return failed("AI 未回傳有效的分析結果", "invalid_output", 502)

        tool_calls = extract_tool_calls(result)
        elapsed_ms = round((perf_counter() - started) * 1000)
        try:
            save_message(
                account_id, conversation_id, role="assistant",
                content=output, tool_calls=tool_calls, elapsed_ms=elapsed_ms
            )
        except (sqlite3.Error, PermissionError):
            return jsonify({
                "status": "error",
                "message": "AI 已完成分析，但無法儲存回答",
                "conversation_id": conversation_id
            }), 503

        return jsonify({
            "status": "ok",
            "conversation_id": conversation_id,
            "output": output,
            "elapsed_ms": elapsed_ms,
            "tool_trace_available": isinstance(result.get("intermediateSteps"), list),
            "tool_calls": tool_calls,
            "learning_report_snapshot": extract_learning_snapshot(result, tool_calls)
        })

    except requests.exceptions.Timeout:
        return failed("AI 回應逾時，請稍後再試", "upstream_timeout", 504)
    except (requests.exceptions.RequestException, ValueError):
        return failed("目前無法取得有效的 AI 服務回應", "upstream_unavailable", 502)


@agent_bp.after_request
def prevent_agent_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response
