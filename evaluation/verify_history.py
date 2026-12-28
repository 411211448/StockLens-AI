"""Offline regression checks using intentionally synthetic OHLC/volume fixtures.
Read source files from --project; no network, DB, credentials, or Gemini.
"""
import argparse
from datetime import datetime
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock
import pandas as pd

parser = argparse.ArgumentParser()
parser.add_argument("--project", required=True, type=Path)
args = parser.parse_args()
ROOT = args.project.resolve()
SVC = ROOT / "app/services"

# Import only the services under test; stub real network dependencies.
def module(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m

def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SVC / filename)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m

module("app", __path__=[])
module("app.services", __path__=[])
class TestMarketError(Exception): pass
module("app.services.market", MarketDataError=TestMarketError,
       normalize_stock_code=lambda code: code,
       get_stock_quote=lambda code: {"stock_code": code, "stock_name": "測試標的",
                                     "trading_date": "2026-12-24"})
ticker = Mock()
module("yfinance", Ticker=lambda _: ticker)
# Prevent all actual HTTP even if a service accidentally uses the provider.
class OfflineRequestError(OSError): pass
def no_http(*a, **kw): raise AssertionError("Unexpected network call")
module("requests", RequestException=OfflineRequestError, get=no_http)
tw = load("app.services.twse_history", "twse_history.py")
if not hasattr(tw, "HistoryIntegrityError"):
    raise SystemExit("STOP: V6.1 尚未安裝，不執行測試。")
history = load("app.services.history", "history.py")
tech = load("app.services.technical", "technical.py")
decision = load("app.services.decision", "decision.py")

class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 27, 12, tzinfo=tz)
history.datetime = FixedDatetime

# 20 reported closes from the user's diagnostic plus one synthetic earlier
# observation; all OHLC/volume/adjusted/dividend fields in this fixture are
# constructed for regression, not a live market dataset.
DATES = pd.bdate_range("2026-11-26", "2026-12-24", tz="Asia/Taipei")
CLOSES = [92.85, 92.4, 96.9, 97.9, 97.3, 99.2, 96.4, 91.65, 91.3, 90.45,
          91.1, 86.15, 87.05, 85., 86.5, 89.95, 90., 93.15, 90.45, 87.05, 89.25]
DAY = pd.Timestamp("2026-12-21", tz="Asia/Taipei")
END = pd.Timestamp("2026-12-24")
assert len(DATES) == len(CLOSES)
def fixture():
    return pd.DataFrame({"Open": CLOSES, "High": [x+1 for x in CLOSES],
                         "Low": [x-1 for x in CLOSES], "Close": CLOSES,
                         "Volume": [1000] * len(DATES), "Adj Close": CLOSES,
                         "Dividends": [0.] * len(DATES)}, index=DATES)
def sessions(start, end):
    return [x.date() for x in DATES if start <= x.date() <= end]
def official(code, month_key, cache_slot):
    assert code == "0050"
    return tuple((idx.date(), (row.Open, row.High, row.Low, row.Close, 1700))
                 for idx, row in fixture().iterrows()
                 if idx.strftime("%Y%m01") == month_key)

class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.fetch = Mock(side_effect=official)
        tw.fetch_twse_month = self.fetch
        ticker.history.return_value = fixture()

    def check(self, df):
        return tw.supplement_recent_history(df, "0050", END)

    def test_complete_no_extra_network(self):
        df, repaired = self.check(fixture())
        self.assertFalse(repaired)
        self.assertEqual(len(df), 21)
        self.fetch.assert_not_called()

    def test_middle_gap_recovered(self):
        df, fixed = self.check(fixture().drop(DAY))
        self.assertTrue(fixed)
        self.assertEqual(list(df.index), list(DATES))
        self.assertEqual(df.loc[DAY, "Close"], 93.15)
        self.assertEqual(df.loc[DAY, "PriceSource"], "TWSE")
        self.assertTrue(pd.isna(df.loc[DAY, "Adj Close"]))
        self.assertTrue(pd.isna(df.loc[DAY, "Dividends"]))
        self.assertEqual(df.attrs["history_integrity"]["repaired_dates"], ["2026-12-21"])
        self.assertEqual(round(df.Close.tail(5).mean(), 4), 89.98)

    def test_end_gap_recovered(self):
        df, fixed = self.check(fixture().iloc[:-1])
        self.assertTrue(fixed)
        self.assertEqual(df.Close.iloc[-1], 89.25)

    def test_invalid_existing_row_is_repaired(self):
        df = fixture()
        df.loc[DAY, "Close"] = float("nan")
        df, fixed = self.check(df)
        self.assertTrue(fixed)
        self.assertEqual(df.loc[DAY, "Close"], 93.15)

    def test_official_failure_rejected(self):
        self.fetch.side_effect = TimeoutError("test timeout")
        df, fixed = self.check(fixture().drop(DAY))
        self.assertFalse(fixed)
        self.assertIn("2026-12-21", df.attrs["history_integrity"]["unresolved_dates"])
        ticker.history.return_value = fixture().drop(DAY)
        with self.assertRaises(TestMarketError):
            history.get_stock_history("0050", "3mo")

    def test_scale_conflict_rejected(self):
        def conflict(*a):
            rows = dict(official(*a))
            vals = rows.get(DATES[-1].date())
            if vals:
                rows[DATES[-1].date()] = (vals[0], vals[1], vals[2], vals[3]+.5, vals[4])
            return tuple(rows.items())
        self.fetch.side_effect = conflict
        df, fixed = self.check(fixture().drop(DAY))
        self.assertFalse(fixed)
        self.assertIn("2026-12-21", df.attrs["history_integrity"]["unresolved_dates"])

    def test_verified_report_without_row_not_fabricated(self):
        def absent(*a):
            rows = dict(official(*a))
            rows.pop(DAY.date(), None)
            return tuple(rows.items())
        self.fetch.side_effect = absent
        df, fixed = self.check(fixture().drop(DAY))
        self.assertFalse(fixed)
        self.assertNotIn(DAY, df.index)
        self.assertIn("2026-12-21", df.attrs["history_integrity"]["official_no_valid_record_dates"])

    def test_cutoff_absent_from_official_rejected(self):
        def absent(*a):
            rows = dict(official(*a))
            rows.pop(DATES[-1].date(), None)
            return tuple(rows.items())
        self.fetch.side_effect = absent
        df, fixed = self.check(fixture().iloc[:-1])
        self.assertFalse(fixed)
        self.assertIn("2026-12-24", df.attrs["history_integrity"]["unresolved_dates"])

    def test_invalid_existing_absent_from_official_rejected(self):
        def absent(*a):
            rows = dict(official(*a))
            rows.pop(DAY.date(), None)
            return tuple(rows.items())
        self.fetch.side_effect = absent
        data = fixture()
        data.loc[DAY, "Close"] = float("nan")
        df, fixed = self.check(data)
        self.assertFalse(fixed)
        self.assertIn("2026-12-21", df.attrs["history_integrity"]["unresolved_dates"])

    def test_duplicate_date_rejected(self):
        df = fixture()
        with self.assertRaises(tw.HistoryIntegrityError):
            self.check(pd.concat([df, df.iloc[-1:]]))

    def test_history_to_technical(self):
        ticker.history.return_value = fixture().drop(DAY)
        h = history.get_stock_history("0050", "3mo")
        a = tech.get_technical_analysis("0050", "3mo", history=h)
        self.assertEqual(a["trading_days"], 21)
        self.assertEqual(a["ma5"], 89.98)
        self.assertEqual(a["ma10"], 88.455)
        self.assertEqual(a["ma20"], 91.4575)
        self.assertEqual(a["source"], "Yahoo Finance + TWSE")
        self.assertEqual(a["latest_volume_source"], "Yahoo Finance")
        self.assertIsNone(a["average_volume_5d"])
        repaired = [r for r in h["records"] if r["date"] == "2026-12-21"][0]
        self.assertIsNone(repaired["adj_close"])
        self.assertIsNone(repaired["dividend"])
        self.assertEqual(repaired["volume_source"], "TWSE")
        d = decision.verify_investment_condition("0050", "average_volume_5d", "gt", 100, history=h)
        self.assertEqual(d["result"], "unavailable")
        self.assertIsNone(d["passed"])

    def test_single_source_average(self):
        h = history.get_stock_history("0050", "3mo")
        a = tech.get_technical_analysis("0050", "3mo", history=h)
        self.assertEqual(a["average_volume_5d"], 1000)
        self.assertEqual(a["average_volume_5d_source"], "Yahoo Finance")

if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
