from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient


@pytest.fixture
def client(django_user_model):
    client = APIClient()
    client.force_authenticate(
        user=django_user_model(
            status=django_user_model.Status.APPROVED,
        )
    )
    return client


def test_invalid_period(client):
    with patch("apps.trends.views.connection.cursor") as cursor:
        response = client.get(
            "/api/v1/trends/bluesky/mentions/",
            {"period": "invalid"},
        )
        cursor.assert_not_called()

    assert response.status_code == 400

    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["data"] is None
    assert "details" in body


@pytest.mark.parametrize(
    ("endpoint", "rows"),
    [
        (
            "rising",
            [("101", "Kafka", 10, 5)],
        ),
        (
            "mentions",
            [
                (
                    datetime(2026, 12, 21, tzinfo=UTC),
                    "101",
                    "Kafka",
                    10,
                )
            ],
        ),
    ],
)
def test_success_response(client, endpoint, rows):
    with patch("apps.trends.views.connection.cursor") as cursor:
        cur = cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = ("bluesky_skill_mention",)
        cur.fetchall.return_value = rows

        response = client.get(f"/api/v1/trends/bluesky/{endpoint}/")

    assert response.status_code == 200

    body = response.json()

    assert body["code"] == "SUCCESS"
    assert "as_of" in body["data"]
    assert len(body["data"]["results"]) == 1
    assert body["data"]["results"][0]["name"] == "Kafka"


@pytest.mark.parametrize(
    ("endpoint", "params", "expected_period"),
    [
        ("rising", {}, None),
        ("mentions", {}, "24h"),
        ("mentions", {"period": "1h"}, "1h"),
        ("mentions", {"period": "24h"}, "24h"),
        ("mentions", {"period": "7d"}, "7d"),
    ],
)
def test_missing_table(client, endpoint, params, expected_period):
    with patch("apps.trends.views.connection.cursor") as cursor:
        cur = cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = (None,)

        response = client.get(
            f"/api/v1/trends/bluesky/{endpoint}/",
            params,
        )

        cur.execute.assert_called_once_with("SELECT to_regclass('bluesky_skill_mention')")
        cur.fetchone.assert_called_once_with()
        cur.fetchall.assert_not_called()

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "SUCCESS"

    data = body["data"]
    assert data["as_of"] is not None
    assert data["results"] == []

    if expected_period is None:
        assert set(data) == {"as_of", "results"}
    else:
        assert set(data) == {"period", "as_of", "results"}
        assert data["period"] == expected_period
