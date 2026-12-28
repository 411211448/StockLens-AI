from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def calculate_position(quantity, average_cost, current_price):

    if type(quantity) is not int or quantity <= 0:
        raise ValueError("股數必須為正整數")

    try:
        average_cost = Decimal(str(average_cost))
        current_price = Decimal(str(current_price))
    except (InvalidOperation, ValueError):
        raise ValueError("價格格式不正確")

    if not average_cost.is_finite() or not current_price.is_finite():
        raise ValueError("價格必須為有效數值")

    if average_cost <= 0 or current_price <= 0:
        raise ValueError("價格必須大於零")

    cost = average_cost * quantity
    market_value = current_price * quantity
    profit = market_value - cost
    return_rate = profit / cost * 100

    def round_value(value):
        return str(
            value.quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )
        )

    return {
        "quantity": quantity,
        "cost": round_value(cost),
        "market_value": round_value(market_value),
        "unrealized_profit": round_value(profit),
        "return_rate": round_value(return_rate)
    }