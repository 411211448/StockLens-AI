import pytest

from app.services.finance import calculate_position


def test_profit():
    result = calculate_position(137, "82.7", "91.35")

    assert result["quantity"] == 137
    assert result["cost"] == "11329.90"
    assert result["market_value"] == "12514.95"
    assert result["unrealized_profit"] == "1185.05"
    assert result["return_rate"] == "10.46"


def test_loss():
    result = calculate_position(100, "100", "90")

    assert result["unrealized_profit"] == "-1000.00"
    assert result["return_rate"] == "-10.00"


def test_break_even():
    result = calculate_position(100, "50", "50")

    assert result["unrealized_profit"] == "0.00"
    assert result["return_rate"] == "0.00"


@pytest.mark.parametrize(
    "quantity,cost,price",
    [
        (0, "50", "60"),
        (-1, "50", "60"),
        (1.5, "50", "60"),
        (True, "50", "60"),
        (100, "0", "60"),
        (100, "50", "-10"),
        (100, "abc", "60"),
        (100, "NaN", "60"),
        (100, "50", "Infinity"),
    ],
)
def test_invalid_input(quantity, cost, price):
    with pytest.raises(ValueError):
        calculate_position(quantity, cost, price)