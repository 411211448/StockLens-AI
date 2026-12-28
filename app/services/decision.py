import math
import operator

from app.services.technical import get_technical_analysis
from app.services.market import normalize_stock_code


METRICS = {
    "close_price": ("收盤價", "元", "latest_close"),
    "ma20_gap_pct": ("收盤價與MA20差距", "%", None),
    "period_return_pct": ("期間價格報酬率", "%", "price_return_pct"),
    "volume": ("成交股數", "股", "latest_volume"),
    "average_volume_5d": ("五日平均成交股數", "股", "average_volume_5d")
}


OPERATORS = {
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le
}


def valid_number(value):

    return (
        type(value) in (int, float)
        and math.isfinite(value)
    )


def verify_investment_condition(
    stock_code,
    metric,
    operator_name,
    threshold,
    period="3mo",
    *,
    history=None
):

    stock_code = normalize_stock_code(stock_code)

    if not isinstance(metric, str) or metric not in METRICS:
        raise ValueError("不支援的分析指標")

    if not isinstance(operator_name, str) or operator_name not in OPERATORS:
        raise ValueError("不支援的比較條件")

    if type(threshold) is bool:
        raise ValueError("條件數值格式錯誤")

    try:
        threshold = float(threshold)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("條件數值格式錯誤")

    if not math.isfinite(threshold):
        raise ValueError("條件數值必須為有限數字")

    if not isinstance(period, str) or period not in (
        "1mo", "3mo", "6mo", "1y"
    ):
        raise ValueError("不支援的分析期間")
    
    if history is not None and history.get("stock_code") != stock_code:
        raise ValueError("歷史資料標的與條件不一致")

    technical = get_technical_analysis(
        stock_code, period, history=history
    )

    label, unit, field = METRICS[metric]

    actual = None

    if metric == "ma20_gap_pct":

        close = technical.get("latest_close")
        ma20 = technical.get("ma20")

        if valid_number(close) and valid_number(ma20) and ma20 > 0:
            actual = round(
                (close / ma20 - 1) * 100,
                4
            )

    else:
        value = technical.get(field)

        if valid_number(value):
            actual = value

    if actual is None:
        result = "unavailable"
        passed = None

    else:
        passed = OPERATORS[operator_name](
            actual, threshold
        )

        result = "met" if passed else "not_met"

    return {
        "stock_code": technical["stock_code"],
        "stock_name": technical["stock_name"],
        "metric": metric,
        "metric_label": label,
        "operator": operator_name,
        "threshold": threshold,
        "actual_value": actual,
        "unit": unit,
        "period": period,
        "result": result,
        "passed": passed,
        "data_date": technical["end_date"],
        "source": technical["source"],
        "note": "僅驗證指定條件，非投資買賣建議。"
    }