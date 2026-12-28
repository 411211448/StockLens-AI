"""Conservative TWSE repair of recent missing / mixed-source raw trading data.

Uses the same STOCK_DAY endpoint as the existing history service. It does not
invent adjusted closes, dividends, prices, or trading sessions.
"""
from collections import OrderedDict
from datetime import date, timedelta
from threading import Lock
from time import monotonic
from math import isfinite
from statistics import mean

import requests

COLUMNS = ("open", "high", "low", "close")
TWSE_FIELDS = ("開盤價", "最高價", "最低價", "收盤價")
TWSE_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
_MONTH_CACHE = OrderedDict()
_MONTH_LOCK = Lock()


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def valid_raw(row):
    return (
        row is not None
        and all(finite(row.get(k)) and row[k] > 0 for k in COLUMNS)
        and row["low"] <= min(row["open"], row["close"])
        and row["high"] >= max(row["open"], row["close"])
        and finite(row.get("volume")) and row["volume"] >= 0
        and int(row["volume"]) == row["volume"]
    )


def has_adjusted(row):
    a = row.get("adj_close")
    return finite(a) and a > 0


def fetch_twse_month(code, month, cutoff, *, timeout=(3, 10)):
    response = requests.get(
        TWSE_URL,
        params={"date": month.strftime("%Y%m%d"), "stockNo": code, "response": "json"},
        timeout=timeout,
    )
    response.raise_for_status()
    report = response.json()
    if report.get("stat") != "OK":
        return {}
    # Reject an explicitly mislabelled report. TWSE includes a title with code.
    title = report.get("title", "")
    if title and code not in title.split():
        # Some versions format the Chinese title without spaces around the code.
        import re
        if not re.search(r"(?<![0-9A-Z])" + re.escape(code) + r"(?![0-9A-Z])", title):
            return {}
    records = {}
    for raw in report.get("data", []):
        try:
            row = dict(zip(report["fields"], raw))
            y, m, d = map(int, row["日期"].split("/"))
            day = date(y + 1911, m, d)
            if day.year != month.year or day.month != month.month or day > cutoff:
                continue
            values = {k: float(str(row[field]).replace(",", "")) for k, field in zip(COLUMNS, TWSE_FIELDS)}
            values["volume"] = int(str(row["成交股數"]).replace(",", ""))
            if not valid_raw(values):
                continue
            values["date"] = day.isoformat()
            # No adjusted close or dividend data are supplied by this API.
            values["adj_close"] = None
            values["dividend"] = None
            if day in records and records[day] != values:
                return {}
            records[day] = values
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
    return records


def cached_twse_month(code, month, cutoff, *, timeout=(3, 10)):
    key = (code, month, cutoff)
    with _MONTH_LOCK:
        hit = _MONTH_CACHE.get(key)
        if hit and monotonic() - hit[0] < 180:
            _MONTH_CACHE.move_to_end(key)
            return hit[1]
    rows = fetch_twse_month(code, month, cutoff, timeout=timeout)
    if rows:
        with _MONTH_LOCK:
            _MONTH_CACHE[key] = (monotonic(), rows)
            _MONTH_CACHE.move_to_end(key)
            while len(_MONTH_CACHE) > 64:
                _MONTH_CACHE.popitem(last=False)
    return rows


def same_prices(a, b):
    # Only floating point representation / four-decimal rounding tolerance.
    return all(abs(a[k] - b[k]) <= max(0.0002, abs(b[k]) * 0.000001) for k in COLUMNS)


def recalculate_moving_averages(records):
    for i, row in enumerate(records):
        for n in (5, 10, 20):
            if i + 1 >= n:
                values = [r.get("close") for r in records[i-n+1:i+1]]
                row["ma" + str(n)] = round(mean(values), 4) if all(finite(v) and v > 0 for v in values) else None
            elif "ma" + str(n) not in row:
                row["ma" + str(n)] = None


def repair_recent_history(history, today, sessions_fn, fetch_month=cached_twse_month):
    cutoff = today - timedelta(days=1)
    original = {}
    for r in history["records"]:
        day = date.fromisoformat(r["date"])
        # Let the existing validator report conflicting duplicate / future dates.
        if day > cutoff or day in original:
            return history
        original[day] = r
    if not original:
        return history
    # Limit extra traffic to recent missing sessions, not all months for every stock.
    lower = max(min(original), cutoff - timedelta(days=30))
    expected = set(sessions_fn(lower, cutoff))
    missing = {d for d in expected if d not in original or not valid_raw(original[d])}
    mixed = "+" in history.get("source", "")
    unknown = {d for d, r in original.items() if mixed and not has_adjusted(r)}
    needed = missing | {d for d in unknown if d >= lower}
    if not needed:
        return history

    working = {d: dict(r) for d, r in original.items()}
    verified_prices = set()
    verified_volumes = set()
    repaired = set()
    matched = 0
    issues = []
    for month in sorted({d.replace(day=1) for d in needed}):
        try:
            official = fetch_month(history["stock_code"], month, cutoff)
        except (requests.RequestException, TypeError, ValueError, KeyError, OverflowError):
            issues.append(month.isoformat() + " 證交所月報取得失敗")
            continue
        overlap = sorted(d for d in official if d in original
                         and valid_raw(original[d]) and has_adjusted(original[d])
                         and valid_raw(official[d]))
        # Compare independent Yahoo observations with official raw trades.
        # A missing adjusted close is not evidence of an independent observation.
        if len(overlap) < 3:
            issues.append(month.isoformat() + " 有效重疊交易日不足3筆")
            continue
        if not all(same_prices(original[d], official[d]) for d in overlap):
            issues.append(month.isoformat() + " 重疊日期OHLC不一致")
            continue
        volume_ok = all(original[d]["volume"] == official[d]["volume"] for d in overlap)
        if not volume_ok:
            issues.append(month.isoformat() + " 重疊日期成交股數不一致")
        matched += len(overlap)
        for d in sorted(needed & set(official) & expected):
            if not valid_raw(official[d]) or d.replace(day=1) != month:
                continue
            # Source/units are checked via overlaps; use only actual TWSE rows.
            # Keep adjusted/dividend values unknown on official-only rows.
            working[d] = dict(official[d], date=d.isoformat(), adj_close=None, dividend=None)
            verified_prices.add(d)
            if volume_ok:
                verified_volumes.add(d)
            if d in missing:
                repaired.add(d)

    if not verified_prices:
        return dict(history, radar_repair={
            "matched_overlap_days": matched, "added_days": [],
            "remaining_recent_missing": [d.isoformat() for d in sorted(missing)],
            "issues": issues or ["官方月報沒有可驗證的缺漏資料"]
        })
    # All official-only records in the returned history must be checked before
    # allowing mixed-scale price features. Earlier unverified rows remain a blocker.
    required = unknown | repaired
    raw_verified = required <= verified_prices
    volume_verified = required <= verified_volumes
    result = dict(history)
    records = [working[d] for d in sorted(working)]
    recalculate_moving_averages(records)
    result.update(records=records,
                  source=("Yahoo Finance + TWSE（重疊日行情已核對）" if raw_verified and volume_verified
                          else "Yahoo Finance + TWSE（重疊日價格已核對）" if raw_verified
                          else "Yahoo Finance + TWSE（重疊日價格待完整核對）"),
                  radar_raw_price_verified=raw_verified,
                  radar_raw_volume_verified=volume_verified,
                  radar_repair={"matched_overlap_days": matched,
                                "added_days": [d.isoformat() for d in sorted(repaired)],
                                "verified_price_days": [d.isoformat() for d in sorted(verified_prices)],
                                "volume_verified": volume_verified,
                                "remaining_recent_missing": [d.isoformat() for d in sorted(missing - repaired)],
                                "issues": issues})
    return result
