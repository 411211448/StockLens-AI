from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_HALF_UP,
    localcontext
)

from app.journal_db import get_db

from app.services.market import (
    get_stock_quotes,
    MarketDataError
)


ZERO = Decimal("0")
PRICE_SCALE = Decimal("1000000")


def format_money(value, places="0.01"):
    if value is None:
        return None

    return str(value.quantize(
        Decimal(places),
        rounding=ROUND_HALF_UP
    ))


def calculate_holdings(rows):
    holdings = {}
    realized_profit = ZERO

    with localcontext() as context:
        context.prec = 50

        for row in rows:
            code = row["stock_code"]
            quantity = row["quantity"]

            price = (
                Decimal(row["unit_price_micros"])
                / PRICE_SCALE
            )

            if quantity <= 0 or price <= 0:
                raise ValueError("交易紀錄資料異常")

            if code not in holdings:
                holdings[code] = {
                    "stock_code": code,
                    "stock_name": row["stock_name"],
                    "quantity": 0,
                    "holding_cost": ZERO
                }

            position = holdings[code]
            position["stock_name"] = row["stock_name"]

            if row["side"] == "BUY":
                position["quantity"] += quantity
                position["holding_cost"] += price * quantity

            elif row["side"] == "SELL":
                old_quantity = position["quantity"]

                if quantity > old_quantity:
                    raise ValueError("交易紀錄存在超額賣出")

                if quantity == old_quantity:
                    removed_cost = position["holding_cost"]

                else:
                    removed_cost = (
                        position["holding_cost"]
                        * quantity
                        / old_quantity
                    )

                realized_profit += (
                    price * quantity - removed_cost
                )

                position["quantity"] -= quantity
                position["holding_cost"] -= removed_cost

                if position["quantity"] == 0:
                    position["holding_cost"] = ZERO

            else:
                raise ValueError("未知的交易類型")

        positions = []

        for position in holdings.values():
            if position["quantity"] > 0:
                position["average_cost"] = (
                    position["holding_cost"]
                    / position["quantity"]
                )

                positions.append(position)

    return positions, realized_profit


def get_portfolio_summary(account_id="demo"):
    db = get_db()

    rows = db.execute("""
        SELECT *
        FROM journal_trades
        WHERE account_id = ?
        ORDER BY trade_date, id
    """, (account_id,)).fetchall()

    positions, realized_profit = calculate_holdings(rows)

    stock_codes = [
        position["stock_code"]
        for position in positions
    ]

    try:
        quotes = get_stock_quotes(stock_codes)

    except MarketDataError:
        quotes = {}

    with localcontext() as context:
        context.prec = 50

        total_cost = ZERO
        total_market_value = ZERO

        priced_count = 0
        trading_dates = set()
        details = []
        values = []

        for position in positions:
            code = position["stock_code"]
            quantity = position["quantity"]
            cost = position["holding_cost"]

            total_cost += cost

            quote = quotes.get(code)

            current_price = None
            market_value = None
            profit = None
            return_rate = None
            trading_date = None

            if quote is not None:
                try:
                    price = Decimal(
                        str(quote.get("close_price"))
                    )

                    if price.is_finite() and price > 0:
                        current_price = price

                except (InvalidOperation, ValueError):
                    pass

            if current_price is not None:
                market_value = current_price * quantity
                profit = market_value - cost
                return_rate = profit / cost * 100

                total_market_value += market_value
                priced_count += 1

                trading_date = quote.get("trading_date")

                if trading_date:
                    trading_dates.add(trading_date)

            values.append(market_value)

            details.append({
                "stock_code": code,
                "stock_name": (
                    quote.get("stock_name", position["stock_name"])
                    if quote else position["stock_name"]
                ),
                "quantity": quantity,
                "average_cost": format_money(
                    position["average_cost"], "0.000001"
                ),
                "holding_cost": format_money(cost),
                "current_price": (
                    format(current_price, "f")
                    if current_price is not None else None
                ),
                "market_value": format_money(market_value),
                "unrealized_profit": format_money(profit),
                "return_rate": format_money(return_rate),
                "trading_date": trading_date,
                "price_status": (
                    "available" if current_price is not None
                    else "unavailable"
                )
            })

        valuation_complete = priced_count == len(positions)

        total_profit = None
        total_return = None

        if valuation_complete:
            total_profit = total_market_value - total_cost

            if total_cost > 0:
                total_return = total_profit / total_cost * 100

        for detail, value in zip(details, values):
            allocation = None

            if (
                valuation_complete
                and value is not None
                and total_market_value > 0
            ):
                allocation = (
                    value / total_market_value * 100
                )

            detail["allocation_pct"] = format_money(allocation)

        return {
            "position_count": len(positions),
            "priced_count": priced_count,
            "valuation_complete": valuation_complete,

            "holding_cost": format_money(total_cost),

            "market_value": format_money(
                total_market_value
                if valuation_complete else None
            ),

            "unrealized_profit": format_money(total_profit),
            "return_rate": format_money(total_return),

            "realized_profit": format_money(realized_profit),

            "trading_dates": sorted(trading_dates),

            "positions": details,

            "source": "臺灣證券交易所",
            "data_type": "每日成交資訊",
            "cost_method": "移動加權平均成本",

            "note": "未計入手續費、交易稅、股利及公司行動調整"
        }