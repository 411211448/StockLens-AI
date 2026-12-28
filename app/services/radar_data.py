"""Radar-specific historical analysis; no fabricated quotes or investment scores."""
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from statistics import mean, stdev
from threading import Lock
from time import monotonic

import exchange_calendars as xc
import pandas as pd

from app.services.history import get_stock_history
from app.services.market import normalize_stock_code
from app.services.decision import verify_investment_condition
from app.services.radar_history_repair import repair_recent_history, cached_twse_month, valid_raw

import requests

TAIPEI = timezone(timedelta(hours=8))
CACHE_TTL = 120
_cache = OrderedDict()
_guard = Lock()
_inflight = {}
AXES = (
    ("股價位置", "元", "目前收盤價與自身歷史收盤價相比"),
    ("近期漲跌", "%", "近20個交易間隔的價格漲跌幅，不含息"),
    ("交易活躍度", "股", "最近5個完整交易日平均成交股數"),
    ("價格波動程度", "%", "最近20個交易間隔，每日價格漲跌幅的樣本標準差"),
    ("近期均價差距", "%", "目前收盤價比近20個交易日平均收盤價高或低多少"),
)


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def price(value):
    return finite(value) and value > 0


def today_tw():
    return datetime.now(TAIPEI).date()


def trading_sessions(start, end):
    # XTAI is a trading calendar reference; official holiday changes may lag.
    calendar = xc.get_calendar("XTAI")
    return [d.date() for d in calendar.sessions_in_range(
        pd.Timestamp(start), pd.Timestamp(end)
    )]


def get_cached_history(code, period):
    code = normalize_stock_code(code)
    key = (code, period, today_tw())
    with _guard:
        hit = _cache.get(key)
        if hit and monotonic() - hit[0] < CACHE_TTL:
            _cache.move_to_end(key)
            return hit[1]
        entry = _inflight.get(key)
        if entry is None:
            entry = [Lock(), 0]
            _inflight[key] = entry
        entry[1] += 1
    try:
        with entry[0]:
            with _guard:
                hit = _cache.get(key)
                if hit and monotonic() - hit[0] < CACHE_TTL:
                    return hit[1]
            data = get_stock_history(code, period)
            data = repair_recent_history(data, today_tw(), trading_sessions)
            with _guard:
                _cache[key] = (monotonic(), data)
                _cache.move_to_end(key)
                while len(_cache) > 32:
                    _cache.popitem(last=False)
            return data
    finally:
        with _guard:
            entry[1] -= 1
            if entry[1] == 0:
                _inflight.pop(key, None)


def clean_history(history, today, sessions_fn=trading_sessions):
    """Reindex by expected exchange sessions; never replace missing rows with zero."""
    cutoff = today - timedelta(days=1)
    by_date = {}
    for row in history["records"]:
        d = date.fromisoformat(row["date"])
        if d > cutoff:
            raise ValueError("行情資料日超出收盤截止日")
        if d in by_date and by_date[d] != row:
            raise ValueError("行情日期重複且數值衝突")
        by_date[d] = row
    if not by_date:
        raise ValueError("查無歷史資料")
    sessions = sessions_fn(min(by_date), cutoff)
    if not sessions:
        raise ValueError("交易日曆無有效日期")
    if any(d not in sessions for d in by_date):
        raise ValueError("行情與交易日曆不一致，請查核實際休市資訊")
    rows = [(d, by_date.get(d)) for d in sessions]
    valid = [i for i, (_, r) in enumerate(rows) if r and price(r.get("close"))]
    if not valid:
        raise ValueError("沒有有效收盤價")
    latest = valid[-1]
    return rows, latest, sessions[-1]


def questionable_scale(old, new):
    if not old or not new or not price(old.get("close")) or not price(new.get("close")):
        return True
    change = new["close"] / old["close"] - 1
    if abs(change) > 0.20:
        return True  # conservative detection, not proof of a split
    a, b = old.get("adj_close"), new.get("adj_close")
    if price(a) and price(b):
        if abs((new["close"] / old["close"]) / (b / a) - 1) > 0.15:
            return True
    return False


def suffix_start(rows, latest):
    start = latest
    while start > 0:
        prev, current = rows[start-1][1], rows[start][1]
        if questionable_scale(prev, current):
            break
        start -= 1
    return start


def features(rows, i):
    close = rows[i]["close"]
    tail = rows[max(0,i-20):i+1]
    vols = [r.get("volume") for r in rows[max(0,i-4):i+1]]
    valid_vol = len(vols) == 5 and all(finite(v) and v >= 0 for v in vols)
    active = mean(vols) if valid_vol else None
    gap = (close / mean(r["close"] for r in tail[-20:]) - 1)*100 if len(tail) >= 20 else None
    change = (close / tail[0]["close"] - 1)*100 if len(tail) == 21 else None
    vol = stdev((b["close"]/a["close"]-1)*100 for a,b in zip(tail,tail[1:])) if len(tail)==21 else None
    return [close, change, active, vol, gap]


def percentile(value, refs):
    if not finite(value) or len(refs) < 60 or any(not finite(v) for v in refs):
        return None
    return round(100*(sum(v<value for v in refs)+0.5*sum(v==value for v in refs))/len(refs),1)


def market_state_from_history(history, today=None, sessions_fn=trading_sessions):
    today = today or today_tw()
    rows, i, expected = clean_history(history, today, sessions_fn)
    start = suffix_start(rows, i)
    continuous = [r for _,r in rows[start:i+1]]
    features_by_date = [features(continuous,j) for j in range(len(continuous))]
    stale = rows[i][0] != expected
    # A supplemented raw row lacks adjusted-close information; allow RAW
    # features only after independent same-date raw price/volume checks.
    mixed = "+" in history["source"] and any(
        not price(r.get("adj_close")) for r in continuous
    )
    price_unverified = mixed and not history.get("radar_raw_price_verified", False)
    volume_unverified = mixed and not history.get("radar_raw_volume_verified", False)
    axes = []
    for k, (label, unit, desc) in enumerate(AXES):
        current = features_by_date[-1][k]
        refs = []
        for j in range(len(features_by_date)-2,-1,-1):
            v = features_by_date[j][k]
            if not finite(v):
                break
            refs.append((rows[start+j][0],v))
            if len(refs)==252:
                break
        refs.reverse()
        unverified = volume_unverified if k == 2 else price_unverified
        p = None if unverified or stale else percentile(current,[v for _,v in refs])
        reason = (
            "資料日期可能延遲，未繪製最新百分位" if stale else
            "跨來源成交股數口徑待核對" if k == 2 and unverified else
            "跨來源的價格尺度待核對" if unverified else
            "當期指標資料不足" if current is None else
            "有效參考樣本不足60筆" if p is None else None
        )
        # Avoid presenting a potentially mixed-scale computed return as fact.
        if unverified and k != 0:
            current = None
        axes.append({
            "label":label,"unit":unit,"definition":desc,
            "actual":round(current,4) if finite(current) else None,
            "percentile":p,"samples":len(refs),
            "reference_start":refs[0][0].isoformat() if refs else None,
            "reference_end":refs[-1][0].isoformat() if refs else None,
            "reason":reason,
        })
    return {
        "stock_code":history["stock_code"],"stock_name":history["stock_name"],
        "source":history["source"], "data_date":rows[i][0].isoformat(),
        "expected_date":expected.isoformat(),"stale":stale,
        "latest_close":rows[i][1]["close"],"axes":axes,
        "repair":history.get("radar_repair"),
        "note":"同一標的自身歷史百分位，非股票優劣分數；交易日曆依 XTAI 參考，異常日期須核查。"
    }


def official_feature_rows(official, dates, history):
    """Compute independent, consecutive windows; never bridge missing sessions.

    Earlier valid reference windows may still be used after a missing day.
    Do not compare across a suspected price-scale discontinuity. Yahoo's adjusted
    close can only add a conservative boundary if its raw close matches TWSE.
    """
    observed = [(d, official[d]) for d in dates if d in official and valid_raw(official[d])]
    if not observed:
        return [], []
    yahoo = {date.fromisoformat(r["date"]):r for r in history["records"]}
    boundary = observed[0][0]
    for (d0,r0),(d1,r1) in reversed(list(zip(observed,observed[1:]))):
        if questionable_scale(r0,r1):
            boundary=d1
            break
        a,b = yahoo.get(d0),yahoo.get(d1)
        if (a and b and price(a.get("close")) and price(b.get("close"))
                and abs(a["close"]-r0["close"]) <= max(.0002,r0["close"]*.000001)
                and abs(b["close"]-r1["close"]) <= max(.0002,r1["close"]*.000001)
                and price(a.get("adj_close")) and price(b.get("adj_close"))
                and questionable_scale(a,b)):
            boundary=d1
            break
    calculated=[]
    missing=[]
    block=[]
    for d in dates:
        if d<boundary:
            continue
        row=official.get(d)
        if not valid_raw(row):
            missing.append(d.isoformat())
            block=[]
            continue
        block.append(row)
        calculated.append((d,features(block,len(block)-1)))
    return calculated,missing


def official_axes(history, state, needed, today=None, sessions_fn=trading_sessions, fetch_month=None):
    """Bounded official single-source fallback for any missing radar indicator."""
    today=today or today_tw()
    if state["stale"]:
        return None
    end=date.fromisoformat(state["data_date"])
    if end.isoformat()!=state["expected_date"] or end>=today:
        return None
    if fetch_month is None:
        def fetch_month(code,month,cutoff):
            return cached_twse_month(code,month,cutoff,timeout=(2,5))
    official={}
    month=end.replace(day=1)
    deadline=monotonic()+18
    issues=[]
    fetched=0
    empty=0
    results=None
    # At most six months, entirely one source. Each feature window may have its
    # own reference dates; no missing row is filled, averaged over, or fabricated.
    for _ in range(6):
        if monotonic()>=deadline:
            issues.append("達到證交所補查時間上限")
            break
        try:
            report=fetch_month(history["stock_code"],month,end)
        except (requests.RequestException,TypeError,ValueError,KeyError,OverflowError):
            report={}
            issues.append(month.isoformat()+" 月報暫時無法取得")
        if not report:
            empty+=1
            issues.append(month.isoformat()+" 月報無可用資料")
            if fetched==0 or empty>=2:
                break
        else:
            empty=0
            fetched+=1
            for d,r in report.items():
                if (isinstance(d,date) and month<=d<=end and d.replace(day=1)==month
                        and valid_raw(r) and r.get("date")==d.isoformat()):
                    official[d]=r
        if end not in official:
            break  # Cannot label an earlier observation as latest.
        dates=sessions_fn(month,end)
        calc,missing=official_feature_rows(official,dates,history)
        if not calc or calc[-1][0]!=end:
            break
        axes=[]
        for k,(label,unit,desc) in enumerate(AXES):
            current=calc[-1][1][k]
            refs=[(d,v[k]) for d,v in calc[:-1] if finite(v[k])][-252:]
            p=percentile(current,[v for _,v in refs])
            # A raw value is useful even when there are fewer than 60 references;
            # no percentile is manufactured for a short listing or missing data.
            axes.append({
                "label":label,"unit":unit,
                "definition":desc+"；本軸僅使用證交所 TWSE 實際日成交資料，各參考窗口均為連續交易日，缺漏窗口不計",
                "actual":round(current,4) if finite(current) else None,
                "percentile":p,"samples":len(refs),
                "reference_start":refs[0][0].isoformat() if refs else None,
                "reference_end":refs[-1][0].isoformat() if refs else None,
                "reason":None if p is not None else ("證交所當期連續交易日不足" if current is None else "證交所有效歷史參考樣本不足60筆"),
                "source":"TWSE","data_date":end.isoformat()
            })
        results={"axes":axes,"latest_close":official[end]["close"],
                 "official_months":fetched,"missing_sessions":missing,
                 "issues":list(issues)}
        if all(finite(axes[k]["percentile"]) for k in needed):
            break
        month=(month-timedelta(days=1)).replace(day=1)
    if results:
        results["issues"]=list(issues)
        for a in results["axes"]:
            a["official_months"]=results["official_months"]
            a["issues"]=results["issues"]
            a["missing_sessions"]=results["missing_sessions"]
    return results


def official_volume_axis(history,state,today=None,sessions_fn=trading_sessions,fetch_month=None):
    """Compatibility wrapper: the current and prior volume are all TWSE."""
    result=official_axes(history,state,[2],today,sessions_fn,fetch_month)
    if result is None or result["axes"][2]["actual"] is None:
        return None
    return result["axes"][2]


def merge_official_axes(state, fallback):
    if not fallback:
        return state
    # Preserve already valid axes when the current raw closes agree. When quote
    # differs, do not combine contradictory prices; use a coherent TWSE snapshot
    # only if the original has no valid ranks or the fallback has more.
    same_close=(price(state.get("latest_close")) and price(fallback.get("latest_close"))
                and abs(state["latest_close"]-fallback["latest_close"])<=max(.0002,fallback["latest_close"]*.000001))
    base_count=sum(finite(a["percentile"]) for a in state["axes"])
    official_count=sum(finite(a["percentile"]) for a in fallback["axes"])
    if not same_close:
        if base_count==0 or official_count>base_count:
            state["axes"]=fallback["axes"]
            state["latest_close"]=fallback["latest_close"]
            state["source"]="TWSE（完整同來源備援）"
        else:
            return state
    else:
        replaced=0
        for i,a in enumerate(state["axes"]):
            candidate=fallback["axes"][i]
            if not finite(a["percentile"]) and (finite(candidate["percentile"])
                    or finite(candidate["actual"]) or not finite(a["actual"])):
                state["axes"][i]=candidate
                replaced+=1
        if replaced==5:
            state["source"]="TWSE（同來源五軸分析）"
        elif replaced:
            state["source"]+="；部分指標僅TWSE"
    state["official_fallback"]={k:fallback[k] for k in ("official_months","missing_sessions","issues")}
    return state


def get_radar_market_state(stock_code):
    history=get_cached_history(stock_code,"1y")
    state=market_state_from_history(history)
    needed=[i for i,a in enumerate(state["axes"]) if not finite(a["percentile"])]
    if needed and not state["stale"]:
        candidate=official_axes(history,state,needed)
        state=merge_official_axes(state,candidate)
    return state


def get_radar_condition(stock_code, metric, operator_name, threshold, period):
    history = get_cached_history(stock_code, period)
    result = verify_investment_condition(
        stock_code, metric, operator_name, threshold, period, history=history
    )
    # Keep evidence of the last observed value if its date is old, but never
    # claim the requested latest condition is verified.
    reason = None
    rows, latest, expected = clean_history(history, today_tw())
    observed_date = rows[latest][0].isoformat()
    if result.get("data_date") != observed_date:
        raise ValueError("技術分析資料日與收盤資料不一致")
    if rows[latest][0] != expected:
        reason = "最近收盤資料可能延遲，請稍後重試"
    elif metric in ("ma20_gap_pct", "period_return_pct"):
        start = suffix_start(rows, latest)
        needed = 20 if metric=="ma20_gap_pct" else len(rows)
        if latest-start+1 < needed:
            reason = "期間內有交易日缺漏或價格尺度異常，無法確認條件"
        elif "+" in history["source"] and not history.get("radar_raw_price_verified", False) and any(
            not price(r.get("adj_close")) for _,r in rows[start:latest+1]
        ):
            reason = "跨來源價格尺度尚待核對，無法確認條件"
        elif metric=="period_return_pct":
            months = {"1mo":1,"3mo":3,"6mo":6,"1y":12}[period]
            boundary = (pd.Timestamp(expected)-pd.DateOffset(months=months)).date()
            target_sessions = trading_sessions(boundary, expected)
            if not target_sessions or rows[0][0] != target_sessions[0]:
                reason = "期間起始交易日資料不足，無法確認完整區間"
    if reason:
        result = dict(result, result="unavailable", passed=None, note=reason)
        if metric!="close_price" and rows[latest][0]==expected:
            result["actual_value"] = None
    elif result["result"] == "unavailable":
        result["note"] = "有效資料不足，無法確認條件"
    return result
