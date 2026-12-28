"""Read-only, account-scoped learning analytics using the existing journal and cost method."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, DecimalException, localcontext

from app.journal_db import get_db
from app.services.portfolio import calculate_holdings, format_money, PRICE_SCALE

TAIPEI = timezone(timedelta(hours=8))
PERIOD_LABELS = {
    "month": "本月", "previous": "上個月", "quarter": "近三個月", "custom": "自訂期間"
}
MAX_DAYS = 366


def taipei_today():
    return datetime.now(TAIPEI).date()


def shift_month(day, delta):
    n = day.year * 12 + day.month - 1 + delta
    y, m = divmod(n, 12)
    return date(y, m + 1, 1)


def parse_date(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("請輸入完整的起訖日期")
    try:
        d = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("日期格式不正確") from exc
    if d.isoformat() != value:
        raise ValueError("日期格式不正確")
    return d


def resolve_period(period="month", start=None, end=None, today=None):
    today = today or taipei_today()
    if period not in PERIOD_LABELS:
        raise ValueError("不支援的報告期間")
    if period == "month":
        start, end = today.replace(day=1), today
    elif period == "previous":
        start, end = shift_month(today,-1), today.replace(day=1)-timedelta(days=1)
    elif period == "quarter":
        start, end = shift_month(today,-2), today
    else:
        start, end = parse_date(start), parse_date(end)
    if start > end:
        raise ValueError("開始日期不能晚於結束日期")
    if end > today:
        raise ValueError("報告結束日期不能晚於今天")
    if (end-start).days + 1 > MAX_DAYS:
        raise ValueError("自訂期間最多366天")
    return {"key":period,"label":PERIOD_LABELS[period],"start":start.isoformat(),
            "end":end.isoformat(),"today":today.isoformat()}


def amount(row):
    return Decimal(row["unit_price_micros"]) * Decimal(row["quantity"]) / PRICE_SCALE


def clean_text(value):
    return value.strip() if isinstance(value,str) else ""


def percentage(count,total):
    return round(100 * count / total, 1) if total else None


def activity_buckets(rows,start,end):
    """Use calendar months for long ranges, seven-day buckets for shorter ones."""
    monthly = (end-start).days >= 42
    width = 1 if (end-start).days < 7 else 7
    bins=[]
    d=start
    while d<=end:
        stop = min(end,shift_month(d,1)-timedelta(days=1)) if monthly else min(end,d+timedelta(days=width-1))
        label=d.strftime("%Y/%m") if monthly else (d.strftime("%m/%d") if d==stop else d.strftime("%m/%d")+"–"+stop.strftime("%m/%d"))
        bins.append({"start":d.isoformat(),"end":stop.isoformat(),"label":label,
                     "buy":0,"sell":0})
        d=stop+timedelta(days=1)
    for row in rows:
        for b in bins:
            if b["start"]<=row["trade_date"]<=b["end"]:
                b["buy" if row["side"]=="BUY" else "sell"]+=1
                break
    peak=max((b["buy"]+b["sell"] for b in bins),default=0)
    for b in bins:
        b["total"]=b["buy"]+b["sell"]
        b["buy_width"]=round(100*b["buy"]/peak,3) if peak else 0
        b["sell_width"]=round(100*b["sell"]/peak,3) if peak else 0
    return bins


def strategy_summary(rows):
    counts=Counter(clean_text(row["strategy"]) or None for row in rows)
    named=sorted(((k,v) for k,v in counts.items() if k is not None),key=lambda v:(-v[1],v[0]))
    display=[{"label":k,"count":v} for k,v in named[:6]]
    if len(named)>6:
        display.append({"label":"其他已填策略","count":sum(v for _,v in named[6:])})
    if counts.get(None):
        display.append({"label":"未填策略","count":counts[None]})
    for entry in display:
        entry["percent"]=percentage(entry["count"],len(rows))
    return display


def get_learning_report(account_id, period="month", start=None, end=None, *, today=None):
    """Never take an account ID from client input; route passes session identity."""
    if not isinstance(account_id,str) or not account_id.strip():
        raise ValueError("請先登入帳號")
    date_range=resolve_period(period,start,end,today)
    lo,hi=date_range["start"],date_range["end"]
    # A sale during the period may have acquired its cost basis before the period.
    # Use a single consistent snapshot of that member's earlier trade history.
    history=get_db().execute("""
        SELECT id, stock_code, stock_name, trade_date, side,
               unit_price_micros, quantity, strategy, reason, note
        FROM journal_trades
        WHERE account_id = ? AND trade_date <= ?
        ORDER BY trade_date, id
    """,(account_id,hi)).fetchall()
    rows=[r for r in history if lo<=r["trade_date"]<=hi]
    previous=[r for r in history if r["trade_date"]<lo]
    count=len(rows)
    buys=[r for r in rows if r["side"]=="BUY"]
    sells=[r for r in rows if r["side"]=="SELL"]
    reason_count=sum(bool(clean_text(r["reason"])) for r in rows)
    strategy_count=sum(bool(clean_text(r["strategy"])) for r in rows)
    note_count=sum(bool(clean_text(r["note"])) for r in rows)
    cost_warning=None
    period_profit=None
    opening_cost=None
    ending_cost=None
    positions_at_end=None
    position_count=None
    profit_state="unavailable"
    with localcontext() as context:
        context.prec=50
        buy_amount=sum((amount(r) for r in buys),Decimal("0"))
        sell_amount=sum((amount(r) for r in sells),Decimal("0"))
        try:
            opening_holdings,before_profit=calculate_holdings(previous)
            ending_holdings,through_profit=calculate_holdings(history)
            period_profit=through_profit-before_profit
            opening_cost=sum((v["holding_cost"] for v in opening_holdings),Decimal("0"))
            ending_cost=sum((v["holding_cost"] for v in ending_holdings),Decimal("0"))
            position_count=len(ending_holdings)
            profit_state=("positive" if period_profit>0 else "negative" if period_profit<0 else "zero")
            positions_at_end=[{"code":v["stock_code"],"name":v["stock_name"],
                "quantity":v["quantity"],"cost":format_money(v["holding_cost"]),
                "average_cost":format_money(v["average_cost"],"0.000001")}
                for v in sorted(ending_holdings,key=lambda v:(-v["holding_cost"],v["stock_code"]))]
        except (ValueError,DecimalException,TypeError):
            period_profit=opening_cost=ending_cost=positions_at_end=position_count=None
            profit_state="unavailable"
            cost_warning="歷史交易有資料異常或超額賣出，暫無法確認已實現損益與期末持有成本，請先核對交易日誌。"
        recent=[{"date":r["trade_date"],"code":r["stock_code"],"name":r["stock_name"],
                 "side":r["side"],"quantity":r["quantity"],"amount":format_money(amount(r)),
                 "strategy":clean_text(r["strategy"]),"reason":clean_text(r["reason"]),
                 "note":clean_text(r["note"])}
                for r in reversed(rows[-8:])]
        summary={"total":count,"buy_count":len(buys),"sell_count":len(sells),
                 "unique_stocks":len({r["stock_code"] for r in rows}),
                 "buy_amount":format_money(buy_amount),"sell_amount":format_money(sell_amount),
                 "realized_profit":format_money(period_profit),"profit_state":profit_state,
                 "opening_cost":format_money(opening_cost),"ending_cost":format_money(ending_cost),
                 "position_count":position_count,"cost_warning":cost_warning}
    completeness=[
        {"label":"交易理由","count":reason_count,"missing":count-reason_count,"percent":percentage(reason_count,count)},
        {"label":"策略標記","count":strategy_count,"missing":count-strategy_count,"percent":percentage(strategy_count,count)},
        {"label":"交易備註","count":note_count,"missing":count-note_count,"percent":percentage(note_count,count)}
    ]
    observations=[]
    if count==0:
        observations.append({"title":"本期尚無交易","text":"此期間沒有交易紀錄，可切換其他日期或前往智慧交易日誌。","kind":"neutral"})
    else:
        observations.append({"title":"本期交易紀錄",
            "text":f"記錄了 {count} 筆交易，涵蓋 {summary['unique_stocks']} 檔股票或 ETF。其中買進 {len(buys)} 筆、賣出 {len(sells)} 筆。","kind":"neutral"})
        if reason_count<count:
            observations.append({"title":"補充交易理由",
                "text":f"有 {count-reason_count} 筆尚未填寫理由。可回想當時的觀察依據與交易目的，方便日後比較。","kind":"attention"})
        else:
            observations.append({"title":"交易理由均已記錄","text":"本期每筆交易都有理由；可進一步回顧事後結果是否與原先預期一致。","kind":"positive"})
        if strategy_count<count:
            observations.append({"title":"整理策略標記",
                "text":f"有 {count-strategy_count} 筆未填策略。可依原本的決策方式補寫，讓後續策略回顧更清楚。","kind":"attention"})
        if note_count<count:
            observations.append({"title":"留下反思紀錄","text":f"有 {count-note_count} 筆未填備註。備註可用來記錄後續結果與自己學到的事情。","kind":"neutral"})
        if not sells and not cost_warning:
            observations.append({"title":"本期沒有賣出紀錄","text":"本期已實現損益為 0，不代表仍持有部位沒有漲跌。","kind":"neutral"})
    return {"period":date_range,"summary":summary,"activity":activity_buckets(rows,date.fromisoformat(lo),date.fromisoformat(hi)),
            "strategies":strategy_summary(rows),"completeness":completeness,
            "observations":observations,"recent_trades":recent,"positions_at_end":positions_at_end,
            "method":{"source":"個人交易日誌（非即時行情）","cost":"移動加權平均成本",
                "profit":"期間內賣出的成交金額減去對應持有成本，包含期初持有的成本基礎。",
                "note":"未計入手續費、交易稅、股利及公司行動調整。期末持有成本不是市場價值；無法由本報告推算未實現損益或總報酬。",
                "reflection":"學習重點由交易紀錄統計生成，非 AI 評分或買賣建議。"}}
