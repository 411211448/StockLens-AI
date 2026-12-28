from datetime import date

import pandas as pd

import app.services.twse_history as service


def make_history():
    return pd.DataFrame(
        [
            [100, 101, 99, 100, 1000, 100, 0],
            [102, 103, 101, 102, 1200, 102, 0]
        ],
        columns=[
            "Open", "High", "Low", "Close",
            "Volume", "Adj Close", "Dividends"
        ],
        index=pd.to_datetime([
            "2026-01-05",
            "2026-01-07"
        ]).tz_localize("Asia/Taipei")
    )


def test_repair_missing_trading_day(monkeypatch):

    rows = (
        (date(2026, 1, 5), (100, 101, 99, 100, 1000)),
        (date(2026, 1, 6), (101, 102, 100, 101, 1100)),
        (date(2026, 1, 7), (102, 103, 101, 102, 1200))
    )

    monkeypatch.setattr(
        service,
        "fetch_twse_month",
        lambda *args: rows
    )

    result, supplemented = service.supplement_recent_history(
        make_history(),
        "0050",
        pd.Timestamp("2026-01-07")
    )

    day = pd.Timestamp(
        "2026-01-06",
        tz="Asia/Taipei"
    )

    assert supplemented is True
    assert len(result) == 3
    assert result.loc[day, "Close"] == 101
    assert pd.isna(result.loc[day, "Adj Close"])
    assert pd.isna(result.loc[day, "Dividends"])


def test_non_trading_day_not_filled(monkeypatch):

    rows = (
        (date(2026, 1, 5), (100, 101, 99, 100, 1000)),
        (date(2026, 1, 7), (102, 103, 101, 102, 1200))
    )

    monkeypatch.setattr(
        service,
        "fetch_twse_month",
        lambda *args: rows
    )

    result, supplemented = service.supplement_recent_history(
        make_history(),
        "0050",
        pd.Timestamp("2026-01-07")
    )

    assert supplemented is False
    assert len(result) == 2


def test_inconsistent_price_not_merged(monkeypatch):

    rows = (
        (date(2026, 1, 5), (200, 201, 199, 200, 1000)),
        (date(2026, 1, 6), (201, 202, 200, 201, 1100)),
        (date(2026, 1, 7), (202, 203, 201, 202, 1200))
    )

    monkeypatch.setattr(
        service,
        "fetch_twse_month",
        lambda *args: rows
    )

    result, supplemented = service.supplement_recent_history(
        make_history(),
        "0050",
        pd.Timestamp("2026-01-07")
    )

    assert supplemented is False
    assert len(result) == 2
    assert result.attrs["history_warnings"]