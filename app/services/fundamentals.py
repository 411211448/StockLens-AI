import math
import time
import yfinance as yf

from datetime import datetime, timezone
from functools import lru_cache

from app.services.market import (
    get_stock_quote,
    MarketDataError
)


def safe_number(value, multiplier=1):
    try:
        number = float(value) * multiplier

        if not math.isfinite(number):
            return None

        return round(number, 4)

    except (TypeError, ValueError, OverflowError):
        return None


@lru_cache(maxsize=128)
def _get_yahoo_fundamentals(stock_code, cache_slot):

    try:
        info = yf.Ticker(f"{stock_code}.TW").info

    except Exception as error:
        raise MarketDataError("無法取得金融指標") from error

    if not info or not info.get("quoteType"):
        raise MarketDataError("金融指標資料不完整")

    return info, datetime.now(timezone.utc).isoformat()


def get_fundamentals(stock_code):

    quote = get_stock_quote(stock_code)

    code = quote["stock_code"]

    info, retrieved_at = _get_yahoo_fundamentals(
        code,
        int(time.monotonic() // 900)
    )

    asset_type = info["quoteType"]

    metrics = {
        "pe": safe_number(
            info.get("trailingPE")
        ),

        "eps": safe_number(
            info.get("trailingEps")
        ),

        "roe_pct": safe_number(
            info.get("returnOnEquity"), 100
        ),

        "dividend_yield_pct": safe_number(
            info.get("dividendYield")
        ),

        "net_margin_pct": safe_number(
            info.get("profitMargins"), 100
        ),

        "pb": safe_number(
            info.get("priceToBook")
        )
    }

    not_applicable = []

    # ETF 不使用一般公司的財務指標
    if asset_type == "ETF":
        not_applicable = [
            "eps",
            "roe_pct",
            "net_margin_pct",
            "pb"
        ]

        for key in not_applicable:
            metrics[key] = None

    elif asset_type != "EQUITY":
        raise MarketDataError("目前不支援此商品類型")

    return {
        "stock_code": code,
        "stock_name": quote["stock_name"],
        "asset_type": asset_type,
        "source": "Yahoo Finance",
        "retrieved_at": retrieved_at,
        "metrics": metrics,
        "not_applicable": not_applicable
    }