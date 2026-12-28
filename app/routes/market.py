from flask import Blueprint, request, jsonify, render_template

from app.services.market import (
    get_stock_quote,
    MarketDataError,
    StockNotFoundError
)

from app.services.market import search_stocks
from app.services.history import get_stock_history
from app.services.fundamentals import get_fundamentals
from app.services.comparison import get_stock_comparison
from app.routes.auth import get_current_user
from app.services.market import MarketDataError, StockNotFoundError
from app.services.decision import verify_investment_condition

market_bp = Blueprint("market", __name__)


@market_bp.get("/api/market/quote")
def market_quote():

    stock_code = request.args.get(
        "stock_code", ""
    ).strip()

    if not stock_code:
        return jsonify({
            "error": "請輸入股票代號"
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
    
@market_bp.get("/market")
def market_page():
    return render_template("market.html")

@market_bp.get("/api/market/search")
def market_search():
    keyword = request.args.get("q", "").strip()

    if not keyword:
        return jsonify({
            "status": "ok",
            "data": []
        })

    try:
        results = search_stocks(keyword)

        return jsonify({
            "status": "ok",
            "data": results
        })

    except MarketDataError:
        return jsonify({
            "error": "目前無法取得股票清單"
        }), 502
        
@market_bp.get("/api/market/history")
def market_history():

    stock_code = request.args.get(
        "stock_code", ""
    ).strip()

    period = request.args.get("period", "3mo")

    if not stock_code:
        return jsonify({
            "error": "請輸入股票代號"
        }), 400

    try:
        result = get_stock_history(
            stock_code,
            period
        )

        return jsonify({
            "status": "ok",
            "data": result
        })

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
        
@market_bp.get("/api/market/fundamentals")
def market_fundamentals():

    stock_code = request.args.get(
        "stock_code", ""
    ).strip()

    if not stock_code:
        return jsonify({
            "error": "請輸入股票代號"
        }), 400

    try:
        result = get_fundamentals(stock_code)

        return jsonify({
            "status": "ok",
            "data": result
        })

    except StockNotFoundError as error:
        return jsonify({
            "error": str(error)
        }), 404

    except ValueError as error:
        return jsonify({
            "error": str(error)
        }), 400

    except MarketDataError as error:
        return jsonify({
            "error": str(error)
        }), 502
        
@market_bp.get("/api/market/comparison")
def market_comparison():

    if get_current_user() is None:
        return jsonify({
            "status": "error",
            "message": "請先登入帳號"
        }), 401

    stock_a = request.args.get("stock_a", "")
    stock_b = request.args.get("stock_b", "")
    period = request.args.get("period", "1y")

    try:
        result = get_stock_comparison(
            stock_a,
            stock_b,
            period
        )

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except StockNotFoundError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 404

    except MarketDataError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 502

    return jsonify({
        "status": "ok",
        "data": result
    })
    
@market_bp.get("/api/market/decision-check")
def market_decision_check():

    if get_current_user() is None:
        return jsonify({
            "status": "error",
            "message": "請先登入"
        }), 401

    try:
        result = verify_investment_condition(
            request.args.get("stock_code", ""),
            request.args.get("metric", ""),
            request.args.get("operator", ""),
            request.args.get("threshold", ""),
            request.args.get("period", "3mo")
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