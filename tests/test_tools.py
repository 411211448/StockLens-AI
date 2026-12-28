import pytest

from app import create_app


URL = "/api/tools/calculate-position"

HEADERS = {"X-Tool-Key": "test-only-key"}

PAYLOAD = {
    "quantity": 137,
    "average_cost": "82.7",
    "current_price": "91.35"
}


@pytest.fixture
def client():
    app = create_app()

    app.config.update(
        TESTING=True,
        TOOL_API_KEY="test-only-key"
    )

    return app.test_client()


def test_tool_success(client):
    response = client.post(
        URL, json=PAYLOAD, headers=HEADERS
    )

    assert response.status_code == 200
    assert response.json["data"]["unrealized_profit"] == "1185.05"
    assert response.json["data"]["return_rate"] == "10.46"


def test_missing_key(client):
    response = client.post(URL, json=PAYLOAD)

    assert response.status_code == 401


def test_wrong_key(client):
    response = client.post(
        URL,
        json=PAYLOAD,
        headers={"X-Tool-Key": "wrong-key"}
    )

    assert response.status_code == 401


def test_unconfigured_api(client):
    client.application.config["TOOL_API_KEY"] = None

    response = client.post(
        URL, json=PAYLOAD, headers=HEADERS
    )

    assert response.status_code == 503


@pytest.mark.parametrize("payload", [
    {},
    {**PAYLOAD, "quantity": 0},
    {**PAYLOAD, "average_cost": "abc"},
    {**PAYLOAD, "current_price": "-10"},
])
def test_invalid_parameters(client, payload):
    response = client.post(
        URL, json=payload, headers=HEADERS
    )

    assert response.status_code == 400


def test_invalid_json(client):
    response = client.post(
        URL,
        data="invalid json",
        content_type="application/json",
        headers=HEADERS
    )

    assert response.status_code == 400


def test_homepage(journal_app, journal_client):
    guest = journal_app.test_client()

    response = guest.get("/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    assert journal_client.get("/").status_code == 200


def test_health(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json["status"] == "ok"