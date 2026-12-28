import hmac
import re

from flask import Blueprint, request, jsonify, current_app
from app.services.finance import calculate_position
from app.services.market import (
    get_stock_quote,
    MarketDataError,
    StockNotFoundError
)
from app.services.fundamentals import get_fundamentals
from app.services.technical import get_technical_analysis
from app.services.portfolio import get_portfolio_summary
from app.services.agent_context import resolve_account_token
from app.services.comparison import get_stock_comparison
from app.services.market import MarketDataError, StockNotFoundError
from app.services.market import search_stocks
from app.services.decision import verify_investment_condition

tools_bp = Blueprint("tools", __name__)


@tools_bp.post("/api/tools/calculate-position")
def position_tool():

    api_key = current_app.config.get("TOOL_API_KEY")

    if not api_key:
        return jsonify({"error": "工具尚未完成設定"}), 503

    supplied_key = request.headers.get("X-Tool-Key", "")

    if not hmac.compare_digest(
        supplied_key.encode(),
        api_key.encode()
    ):
        return jsonify({"error": "未授權存取"}), 401

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "無效的 JSON 資料"}), 400

    required = {"quantity", "average_cost", "current_price"}

    if set(data) != required:
        return jsonify({"error": "參數欄位不正確"}), 400

    quantity = data["quantity"]

    if type(quantity) is not int or not 1 <= quantity <= 1000000000:
        return jsonify({"error": "股數超出有效範圍"}), 400

    for field in ("average_cost", "current_price"):
        value = data[field]

        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{1,9}(?:\.[0-9]{1,6})?", value
        ):
            return jsonify({"error": "價格格式不正確"}), 400

    try:
        result = calculate_position(
            quantity,
            data["average_cost"],
            data["current_price"]
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    return jsonify({
        "status": "ok",
        "data": result
    })
    

@tools_bp.post("/api/tools/stock-quote")
def stock_quote_tool():

    api_key = current_app.config.get("TOOL_API_KEY")

    if not api_key:
        return jsonify({
            "error": "工具尚未完成設定"
        }), 503

    supplied_key = request.headers.get("X-Tool-Key", "")

    if not hmac.compare_digest(
        supplied_key.encode(),
        api_key.encode()
    ):
        return jsonify({
            "error": "未授權存取"
        }), 401

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "無效的 JSON 資料"
        }), 400

    if set(data) != {"stock_code"}:
        return jsonify({
            "error": "參數欄位不正確"
        }), 400

    stock_code = data["stock_code"]

    if not isinstance(stock_code, str):
        return jsonify({
            "error": "股票代號必須為字串"
        }), 400

    try:
        result = get_stock_quote(stock_code)

    except ValueError as error:
        return jsonify({
            "error": str(error)
        }), 400

    except StockNotFoundError as error:
        return jsonify({
            "error": str(error)
        }), 404

    except MarketDataError:
        return jsonify({
            "error": "目前無法取得股票資料"
        }), 502

    return jsonify({
        "status": "ok",
        "data": result
    })
    
def _read_tool_request(required_fields):

    api_key = current_app.config.get("TOOL_API_KEY")

    if not api_key:
        return None, (
            jsonify({"error": "工具尚未完成設定"}),
            503
        )

    supplied_key = request.headers.get("X-Tool-Key", "")

    if not hmac.compare_digest(
        supplied_key.encode(),
        api_key.encode()
    ):
        return None, (
            jsonify({"error": "未授權存取"}),
            401
        )

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return None, (
            jsonify({"error": "無效的 JSON 資料"}),
            400
        )

    if set(data) != required_fields:
        return None, (
            jsonify({"error": "參數欄位不正確"}),
            400
        )

    return data, None


@tools_bp.post("/api/tools/fundamentals")
def fundamentals_tool():

    data, error = _read_tool_request({"stock_code"})

    if error is not None:
        return error

    stock_code = data["stock_code"]

    if not isinstance(stock_code, str) or not stock_code.strip():
        return jsonify({
            "error": "股票代號必須為非空字串"
        }), 400

    try:
        result = get_fundamentals(stock_code)

    except StockNotFoundError as error:
        return jsonify({"error": str(error)}), 404

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except MarketDataError:
        return jsonify({
            "error": "目前無法取得基本面資料"
        }), 502

    return jsonify({
        "status": "ok",
        "data": result
    })


@tools_bp.post("/api/tools/technical-analysis")
def technical_analysis_tool():

    data, error = _read_tool_request({
        "stock_code",
        "period"
    })

    if error is not None:
        return error

    stock_code = data["stock_code"]
    period = data["period"]

    if not isinstance(stock_code, str) or not stock_code.strip():
        return jsonify({
            "error": "股票代號必須為非空字串"
        }), 400

    if not isinstance(period, str) or period not in {
        "1mo", "3mo", "6mo", "1y"
    }:
        return jsonify({
            "error": "不支援的查詢期間"
        }), 400

    try:
        result = get_technical_analysis(
            stock_code,
            period
        )

    except StockNotFoundError as error:
        return jsonify({"error": str(error)}), 404

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except MarketDataError:
        return jsonify({
            "error": "目前無法取得技術面資料"
        }), 502

    return jsonify({
        "status": "ok",
        "data": result
    })
    
@tools_bp.post("/api/tools/portfolio-summary")
def portfolio_summary_tool():

    data, error = _read_tool_request(set())

    if error is not None:
        return error

    account_id = resolve_account_token(
        request.headers.get("X-Account-Token", "")
    )

    if account_id is None:
        return jsonify({
            "status": "error",
            "error": "會員授權無效或已過期"
        }), 401

    try:
        result = get_portfolio_summary(account_id)

    except ValueError as error:
        return jsonify({
            "error": str(error)
        }), 409

    return jsonify({
        "status": "ok",
        "data": result
    })
    
@tools_bp.post("/api/tools/stock-comparison")
def stock_comparison_tool():

    data, error = _read_tool_request({
        "stock_a",
        "stock_b",
        "period"
    })

    if error is not None:
        return error

    try:
        result = get_stock_comparison(
            data["stock_a"],
            data["stock_b"],
            data["period"]
        )

    except ValueError as error:
        return jsonify({
            "error": str(error)
        }), 400

    except StockNotFoundError as error:
        return jsonify({
            "error": str(error)
        }), 404

    except MarketDataError as error:
        return jsonify({
            "error": str(error)
        }), 502

    result.pop("chart", None)

    return jsonify({
        "status": "ok",
        "data": result
    })
    
@tools_bp.post("/api/tools/stock-search")
def stock_search_tool():

    data, error = _read_tool_request({"keyword"})

    if error is not None:
        return error

    keyword = data["keyword"]

    if not isinstance(keyword, str) or not keyword.strip():
        return jsonify({
            "status": "error",
            "message": "請輸入股票名稱或代號"
        }), 400

    try:
        results = search_stocks(keyword.strip())

    except MarketDataError:
        return jsonify({
            "status": "error",
            "message": "暫時無法取得股票清單"
        }), 502

    return jsonify({
        "status": "ok",
        "data": results
    })
    
@tools_bp.post("/api/tools/decision-check")
def decision_check_tool():

    data, error = _read_tool_request({
        "stock_code",
        "metric",
        "operator",
        "threshold",
        "period"
    })

    if error is not None:
        return error

    try:
        result = verify_investment_condition(
            data["stock_code"],
            data["metric"],
            data["operator"],
            data["threshold"],
            data["period"]
        )

        return jsonify({
            "status": "ok",
            "data": result
        })

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except StockNotFoundError:
        return jsonify({
            "status": "error",
            "message": "查無股票代號"
        }), 404

    except MarketDataError:
        return jsonify({
            "status": "error",
            "message": "暫時無法取得驗證資料"
        }), 502

# Aggregate research tools: private read-only, requires tool key AND short-lived account research token.
from app.services.agent_context import resolve_research_account_token
from app.services.agent_research import learning_summary, radar_summary


@tools_bp.post("/api/tools/learning-report")
def learning_report_tool():
    data, error = _read_tool_request({"period"})
    if error is not None:
        return error
    account_id = resolve_research_account_token(request.headers.get("X-Account-Token", ""))
    if account_id is None:
        return jsonify(status="error", error="會員研究授權無效或已過期"), 401
    try:
        result = learning_summary(account_id, data["period"])
    except ValueError as exc:
        return jsonify(status="error", error=str(exc)), 400
    response = jsonify(status="ok", data=result)
    response.headers["Cache-Control"] = "no-store"
    return response


@tools_bp.post("/api/tools/radar-summary")
def radar_summary_tool():
    data, error = _read_tool_request(set())
    if error is not None:
        return error
    account_id = resolve_research_account_token(request.headers.get("X-Account-Token", ""))
    if account_id is None:
        return jsonify(status="error", error="會員研究授權無效或已過期"), 401
    response = jsonify(status="ok", data=radar_summary(account_id))
    response.headers["Cache-Control"] = "no-store"
    return response

