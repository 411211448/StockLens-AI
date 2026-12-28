import math
import re
import time
import pandas as pd
import requests

from functools import lru_cache

COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
OPTIONAL_COLUMNS = ["Adj Close", "Dividends"]


class HistoryIntegrityError(ValueError):
    """Historical data structure could not be validated."""


def valid_values(values):
    try:
        o, h, l, c, v = map(float, values)
    except (ValueError, TypeError, OverflowError):
        return False
    return (all(math.isfinite(x) and x > 0 for x in (o, h, l, c))
            and l <= min(o, c) <= max(o, c) <= h
            and math.isfinite(v) and v >= 0 and v.is_integer())


@lru_cache(maxsize=256)
def fetch_twse_month(stock_code, month_key, cache_slot):
    """Existing five-minute cache; validate the response's stock/month."""
    response = requests.get(
        "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY",
        params={"date": month_key, "stockNo": stock_code, "response": "json"},
        timeout=(3, 8),
    )
    response.raise_for_status()
    report = response.json()
    if not isinstance(report, dict) or report.get("stat") != "OK":
        raise ValueError("證交所未回傳有效資料")
    title = report.get("title", "")
    if title and not re.search(r"(?<![0-9A-Z])" + re.escape(stock_code)
                               + r"(?![0-9A-Z])", title):
        raise ValueError("證交所回傳標的與請求不一致")

    rows = {}
    for raw in report["data"]:
        row = dict(zip(report["fields"], raw))
        try:
            year, m, d = map(int, row["日期"].split("/"))
            day = pd.Timestamp(year=year + 1911, month=m, day=d).date()
            if day.strftime("%Y%m") != month_key[:6]:
                raise HistoryIntegrityError("證交所月報日期異常")
            values = tuple(float(str(row[k]).replace(",", "").strip())
                           for k in ("開盤價", "最高價", "最低價", "收盤價", "成交股數"))
        except HistoryIntegrityError:
            raise
        except (ValueError, KeyError, TypeError, OverflowError):
            continue
        if not valid_values(values):
            continue
        if day in rows and rows[day] != values:
            raise HistoryIntegrityError("證交所同日行情數值衝突")
        rows[day] = values
    if not rows:
        raise ValueError("查無有效成交紀錄")
    return tuple(sorted(rows.items()))


def supplement_recent_history(df, stock_code, cutoff, fetch_start=None,
                              *, fetch_month=None):
    """Check gaps inside actual observed history using official monthly data.

    A weekday is a candidate, not necessarily a trading day. A verified
    official report without a valid daily quote is recorded but never filled
    with synthetic prices. Unverified gaps remain explicitly unresolved.
    """
    if df.empty:
        return df, False
    fetch_month = fetch_month or fetch_twse_month
    target_date = pd.Timestamp(cutoff).date()
    result = df.loc[df.index.date <= target_date].copy().sort_index()
    if result.empty or not all(c in result.columns for c in COLUMNS):
        raise HistoryIntegrityError("歷史行情缺少有效日期或欄位")
    if len(set(result.index.date)) != len(result):
        raise HistoryIntegrityError("歷史行情日期重複，請重新查詢")
    for column in OPTIONAL_COLUMNS:
        if column not in result.columns:
            result[column] = float("nan")
    numeric = result[COLUMNS].apply(pd.to_numeric, errors="coerce")
    valid = {idx.date(): tuple(float(x) for x in row)
             for idx, row in numeric.iterrows() if valid_values(row)}
    if not valid:
        raise HistoryIntegrityError("查無有效歷史成交資料")

    # Also allow earlier published observations in the first observed month,
    # where same-month overlap can actually verify their price scale. Do
    # not assume trading before that month or query pre-listing months.
    requested_start = (pd.Timestamp(fetch_start).date()
                       if fetch_start is not None else result.index.min().date())
    start_date = max(requested_start, min(valid).replace(day=1))
    result = result.loc[result.index.date >= start_date].copy()
    valid = {d: v for d, v in valid.items() if start_date <= d <= target_date}
    if not valid:
        raise HistoryIntegrityError("查詢期間內無有效行情")

    missing = {d.date() for d in pd.bdate_range(start_date, target_date)
               if d.date() not in valid}
    invalid = {idx.date() for idx in result.index if idx.date() not in valid}
    missing |= invalid
    if target_date not in valid:
        # The service's cutoff is the latest official quote date.
        missing.add(target_date)

    result["PriceSource"] = "Yahoo Finance"
    result["VolumeSource"] = "Yahoo Finance"
    warnings = []
    unresolved = set()
    repaired = []
    no_published = []
    checked = []
    matched = 0
    cache_slot = int(time.monotonic() // 300)

    for month_key in sorted({d.strftime("%Y%m01") for d in missing}):
        needs = {d for d in missing if d.strftime("%Y%m01") == month_key}
        try:
            official = {}
            for day, values in fetch_month(stock_code, month_key, cache_slot):
                if day.strftime("%Y%m01") != month_key or not valid_values(values):
                    raise ValueError("證交所月報日期或數值異常")
                if day in official and official[day] != tuple(values):
                    raise ValueError("證交所同日行情數值衝突")
                official[day] = tuple(values)
            if not official:
                raise ValueError("證交所未提供可核對的交易紀錄")
        except (requests.RequestException, ValueError, KeyError, TypeError, OSError):
            warnings.append(f"{month_key[:6]} 交易日無法完整核對")
            unresolved.update(needs)
            continue

        # Always confirm overlapping raw OHLC before trusting this report.
        # One is the existing minimum; all available overlaps must agree.
        overlaps = sorted(set(valid) & set(official))
        if not overlaps or any(
            not math.isclose(a, b, rel_tol=1e-6, abs_tol=0.01)
            for d in overlaps for a, b in zip(valid[d][:4], official[d][:4])
        ):
            warnings.append(f"{month_key[:6]} 兩資料來源價格口徑無法確認")
            unresolved.update(needs)
            continue
        checked.append(month_key[:6])
        matched += len(overlaps)

        # Official report dates, not guessed weekdays, decide actual fills.
        for day in sorted(set(official) - set(valid)):
            if not start_date <= day <= target_date:
                continue
            label = pd.Timestamp(day)
            if result.index.tz is not None:
                label = label.tz_localize(result.index.tz)
            existing = result.index[result.index.date == day]
            if len(existing):
                label = existing[0]
            result.loc[label, COLUMNS] = official[day]
            result.loc[label, OPTIONAL_COLUMNS] = float("nan")
            result.loc[label, ["PriceSource", "VolumeSource"]] = "TWSE"
            valid[day] = official[day]
            repaired.append(day.isoformat())

        for day in sorted(needs - set(official)):
            # A report without a valid daily row may reflect a holiday or
            # no valid individual-security trade. Never synthesize a close.
            if day in invalid or day == target_date:
                unresolved.add(day)
                warnings.append(f"{day.isoformat()} 缺漏無有效官方行情")
            else:
                no_published.append(day.isoformat())

    result = result.sort_index()
    result.attrs["history_warnings"] = warnings
    result.attrs["history_integrity"] = {
        "checked": not unresolved,
        "scope": "首筆有效行情所在月份（不早於請求起日）至最後公布收盤日；平日候選由證交所月報核對",
        "checked_months": checked,
        "repaired_dates": sorted(repaired),
        "matched_overlap_days": matched,
        "official_no_valid_record_dates": sorted(no_published),
        "unresolved_dates": [d.isoformat() for d in sorted(unresolved)],
        "volume_note": ("補入日與原資料的成交量口徑可能不同。" if repaired else None),
    }
    return result, bool(repaired)
