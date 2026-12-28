import math
import re

from statistics import stdev

from app.services.history import (
    get_stock_history,
    PERIODS
)

from app.services.market import MarketDataError


def valid_number(value):
    if type(value) not in (int, float):
        return False

    return math.isfinite(value)


def get_rows(history):
    rows = {}

    for row in history["records"]:
        price = row.get("close")

        if valid_number(price) and price > 0:
            rows[row["date"]] = row

    return rows


def calculate_metrics(history, rows, dates, *, missing_inside=False):

    prices = [rows[day]["close"] for day in dates]

    first_price = prices[0]
    last_price = prices[-1]

    price_return = (
        last_price / first_price - 1
    ) * 100

    daily_returns = [
        prices[i] / prices[i - 1] - 1
        for i in range(1, len(prices))
    ]

    volatility = (
        stdev(daily_returns) * math.sqrt(252) * 100
    )

    peak = prices[0]
    max_drawdown = 0

    for price in prices:
        peak = max(peak, price)

        drawdown = (price / peak - 1) * 100

        max_drawdown = min(
            max_drawdown,
            drawdown
        )

    dividends = [
        row.get("dividend")
        for day, row in rows.items()
        if dates[0] < day <= dates[-1]
    ]

    dividend_total = None
    dividend_yield = None

    if not missing_inside and dividends and all(
        valid_number(value) and value >= 0
        for value in dividends
    ):
        dividend_total = sum(dividends)

        dividend_yield = (
            dividend_total / first_price * 100
        )

    adj_first = rows[dates[0]].get("adj_close")
    adj_last = rows[dates[-1]].get("adj_close")

    adjusted_return = None

    if (
        valid_number(adj_first)
        and valid_number(adj_last)
        and adj_first > 0
        and adj_last > 0
    ):
        adjusted_return = (
            adj_last / adj_first - 1
        ) * 100

    def rounded(value):
        return round(value, 2) if value is not None else None

    return {
        "stock_code": history["stock_code"],
        "stock_name": history["stock_name"],

        "first_close": first_price,
        "last_close": last_price,

        "price_return_pct": rounded(price_return),
        "annualized_volatility_pct": rounded(volatility),
        "max_drawdown_pct": rounded(max_drawdown),

        "highest_close": max(prices),
        "lowest_close": min(prices),

        "dividend_per_share": rounded(dividend_total),
        "period_dividend_yield_pct": rounded(dividend_yield),

        "adjusted_return_pct": rounded(adjusted_return)
    }


def compare_histories(history_a, history_b, period):

    rows_a = get_rows(history_a)
    rows_b = get_rows(history_b)

    common_dates = sorted(
        set(rows_a) & set(rows_b)
    )

    if len(common_dates) < 3:
        raise MarketDataError(
            "共同交易日不足，無法進行比較"
        )

    all_dates = set(rows_a) | set(rows_b)
    only_a = sorted(set(rows_a) - set(rows_b))
    only_b = sorted(set(rows_b) - set(rows_a))
    inside = lambda dates: any(common_dates[0] < day <= common_dates[-1] for day in dates)

    metrics_a = calculate_metrics(
        history_a, rows_a, common_dates, missing_inside=inside(only_b)
    )
    metrics_b = calculate_metrics(
        history_b, rows_b, common_dates, missing_inside=inside(only_a)
    )

    chart = []

    base_a = rows_a[common_dates[0]]["close"]
    base_b = rows_b[common_dates[0]]["close"]

    for day in common_dates:
        chart.append({
            "date": day,
            "a": round(
                rows_a[day]["close"] / base_a * 100, 2
            ),
            "b": round(
                rows_b[day]["close"] / base_b * 100, 2
            ),
            "close_a": rows_a[day]["close"],
            "close_b": rows_b[day]["close"]
        })

    overlap_pct = round(
        len(common_dates) / len(all_dates) * 100,
        2
    )

    return {
        "period": period,
        "start_date": common_dates[0],
        "end_date": common_dates[-1],
        "trading_days": len(common_dates),
        "overlap_pct": overlap_pct,
        "date_alignment": {
            "union_days": len(all_dates),
            "only_a": only_a,
            "only_b": only_b
        },
        "stocks": [metrics_a, metrics_b],
        "chart": chart,

        "source": (
            "Yahoo Finance + TWSE"
            if any(
                "TWSE" in history.get("source", "")
                for history in (history_a, history_b)
            )
            else "Yahoo Finance"
        ),
        "note": (
            "使用共同交易日收盤價比較，"
            "價格報酬率不含股息。"
            "波動率以一年252個交易日估算；"
            "若交易日缺漏，風險估計可能失真。"
            "還原報酬率依資料商調整收盤價計算，"
            "期間股息按除息交易日（不含期初日）統計，"
            "不代表期間已領取現金。期間股息率以期初收盤價為分母，"
            "未計入手續費及交易稅。"
            + (" 兩標的來源日期不完全相同；波動率可能受非連續交易間隔影響，"
               "日期重疊率為交集/聯集，非官方資料完整率。"
               "若標的在共同區間內缺少另一標的有資料的日期，其期間股息暫不確定。"
               if only_a or only_b else "")
        )
    }


def get_stock_comparison(stock_a, stock_b, period="1y"):

    if not isinstance(stock_a, str) or not isinstance(stock_b, str):
        raise ValueError("股票代號必須為字串")

    stock_a = stock_a.strip().upper()
    stock_b = stock_b.strip().upper()

    for code in (stock_a, stock_b):
        if not re.fullmatch(r"[0-9]{4,6}[A-Z]?", code):
            raise ValueError("股票代號格式不正確")

    if stock_a == stock_b:
        raise ValueError("請選擇不同的股票代號")

    if period not in PERIODS:
        raise ValueError("不支援的分析期間")

    history_a = get_stock_history(stock_a, period)
    history_b = get_stock_history(stock_b, period)

    return compare_histories(
        history_a,
        history_b,
        period
    )