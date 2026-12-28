import pytest

from app import create_app


@pytest.fixture
def client(journal_client):
    return journal_client


def make_trade(**changes):
    data = {
        "stock_code": "0050",
        "stock_name": "元大台灣50",
        "trade_date": "2026-01-02",
        "side": "BUY",
        "unit_price": "80.123456",
        "quantity": 100,
        "strategy": "長期投資",
        "reason": "示範交易測試",
        "note": "測試紀錄"
    }

    data.update(changes)
    return data


def test_trade_crud(client):
    url = "/api/journal/trades"

    # 新增交易
    response = client.post(
        url,
        json=make_trade()
    )

    assert response.status_code == 201

    trade_id = response.get_json()["id"]

    # 查詢交易
    response = client.get(url)
    result = response.get_json()

    assert response.status_code == 200
    assert result["total"] == 1
    assert result["data"][0]["stock_code"] == "0050"
    assert result["data"][0]["quantity"] == 100
    assert result["data"][0]["unit_price"] == "80.123456"

    # 修改交易
    response = client.put(
        f"{url}/{trade_id}",
        json=make_trade(quantity=120)
    )

    assert response.status_code == 200

    result = client.get(url).get_json()
    assert result["data"][0]["quantity"] == 120

    # 刪除交易
    response = client.delete(f"{url}/{trade_id}")

    assert response.status_code == 200
    assert client.get(url).get_json()["total"] == 0

    # 重複刪除不存在的紀錄
    assert client.delete(
        f"{url}/{trade_id}"
    ).status_code == 404


def test_oversell_rollback(client):
    url = "/api/journal/trades"

    # 先買進100股
    buy = client.post(url, json=make_trade())
    assert buy.status_code == 201

    buy_id = buy.get_json()["id"]

    # 嘗試賣出101股，應拒絕
    response = client.post(
        url,
        json=make_trade(
            side="SELL",
            quantity=101
        )
    )

    assert response.status_code == 409

    # 確認失敗的交易沒有寫入資料庫
    assert client.get(url).get_json()["total"] == 1

    # 合法賣出50股
    response = client.post(
        url,
        json=make_trade(
            side="SELL",
            quantity=50
        )
    )

    assert response.status_code == 201

    # 不允許修改買進股數造成負持股
    response = client.put(
        f"{url}/{buy_id}",
        json=make_trade(quantity=40)
    )

    assert response.status_code == 409

    # 不允許刪除買進紀錄造成負持股
    response = client.delete(f"{url}/{buy_id}")
    assert response.status_code == 409

    # 確認原本的交易紀錄沒有被破壞
    result = client.get(url).get_json()

    assert result["total"] == 2

    original_buy = next(
        trade for trade in result["data"]
        if trade["id"] == buy_id
    )

    assert original_buy["quantity"] == 100


@pytest.mark.parametrize("changes", [
    {"stock_code": 50},
    {"unit_price": 80},
    {"unit_price": "0"},
    {"quantity": True},
    {"quantity": 0},
    {"trade_date": "2026-02-30"},
    {"side": "HOLD"},
    {"account_id": "another_account"},
    {"stock_name": ""}
])
def test_invalid_trade(client, changes):
    response = client.post(
        "/api/journal/trades",
        json=make_trade(**changes)
    )

    assert response.status_code == 400

    result = client.get(
        "/api/journal/trades"
    ).get_json()

    assert result["total"] == 0