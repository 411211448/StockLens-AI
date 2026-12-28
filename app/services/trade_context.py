"""Read-only transaction context using the existing journal cost calculation."""
from decimal import Decimal, localcontext
from datetime import date, datetime, timedelta, timezone

from app.services.portfolio import calculate_holdings, format_money, PRICE_SCALE


def taipei_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def validate_date(day):
    if not isinstance(day, str):
        raise ValueError("請選擇有效的交易日期")
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        raise ValueError("請選擇有效的交易日期") from None
    if parsed.isoformat() != day or parsed > taipei_today():
        raise ValueError("交易日期不正確或晚於今天")
    return day


def load_trade_history(db, account_id):
    return [dict(row) for row in db.execute(
        """SELECT id, stock_code, stock_name, trade_date, side,
                  unit_price_micros, quantity
           FROM journal_trades WHERE account_id = ?
           ORDER BY trade_date, id""", (account_id,)
    ).fetchall()]


def transaction_position(rows, day, edit_id=None):
    """Remove original transaction during edit; preserve its actual same-day ordering."""
    validate_date(day)
    if edit_id is not None:
        if type(edit_id) is not int or not any(row["id"] == edit_id for row in rows):
            raise LookupError("查無交易紀錄")
        order_id = edit_id
    else:
        order_id = max((row["id"] for row in rows), default=0) + 1
    base = [row for row in rows if row["id"] != edit_id]
    prior = [row for row in base if (row["trade_date"], row["id"]) < (day, order_id)]
    positions, _ = calculate_holdings(prior)
    return positions, base, order_id


def context_for(db, account_id, day, edit_id=None):
    rows = load_trade_history(db, account_id)
    positions, _, _ = transaction_position(rows, day, edit_id)
    return {
        "trade_date": day,
        "edit_id": edit_id,
        "positions": [{
            "stock_code": pos["stock_code"],
            "stock_name": pos["stock_name"],
            "quantity": pos["quantity"],
            "holding_cost": format_money(pos["holding_cost"]),
            "average_cost": format_money(pos["average_cost"], "0.000001"),
        } for pos in sorted(positions, key=lambda pos: pos["stock_code"])],
        "cost_method": "移動加權平均成本",
        "note": "依日誌已儲存紀錄計算，未含手續費、交易稅、股利及公司行動調整。",
    }


def preview_for(db, account_id, values, edit_id=None):
    """values must be the existing journal.validate_trade returned tuple."""
    code, name, day, side, price_micros, qty = values[:6]
    rows = load_trade_history(db, account_id)
    positions, base, order_id = transaction_position(rows, day, edit_id)
    selected = next((pos for pos in positions if pos["stock_code"] == code), None)
    old_qty = selected["quantity"] if selected else 0
    old_cost = selected["holding_cost"] if selected else Decimal(0)
    if side == "SELL" and qty > old_qty:
        raise ValueError("賣出股數超過交易當時日誌持有股數")
    simulated = base + [{
        "id": order_id, "stock_code": code, "stock_name": name, "trade_date": day,
        "side": side, "unit_price_micros": price_micros, "quantity": qty,
    }]
    simulated.sort(key=lambda row: (row["trade_date"], row["id"]))
    try:
        calculate_holdings(simulated)
    except ValueError:
        raise ValueError("這筆交易將使其後的交易紀錄持股不足，請檢查日期、股數及既有紀錄") from None
    with localcontext() as ctx:
        ctx.prec = 50
        gross = Decimal(price_micros) / PRICE_SCALE * qty
        removed = profit = rate = None
        if side == "SELL":
            removed = old_cost if qty == old_qty else old_cost * qty / old_qty
            profit = gross - removed
            rate = profit / removed * 100 if removed > 0 else None
            remaining = old_qty - qty
        else:
            remaining = old_qty + qty
        return {
            "stock_code": code, "trade_date": day, "side": side,
            "gross_amount": format_money(gross),
            "sale_cost": format_money(removed),
            "gross_realized_profit": format_money(profit),
            "gross_return_pct": format_money(rate),
            "before_quantity": old_qty,
            "after_quantity": remaining,
            "cost_method": "移動加權平均成本",
            "note": "交易前試算；未含手續費、交易稅、股利及公司行動調整。",
        }


def reference_quote(stock_code):
    """A latest completed-session quote, never an execution price or live quote."""
    import re
    from decimal import InvalidOperation
    from app.services.market import get_stock_quote, get_market_cutoff_date, MarketDataError, StockNotFoundError

    if not isinstance(stock_code, str) or not re.fullmatch(r"[0-9]{4,6}[A-Z]?", stock_code):
        raise ValueError("股票代號格式不正確")
    result = {
        "stock_code": stock_code, "price": None, "data_date": None,
        "source": "臺灣證券交易所（每日成交行情）",
        "data_type": "收盤價", "status": "unavailable",
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        quote = get_stock_quote(stock_code)
        if not isinstance(quote, dict) or quote.get("stock_code") != stock_code:
            raise ValueError("行情回傳標的不一致")
        price = Decimal(str(quote.get("close_price")))
        if not price.is_finite() or not 0 < price < Decimal("1000000000"):
            raise ValueError("行情價格無效")
        data_date = quote.get("trading_date")
        validate_date(data_date)
        cutoff = get_market_cutoff_date().isoformat()
        if data_date > cutoff:
            raise ValueError("行情日期超出既有收盤資料截止日")
        # Preserve precision, use a decimal string and not a float for the actual input.
        text = format(price, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,6})?", text):
            raise ValueError("行情價格精度超出交易紀錄支援範圍")
        source = quote.get("source")
        if isinstance(source, str) and source.strip():
            result["source"] = source
        result.update(price=text, data_date=data_date, status="available",
                      reason=None, target_date=cutoff,
                      freshness=("資料日早於截止日，可能為休市、停牌或資料延遲；最新狀態待確認。"
                                 if data_date < cutoff else "符合既有資料截止日；非即時報價。"))
    except (MarketDataError, StockNotFoundError, InvalidOperation, ValueError, TypeError, OverflowError):
        result["reason"] = "目前無法取得或核對有效收盤行情，請稍後重查或手動輸入實際成交價。"
    return result
