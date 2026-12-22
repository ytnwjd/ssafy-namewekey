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
    response = client.get(
        "/api/v1/trends/bluesky/mentions/",
        {"period": "invalid"},
    )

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
        cursor.return_value.__enter__.return_value.fetchall.return_value = rows

        response = client.get(f"/api/v1/trends/bluesky/{endpoint}/")

    assert response.status_code == 200

    body = response.json()

    assert body["code"] == "SUCCESS"
    assert "as_of" in body["data"]
    assert len(body["data"]["results"]) == 1
    assert body["data"]["results"][0]["name"] == "Kafka"
