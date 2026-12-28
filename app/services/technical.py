from app.services.history import get_stock_history


def get_technical_analysis(stock_code, period="3mo", *, history=None):

    if history is None:
        history = get_stock_history(stock_code, period)
    if (history.get("history_integrity") or {}).get("unresolved_dates"):
        from app.services.market import MarketDataError
        raise MarketDataError("歷史交易日缺漏未完成核對")
    records = history["records"]

    first = records[0]
    latest = records[-1]

    first_close = first["close"]
    latest_close = latest["close"]

    price_return = None

    if first_close > 0:
        price_return = round(
            (latest_close - first_close)
            / first_close * 100,
            2
        )

    avg_volume_5d = None

    volumes = records[-5:]
    volume_sources = {r.get("volume_source") for r in volumes}
    if len(volumes) == 5 and len(volume_sources) == 1:
        avg_volume_5d = round(
            sum(row["volume"] for row in records[-5:]) / 5,
            2
        )

    def compare_ma(ma):
        if ma is None:
            return "unavailable"

        if latest_close > ma:
            return "above"

        if latest_close < ma:
            return "below"

        return "equal"

    return {
        "stock_code": history["stock_code"],
        "stock_name": history["stock_name"],
        "period": period,
        "start_date": first["date"],
        "end_date": latest["date"],
        "trading_days": len(records),

        "first_close": first_close,
        "latest_close": latest_close,

        "period_high": max(
            row["high"] for row in records
        ),

        "period_low": min(
            row["low"] for row in records
        ),

        "price_return_pct": price_return,

        "latest_volume": latest["volume"],
        "latest_volume_source": latest.get("volume_source", history["source"]),
        "average_volume_5d_source": ((next(iter(volume_sources)) or history["source"])
                                     if avg_volume_5d is not None else None),
        "history_integrity": history.get("history_integrity"),
        "data_warning": history.get("data_warning"),
        "average_volume_5d": avg_volume_5d,

        "ma5": latest["ma5"],
        "ma10": latest["ma10"],
        "ma20": latest["ma20"],

        "close_vs_ma5": compare_ma(latest["ma5"]),
        "close_vs_ma10": compare_ma(latest["ma10"]),
        "close_vs_ma20": compare_ma(latest["ma20"]),

        "source": history["source"],
        "data_type": "歷史每日成交資料",
        "note": ("區間價格報酬率未計入股利再投資"
                 + ("；最近五日成交量混合不同資料源，暫不計算平均成交量"
                    if len(volume_sources) > 1 else ""))
    }