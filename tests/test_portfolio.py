import pytest

from app import create_app
from app.services import portfolio
from app.services.market import MarketDataError


@pytest.fixture
def client(journal_client):
    return journal_client

def add_trade(
    client,
    side,
    price,
    quantity,
    stock_code="2330",
    stock_name="台積電"
):
    response = client.post(
        "/api/journal/trades",
        json={
            "stock_code": stock_code,
            "stock_name": stock_name,
            "trade_date": "2025-01-02",
            "side": side,
            "unit_price": str(price),
            "quantity": quantity
        }
    )

    assert response.status_code == 201


def read_portfolio(client):
    response = client.get(
        "/api/journal/portfolio"
    )

    assert response.status_code == 200
    assert response.json["status"] == "ok"

    return response.json["data"]


def test_weighted_average_cost(client, monkeypatch):

    monkeypatch.setattr(
        portfolio,
        "get_stock_quotes",
        lambda codes: {
            "2330": {
                "stock_name": "台積電",
                "close_price": 110,
                "trading_date": "2025-01-03"
            }
        }
    )

    add_trade(client, "BUY", 80, 100)
    add_trade(client, "BUY", 100, 100)
    add_trade(client, "SELL", 120, 50)

    result = read_portfolio(client)

    assert result["position_count"] == 1
    assert result["positions"][0]["quantity"] == 150
    assert result["positions"][0]["average_cost"] == "90.000000"
    assert result["holding_cost"] == "13500.00"
    assert result["market_value"] == "16500.00"
    assert result["unrealized_profit"] == "3000.00"
    assert result["realized_profit"] == "1500.00"
    assert result["return_rate"] == "22.22"
    assert result["valuation_complete"] is True


def test_empty_portfolio(client, monkeypatch):

    def mock_quotes(codes):
        assert not codes
        return {}

    monkeypatch.setattr(
        portfolio,
        "get_stock_quotes",
        mock_quotes
    )

    result = read_portfolio(client)

    assert result["position_count"] == 0
    assert result["holding_cost"] == "0.00"
    assert result["market_value"] == "0.00"
    assert result["return_rate"] is None


def test_closed_position(client, monkeypatch):

    monkeypatch.setattr(
        portfolio,
        "get_stock_quotes",
        lambda codes: {}
    )

    add_trade(client, "BUY", 80, 100)
    add_trade(client, "SELL", 90, 100)

    result = read_portfolio(client)

    assert result["position_count"] == 0
    assert result["holding_cost"] == "0.00"
    assert result["realized_profit"] == "1000.00"


def test_market_data_failure(client, monkeypatch):

    def mock_quotes(codes):
        raise MarketDataError("測試資料來源異常")

    monkeypatch.setattr(
        portfolio,
        "get_stock_quotes",
        mock_quotes
    )

    add_trade(client, "BUY", 80, 100)

    result = read_portfolio(client)

    assert result["holding_cost"] == "8000.00"
    assert result["market_value"] is None
    assert result["unrealized_profit"] is None
    assert result["return_rate"] is None
    assert result["valuation_complete"] is False


def test_batch_quotes(client, monkeypatch):

    calls = []

    def mock_quotes(codes):
        calls.append(set(codes))

        return {
            "2330": {
                "stock_name": "台積電",
                "close_price": 100,
                "trading_date": "2025-01-03"
            }
        }

    monkeypatch.setattr(
        portfolio,
        "get_stock_quotes",
        mock_quotes
    )

    add_trade(client, "BUY", 80, 100)
    add_trade(
        client, "BUY", 50, 100,
        "0050", "元大台灣50"
    )

    result = read_portfolio(client)

    assert len(calls) == 1
    assert calls[0] == {"2330", "0050"}

    assert result["position_count"] == 2
    assert result["priced_count"] == 1
    assert result["valuation_complete"] is False
    assert result["market_value"] is None