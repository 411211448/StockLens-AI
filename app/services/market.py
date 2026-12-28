import re
import math
import requests
from datetime import date, datetime, timedelta, timezone
import time
from functools import lru_cache



TWSE_API_URL = (
    "https://openapi.twse.com.tw/v1/"
    "exchangeReport/STOCK_DAY_ALL"
)


class MarketDataError(Exception):
    pass


class StockNotFoundError(Exception):
    pass


def parse_number(value):
    if value is None:
        return None

    value = str(value).replace(",", "").strip()

    if value in ("", "--", "---", "N/A"):
        return None

    number = float(value)

    return number if math.isfinite(number) else None


def normalize_stock_code(stock_code):
    stock_code = str(stock_code).strip().upper()

    if not re.fullmatch(r"[0-9]{4,6}[A-Z]?", stock_code):
        raise ValueError("股票代號格式錯誤")

    return stock_code


def fetch_daily_records():
    try:
        response = requests.get(
            TWSE_API_URL,
            timeout=(3, 15)
        )

        response.raise_for_status()
        records = response.json()

    except (requests.RequestException, ValueError) as exc:
        raise MarketDataError(
            "證交所資料取得失敗"
        ) from exc

    if not isinstance(records, list) or not records:
        raise MarketDataError("證交所未回傳有效資料")

    return records


def parse_stock_quote(stock):
    try:
        raw_date = str(stock["Date"])

        trading_date = date(
            int(raw_date[:-4]) + 1911,
            int(raw_date[-4:-2]),
            int(raw_date[-2:])
        ).isoformat()

        return {
            "stock_code": stock["Code"],
            "stock_name": stock["Name"],
            "trading_date": trading_date,
            "open_price": parse_number(stock.get("OpeningPrice")),
            "high_price": parse_number(stock.get("HighestPrice")),
            "low_price": parse_number(stock.get("LowestPrice")),
            "close_price": parse_number(stock.get("ClosingPrice")),
            "volume": parse_number(stock.get("TradeVolume")),
            "market": "TWSE",
            "source": "臺灣證券交易所",
            "data_type": "每日成交資訊"
        }

    except (ValueError, KeyError, TypeError) as exc:
        raise MarketDataError("股票資料格式異常") from exc

def get_market_cutoff_date():
    taipei_today = datetime.now(
        timezone(timedelta(hours=8))
    ).date()

    return taipei_today - timedelta(days=1)


def fetch_historical_quote(quote, cutoff):

    month = cutoff.replace(day=1)

    for _ in range(2):

        try:
            response = requests.get(
                "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY",
                params={
                    "date": month.strftime("%Y%m%d"),
                    "stockNo": quote["stock_code"],
                    "response": "json"
                },
                timeout=(3, 15)
            )

            response.raise_for_status()
            report = response.json()

        except (requests.RequestException, ValueError) as exc:
            raise MarketDataError(
                "歷史行情取得失敗"
            ) from exc

        candidates = []

        if isinstance(report, dict) and report.get("stat") == "OK":

            for raw in report.get("data", []):

                try:
                    row = dict(zip(report["fields"], raw))

                    year, m, d = map(
                        int, row["日期"].split("/")
                    )

                    trading_date = date(year + 1911, m, d)

                    if trading_date > cutoff:
                        continue

                    close = parse_number(row["收盤價"])

                    if close is None or close <= 0:
                        continue

                    candidates.append({
                        **quote,
                        "trading_date": trading_date.isoformat(),
                        "open_price": parse_number(row["開盤價"]),
                        "high_price": parse_number(row["最高價"]),
                        "low_price": parse_number(row["最低價"]),
                        "close_price": close,
                        "volume": parse_number(row["成交股數"]),
                        "data_type": "個股歷史成交資訊"
                    })

                except (ValueError, KeyError, TypeError):
                    continue

        if candidates:
            return max(
                candidates,
                key=lambda item: item["trading_date"]
            )

        month = (
            month - timedelta(days=1)
        ).replace(day=1)

    return None


def resolve_daily_quote(stock, cutoff):

    quote = parse_stock_quote(stock)

    trading_date = date.fromisoformat(
        quote["trading_date"]
    )

    valid = (
        trading_date <= cutoff
        and quote["close_price"] is not None
        and quote["close_price"] > 0
    )

    if trading_date != cutoff or not valid:

        try:
            historical = fetch_historical_quote(
                quote, cutoff
            )

        except MarketDataError:
            historical = None

        if historical is not None:
            if not valid or historical["trading_date"] >= quote["trading_date"]:
                quote = historical
                valid = True

    if not valid:
        raise MarketDataError(
            "無法取得前一交易日的有效收盤行情"
        )

    quote["target_date"] = cutoff.isoformat()

    quote["data_warning"] = (
        "資料日期早於目標日期，可能為休市、停牌或資料延遲。"
        if quote["trading_date"] < cutoff.isoformat()
        else None
    )

    return quote

def get_stock_quotes(stock_codes):

    codes = {
        normalize_stock_code(code)
        for code in stock_codes
    }

    if not codes:
        return {}

    cutoff = get_market_cutoff_date()

    quotes = {
        code: None
        for code in codes
    }

    records = fetch_daily_records()

    for stock in records:

        if not isinstance(stock, dict):
            continue

        code = stock.get("Code")

        if not isinstance(code, str) or code not in codes:
            continue

        try:
            quotes[code] = resolve_daily_quote(
                stock, cutoff
            )

        except MarketDataError:
            continue

    return quotes

def get_stock_quote(stock_code):

    stock_code = normalize_stock_code(stock_code)
    cutoff = get_market_cutoff_date()

    records = fetch_daily_records()

    for stock in records:

        if not isinstance(stock, dict):
            continue

        if stock.get("Code") == stock_code:
            return resolve_daily_quote(stock, cutoff)

    raise StockNotFoundError(
        f"查無股票代號 {stock_code}"
    )

@lru_cache(maxsize=2)
def _stock_search_catalog(cache_slot):
    try:
        response = requests.get(
            TWSE_API_URL,
            timeout=(3, 15)
        )
        response.raise_for_status()
        rows = response.json()

    except (requests.RequestException, ValueError) as error:
        raise MarketDataError("無法取得股票清單") from error

    if not isinstance(rows, list) or not rows:
        raise MarketDataError("股票清單資料異常")

    stocks = []

    for row in rows:
        code = str(row.get("Code", "")).strip()
        name = str(row.get("Name", "")).strip()

        if code and name:
            stocks.append({
                "stock_code": code,
                "stock_name": name
            })

    return stocks


def search_stocks(keyword):
    keyword = keyword.strip().casefold()

    if not keyword:
        return []

    stocks = _stock_search_catalog(
        int(time.monotonic() // 300)
    )

    results = []

    for stock in stocks:
        code = stock["stock_code"].casefold()
        name = stock["stock_name"].casefold()

        if keyword in code or keyword in name:
            results.append(stock)

    results.sort(key=lambda stock: (
        0 if keyword in (
            stock["stock_code"].casefold(),
            stock["stock_name"].casefold()
        ) else 1,
        stock["stock_code"]
    ))

    return results[:10]