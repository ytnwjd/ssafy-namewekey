"""공개 스킬 검색의 HTTP, PostgreSQL 및 OpenAPI 계약."""

from datetime import timedelta

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework import serializers
from rest_framework.test import APIClient
from rest_framework_simplejwt.exceptions import ExpiredTokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.profiles.models import Skill

pytestmark = pytest.mark.django_db
ITEM_FIELDS = {"id", "slug", "name", "category", "roles"}


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def url():
    return reverse("skill-search")


@pytest.fixture
def skill():
    def create(slug, name="Fixture", **kwargs):
        kwargs.setdefault("category", Skill.Category.LANGUAGE)
        return Skill.objects.create(slug=slug, name=name, **kwargs)

    return create


def search(client, url, **params):
    response = client.get(url, params)
    assert response.status_code == 200, response.content
    return response.json()["data"]


def assert_validation_error(response, field):
    assert response.status_code == 400
    body = response.json()
    assert set(body) == {"code", "message", "data", "details"}
    assert body["code"] == "VALIDATION_ERROR"
    assert body["message"] == "입력값을 확인해 주세요."
    assert body["data"] is None
    assert body["details"][field]


def test_public_envelope_and_fields(client, url, skill):
    python = skill("python", "Python", roles=["backend", "data", "ai"])
    assert url == "/api/v1/skills/"
    response = client.get(url, {"q": "python"})
    assert response.status_code == 200
    assert response.json() == {
        "code": "SUCCESS",
        "message": None,
        "data": [
            {
                "id": python.pk,
                "slug": "python",
                "name": "Python",
                "category": "language",
                "roles": ["backend", "data", "ai"],
            }
        ],
    }


@pytest.mark.parametrize("kind", ["invalid", "expired", "pending"])
def test_public_access_with_jwt(client, url, skill, kind):
    match = skill("needle")
    jwt = "not-a-jwt"
    if kind != "invalid":
        user = User.objects.create_user(
            email="skill-search@example.com",
            name="테스트",
            status=User.Status.PENDING,
            terms_agreed_at=timezone.now(),
        )
        token = AccessToken.for_user(user)
        if kind == "expired":
            token.set_exp(from_time=timezone.now() - timedelta(hours=1))
            with pytest.raises(ExpiredTokenError):
                AccessToken(str(token))
        jwt = str(token)
    response = client.get(url, {"q": "needle"}, HTTP_AUTHORIZATION=f"Bearer {jwt}")
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["data"]] == [match.pk]


def test_post_has_no_side_effects(client, url, skill):
    skill("needle")
    before = list(Skill.objects.order_by("id").values())
    response = client.post(url, {"slug": "new", "name": "New"}, format="json")
    assert response.status_code == 405
    assert list(Skill.objects.order_by("id").values()) == before


def test_rank_exact_prefix_contains_and_ties(client, url, skill):
    alias_contains = skill("rank-six", "A", aliases=["xNeedle", "xNeedleY"])
    slug_contains = skill("x-needle", "B")
    name_contains = skill("rank-five", "Cneedle")
    alias_prefix = skill("rank-four", "D", aliases=["NeEdLe-x"])
    slug_prefix = skill("needle-slug", "E")
    name_prefix = skill("rank-three", "Needle name")
    alias_exact = skill("rank-two", "F", aliases=["NeEdLe", "Needle-more"], is_strict=True)
    exact_slug = skill("needle", "Z")
    exact_name = skill("rank-one", "Needle")
    tie_later = skill("rank-one-tie", "Needle")
    overlapping = skill("rank-one-overlap", "Needle", aliases=["needle", "xneedle"])
    skill("concept", "Needle", category=Skill.Category.CONCEPT)
    skill("unmatched", "Other", aliases=[])
    skill("split-alias", "Other", aliases=["nee", "dle"])
    expected = [
        exact_name,
        tie_later,
        overlapping,
        exact_slug,
        alias_exact,
        slug_prefix,
        name_prefix,
        alias_prefix,
        slug_contains,
        name_contains,
        alias_contains,
    ]
    assert [item["id"] for item in search(client, url, q="nEeDlE")] == [
        match.pk for match in expected
    ]
    assert [item["id"] for item in search(client, url, q="needle", limit=3)] == [
        match.pk for match in expected[:3]
    ]


@pytest.mark.parametrize("strict", [False, True])
def test_korean_alias_and_strict_independence(client, url, skill, strict):
    match = skill("python", "Python", aliases=["파이썬"], is_strict=strict)
    assert [item["id"] for item in search(client, url, q="이썬")] == [match.pk]


@pytest.mark.parametrize(("query", "name"), [("C%2B%2B", "C++"), ("C%23", "C#"), (".NET", ".NET")])
def test_encoded_skill_names(client, url, skill, query, name):
    match = skill("match", name)
    skill("decoy", name.replace("+", "").replace("#", "").replace(".", ""))
    response = client.get(f"{url}?q={query}")
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["data"]] == [match.pk]


@pytest.mark.parametrize("query", ["a%b", "a_b", "a\\b", "' OR 1=1 --"])
def test_literal_patterns_and_bound_parameters(client, url, skill, query):
    exact_name = skill("exact-name", query)
    exact = skill("exact", "Z", aliases=[query])
    prefix_name = skill("prefix-name", query + "X")
    prefix = skill("prefix", "Y", aliases=[query + "X"])
    contains_name = skill("contains-name", "X" + query + "X")
    contains = skill("contains", "A", aliases=["X" + query + "X"])
    skill("decoy", "axb", aliases=["axb", "axxb", "ab"])
    executed = []

    def capture(execute, sql, params, many, context):
        executed.append((sql, params))
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture):
        data = search(client, url, q=query)
    assert [item["id"] for item in data] == [
        exact_name.pk,
        exact.pk,
        prefix_name.pk,
        prefix.pk,
        contains_name.pk,
        contains.pk,
    ]
    [(sql, params)] = executed
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    assert query not in sql
    assert {escaped, f"{escaped}%", f"%{escaped}%"} <= set(params)


@pytest.mark.parametrize("params", [{}, {"q": ""}, {"q": " \t "}, {"q": "no-such-skill"}])
def test_empty_and_no_match(client, url, skill, params):
    skill("available")
    assert search(client, url, **params) == []


def test_query_trim_and_length(client, url, skill, django_assert_num_queries):
    query = "가" * 100
    match = skill("long-alias", aliases=[query])
    assert [item["id"] for item in search(client, url, q=f" \t{query} ")] == [match.pk]
    with django_assert_num_queries(0):
        assert_validation_error(client.get(url, {"q": query + "가"}), "q")
        assert_validation_error(client.get(f"{url}?q=needle%00"), "q")


@pytest.mark.parametrize("limit", ["", "1.0", "2.00", "1.2", "1e1", "-1", "0", "51", "x"])
def test_invalid_limit_even_without_query(client, url, limit, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert_validation_error(client.get(url, {"limit": limit}), "limit")


def test_stock_integer_field_accepts_decimal_integer():
    assert serializers.IntegerField().run_validation("1.0") == 1


def test_database_applies_search_order_limit_and_no_n_plus_one(
    client, url, django_assert_num_queries
):
    assert connection.vendor == "postgresql"
    Skill.objects.bulk_create(
        [
            Skill(
                slug=f"bulk-{i:02}",
                name=f"Skill {i:02}",
                category=Skill.Category.TOOL,
                roles=["backend"],
                aliases=["x-needle-y", "second-needle"],
            )
            for i in reversed(range(55))
        ]
    )
    for params, expected_limit in [({}, 20), ({"limit": 1}, 1), ({"limit": 50}, 50)]:
        with django_assert_num_queries(1) as captured:
            data = search(client, url, q="needle", **params)
        assert [item["slug"] for item in data] == [f"bulk-{i:02}" for i in range(expected_limit)]
        assert all(item["roles"] == ["backend"] for item in data)
        sql = captured.captured_queries[0]["sql"]
        assert 'WHERE (NOT ("skill"."category"' in sql
        assert "CASE WHEN" in sql
        assert 'EXISTS (SELECT 1 FROM unnest("skill"."aliases")' in sql
        assert "ILIKE" in sql
        assert "ORDER BY CASE" in sql
        assert '"skill"."name" ASC, "skill"."id" ASC' in sql
        assert sql.endswith(f"LIMIT {expected_limit}")


def test_openapi_public_envelopes_and_parameter_contract(url, django_assert_num_queries):
    with django_assert_num_queries(0):
        schema = SchemaGenerator().get_schema(request=None, public=True)
    operations = schema["paths"][url]
    assert set(operations) == {"get"}
    operation = operations["get"]
    assert operation.get("security", []) in ([], [{}])
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}
    assert set(parameters) == {"q", "limit"}
    assert all(
        param["in"] == "query" and not param.get("required") for param in parameters.values()
    )
    assert parameters["q"]["schema"] == {"type": "string", "maxLength": 100, "default": ""}
    assert parameters["limit"]["schema"] == {
        "type": "integer",
        "default": 20,
        "minimum": 1,
        "maximum": 50,
    }
    responses = operation["responses"]
    assert {"401", "403"}.isdisjoint(responses)
    assert responses["400"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorResponse"
    }
    envelope = responses["200"]["content"]["application/json"]["schema"]
    assert set(envelope["required"]) == {"code", "message", "data"}
    assert envelope["properties"]["code"]["example"] == "SUCCESS"
    array = envelope["properties"]["data"]
    assert array["type"] == "array"
    component = array["items"]["$ref"].rsplit("/", 1)[-1]
    fields = schema["components"]["schemas"][component]["properties"]
    assert set(fields) == ITEM_FIELDS
    assert all(field["readOnly"] for field in fields.values())
