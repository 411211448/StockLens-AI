def test_unauthorized_access(journal_app):
    client = journal_app.test_client()

    assert client.get(
        "/api/journal/trades"
    ).status_code == 401

    assert client.get(
        "/api/journal/portfolio"
    ).status_code == 401

    assert client.get(
        "/journal"
    ).status_code == 302


def test_member_data_isolation(make_member_client):
    member_a = make_member_client("a@example.test")
    member_b = make_member_client("b@example.test")

    trade = {
        "stock_code": "2330",
        "stock_name": "台積電",
        "trade_date": "2025-01-02",
        "side": "BUY",
        "unit_price": "100",
        "quantity": 10
    }

    created = member_a.post(
        "/api/journal/trades",
        json=trade
    )

    assert created.status_code == 201

    trade_id = created.get_json()["id"]

    assert member_a.get(
        "/api/journal/trades"
    ).get_json()["total"] == 1

    assert member_b.get(
        "/api/journal/trades"
    ).get_json()["total"] == 0

    assert member_b.put(
        f"/api/journal/trades/{trade_id}",
        json=trade
    ).status_code == 404

    assert member_b.delete(
        f"/api/journal/trades/{trade_id}"
    ).status_code == 404

    assert member_a.get(
        "/api/journal/trades"
    ).get_json()["total"] == 1


def test_missing_journal_csrf(journal_client):
    journal_client.environ_base.pop(
        "HTTP_X_CSRF_TOKEN", None
    )

    response = journal_client.post(
        "/api/journal/trades",
        json={}
    )

    assert response.status_code == 403