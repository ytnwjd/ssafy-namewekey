"""공개 직군 목록 API와 OpenAPI 계약."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient
from rest_framework_simplejwt.exceptions import ExpiredTokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.profiles.models import JobRole

pytestmark = pytest.mark.django_db

ITEM_FIELDS = {"id", "slug", "name", "sort_order"}
SEED_ROLES = [
    ("backend", "백엔드", 1),
    ("frontend", "프론트엔드", 2),
    ("mobile", "모바일", 3),
    ("data", "데이터", 4),
    ("ai", "AI", 5),
    ("devops", "DevOps", 6),
]


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def url():
    return reverse("job-role-list")


def test_anonymous_get_returns_unpaginated_seed_roles(client, url):
    assert url == "/api/v1/job-roles/"
    response = client.get(url)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"code", "message", "data"}
    assert body["code"] == "SUCCESS"
    assert body["message"] is None
    assert isinstance(body["data"], list)
    assert all(set(item) == ITEM_FIELDS for item in body["data"])
    assert [(item["slug"], item["name"], item["sort_order"]) for item in body["data"]] == SEED_ROLES
    assert [item["id"] for item in body["data"]] == list(
        JobRole.objects.order_by("sort_order", "id").values_list("id", flat=True)
    )


@pytest.mark.parametrize("status", [User.Status.PENDING, User.Status.APPROVED])
def test_get_with_valid_jwt(client, url, status):
    user = User.objects.create_user(
        email="job-roles@example.com", name="테스트", status=status, terms_agreed_at=timezone.now()
    )
    jwt = str(AccessToken.for_user(user))
    assert AccessToken(jwt)["user_id"] == str(user.pk)
    assert client.get(url, HTTP_AUTHORIZATION=f"Bearer {jwt}").status_code == 200


def test_get_with_invalid_jwt(client, url):
    assert client.get(url, HTTP_AUTHORIZATION="Bearer not-a-jwt").status_code == 200


def test_get_with_expired_jwt(client, url):
    user = User.objects.create_user(
        email="expired@example.com", name="테스트", terms_agreed_at=timezone.now()
    )
    token = AccessToken.for_user(user)
    token.set_exp(from_time=timezone.now() - timedelta(hours=1))
    jwt = str(token)
    with pytest.raises(ExpiredTokenError):
        AccessToken(jwt)
    assert client.get(url, HTTP_AUTHORIZATION=f"Bearer {jwt}").status_code == 200


def test_empty_table_returns_empty_array(client, url):
    JobRole.objects.all().delete()

    response = client.get(url)

    assert response.status_code == 200
    assert response.json() == {"code": "SUCCESS", "message": None, "data": []}


def test_new_roles_are_ordered_by_sort_order_then_id(client, url):
    later = JobRole.objects.create(slug="later", name="나중", sort_order=8)
    first = JobRole.objects.create(slug="first", name="먼저", sort_order=0)
    tied = JobRole.objects.create(slug="tied", name="동일 순서", sort_order=0)

    response = client.get(url)

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["data"]] == [
        first.pk,
        tied.pk,
        *JobRole.objects.filter(slug__in=[slug for slug, _, _ in SEED_ROLES])
        .order_by("sort_order")
        .values_list("id", flat=True),
        later.pk,
    ]


@pytest.mark.parametrize(
    ("method", "status_code"),
    [("get", 200), ("post", 405), ("put", 405), ("patch", 405), ("delete", 405)],
)
def test_requests_do_not_change_roles(client, url, method, status_code):
    roles = JobRole.objects.order_by("id")
    before = list(roles.values())

    response = getattr(client, method)(url)

    assert response.status_code == status_code
    assert list(roles.values()) == before


def test_head_and_options_are_available(client, url):
    assert client.head(url).status_code == 200
    options = client.options(url)
    assert options.status_code == 200
    assert set(options.headers["Allow"].split(", ")) == {"GET", "HEAD", "OPTIONS"}


def test_openapi_documents_public_enveloped_list(url):
    schema = SchemaGenerator().get_schema(request=None, public=True)
    operations = schema["paths"][url]
    assert set(operations) == {"get"}
    operation = operations["get"]
    assert operation["tags"] == ["job-roles"]
    assert operation.get("security", []) in ([], [{}])
    responses = operation["responses"]
    assert "401" not in responses
    assert "403" not in responses

    envelope = responses["200"]["content"]["application/json"]["schema"]
    assert envelope["type"] == "object"
    assert set(envelope["required"]) == {"code", "message", "data"}
    properties = envelope["properties"]
    assert set(properties) == {"code", "message", "data"}
    assert properties["code"]["example"] == "SUCCESS"
    assert properties["message"]["nullable"] is True
    assert properties["data"]["type"] == "array"
    component = properties["data"]["items"]["$ref"].rsplit("/", 1)[-1]
    fields = schema["components"]["schemas"][component]["properties"]
    assert set(fields) == ITEM_FIELDS
    assert all(field["readOnly"] for field in fields.values())
