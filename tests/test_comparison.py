import pytest

from app.services.comparison import (
    compare_histories,
    get_stock_comparison
)

from app.services.market import MarketDataError


def make_history(code, dates, prices, dividends):

    records = []

    for day, price, dividend in zip(
        dates, prices, dividends
    ):
        records.append({
            "date": day,
            "close": price,
            "adj_close": price,
            "dividend": dividend
        })

    return {
        "stock_code": code,
        "stock_name": code,
        "records": records
    }


def test_comparison_metrics():

    dates = [
        "2025-01-02",
        "2025-01-03",
        "2025-01-06"
    ]

    history_a = make_history(
        "2330",
        dates,
        [100, 120, 90],
        [0, 5, 0]
    )

    history_b = make_history(
        "0050",
        dates,
        [50, 55, 60],
        [0, 0, 0]
    )

    result = compare_histories(
        history_a,
        history_b,
        "1mo"
    )

    first, second = result["stocks"]

    assert result["trading_days"] == 3
    assert first["price_return_pct"] == -10.0
    assert first["max_drawdown_pct"] == -25.0
    assert first["dividend_per_share"] == 5.0
    assert first["period_dividend_yield_pct"] == 5.0

    assert first["annualized_volatility_pct"] == pytest.approx(
        505.12, abs=0.01
    )

    assert second["price_return_pct"] == 20.0
    assert second["max_drawdown_pct"] == 0.0

    assert result["chart"][0]["a"] == 100.0
    assert result["chart"][-1]["a"] == 90.0


def test_insufficient_common_dates():

    history_a = make_history(
        "2330",
        ["2025-01-02"],
        [100],
        [0]
    )

    history_b = make_history(
        "0050",
        ["2025-01-03"],
        [50],
        [0]
    )

    with pytest.raises(MarketDataError):
        compare_histories(
            history_a,
            history_b,
            "1mo"
        )


def test_duplicate_stock():

    with pytest.raises(ValueError):
        get_stock_comparison(
            "0050",
            "0050",
            "1y"
        )