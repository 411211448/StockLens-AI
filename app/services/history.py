import pandas as pd
import yfinance as yf

from app.services.market import (
    get_stock_quote,
    MarketDataError
)
from datetime import datetime, timedelta, timezone
from app.services.twse_history import supplement_recent_history, HistoryIntegrityError

PERIODS = {
    "1mo": 1,
    "3mo": 3,
    "6mo": 6,
    "1y": 12
}


def get_stock_history(stock_code, period="3mo"):

    if period not in PERIODS:
        raise ValueError("不支援的查詢期間")

    quote = get_stock_quote(stock_code)
    code = quote["stock_code"]

    taipei_today = datetime.now(
        timezone(timedelta(hours=8))
    ).date()

    target_date = taipei_today - timedelta(days=1)

    cutoff = min(
        pd.Timestamp(quote["trading_date"]),
        pd.Timestamp(target_date)
    )

    start = cutoff - pd.DateOffset(months=PERIODS[period])
    fetch_start = start - pd.Timedelta(days=60)
    fetch_end = cutoff + pd.Timedelta(days=1)

    try:
        df = yf.Ticker(f"{code}.TW").history(
            start=fetch_start.strftime("%Y-%m-%d"),
            end=fetch_end.strftime("%Y-%m-%d"),
            interval="1d",
            auto_adjust=False,
            actions=True,
            timeout=15
        )
    except Exception as error:
        raise MarketDataError("無法取得歷史股價") from error

    if df.empty:
        raise MarketDataError("查無歷史股價資料")

    df = df.sort_index()

    if df.index.tz is not None:
        df.index = df.index.tz_convert("Asia/Taipei")

    df = df.loc[df.index.date <= cutoff.date()].copy()
    if df.empty:
        raise MarketDataError("查無截止日期內的歷史行情")
    
    try:
        df, supplemented = supplement_recent_history(df, code, cutoff, fetch_start)
    except HistoryIntegrityError as error:
        raise MarketDataError(str(error)) from error
    integrity = df.attrs.get("history_integrity", {})
    if integrity.get("unresolved_dates"):
        raise MarketDataError("歷史交易日缺漏未完成核對，請稍後重試")

    history_warnings = df.attrs.get(
        "history_warnings", []
    )

    columns = ["Open", "High", "Low", "Close", "Volume"]

    optional_columns = ["Adj Close", "Dividends"]

    for column in optional_columns:
        if column not in df.columns:
            df[column] = float("nan")

    df = df[columns + optional_columns + ["PriceSource", "VolumeSource"]].replace(
        [float("inf"), -float("inf")],
        float("nan")
    ).dropna(subset=columns)

    # 計算均線
    df["MA5"] = df["Close"].rolling(5).mean()
    df["MA10"] = df["Close"].rolling(10).mean()
    df["MA20"] = df["Close"].rolling(20).mean()

    # 依照查詢期間篩選
    start = cutoff - pd.DateOffset(months=PERIODS[period])

    df = df.loc[df.index.date >= start.date()]

    if df.empty:
        raise MarketDataError("查詢期間內無歷史股價資料")
    if df.index.min().date() > start.date():
        # Period begins at the first actual available close. This can be a
        # weekend, holiday, recent listing, or incomplete leading coverage.
        history_warnings = history_warnings + ["期初以期間內首筆有效成交日為準"]

    def number(value):
        return round(float(value), 4) if pd.notna(value) else None

    records = []

    for trading_date, row in df.iterrows():
        records.append({
            "date": trading_date.strftime("%Y-%m-%d"),
            "open": number(row["Open"]),
            "high": number(row["High"]),
            "low": number(row["Low"]),
            "close": number(row["Close"]),
            "adj_close": number(row["Adj Close"]),
            "dividend": number(row["Dividends"]),
            "volume": int(row["Volume"]),
            "price_source": row["PriceSource"],
            "volume_source": row["VolumeSource"],
            "ma5": number(row["MA5"]),
            "ma10": number(row["MA10"]),
            "ma20": number(row["MA20"])
        })

    return {
        "stock_code": code,
        "stock_name": quote["stock_name"],
        "period": period,
        "source": (
            "Yahoo Finance + TWSE"
            if supplemented
            else "Yahoo Finance"
        ),
        "data_warning": (
            "；".join(history_warnings)
            if history_warnings
            else None
        ),
        "history_integrity": integrity,
        "records": records
    }