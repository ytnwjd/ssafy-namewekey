"""기업 모델의 PostgreSQL 스키마와 저장 규칙."""

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.companies.models import Company, make_name_key

pytestmark = pytest.mark.django_db

COLUMNS = {
    *("id", "name", "name_key", "aliases", "industry", "logo_image", "homepage_url"),
    *("is_featured", "is_hidden", "created_by_id", "created_at", "updated_at"),
}


def test_table_matches_erd():
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name, data_type, udt_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = 'company'
            """
        )
        columns = {name: (kind, udt, nullable) for name, kind, udt, nullable in cursor.fetchall()}
        constraints = connection.introspection.get_constraints(cursor, "company")

    assert set(columns) == COLUMNS
    assert columns["id"][:2] == ("bigint", "int8")
    assert columns["aliases"][:2] == ("ARRAY", "_text")
    assert {name for name, info in columns.items() if info[2] == "YES"} == {"created_by_id"}

    unique = {tuple(c["columns"]) for c in constraints.values() if c["unique"]}
    assert {("id",), ("name",), ("name_key",)} <= unique

    gin = constraints["ix_company_aliases"]
    assert gin["type"] == "gin" and gin["columns"] == ["aliases"]


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("LG CNS", "lgcns"),
        ("엔씨 소프트", "엔씨소프트"),
        (" Kakao\tPay ", "kakaopay"),
        ("네이버", "네이버"),
    ],
)
def test_make_name_key(name, key):
    assert make_name_key(name) == key


def test_save_sets_name_key():
    company = Company.objects.create(name="LG CNS")
    assert company.name_key == "lgcns"

    company.name = "LG 씨엔에스"
    company.save(update_fields=["name"])
    company.refresh_from_db()
    assert company.name_key == "lg씨엔에스"


def test_defaults():
    company = Company.objects.create(name="토스")
    company.refresh_from_db()

    assert company.aliases == []
    assert (company.industry, company.logo_image, company.homepage_url) == ("", "", "")
    assert not company.is_featured and not company.is_hidden
    assert company.created_by is None


def test_same_name_key_is_rejected():
    Company.objects.create(name="LG CNS")

    with pytest.raises(IntegrityError) as error, transaction.atomic():
        Company.objects.create(name="lg cns")

    assert error.value.__cause__.diag.constraint_name.startswith("company_name_key")


def test_deleting_creator_keeps_company():
    user = get_user_model().objects.create_user(
        email="company@example.com", name="추가한 사람", terms_agreed_at=timezone.now()
    )
    company = Company.objects.create(name="무신사", created_by=user)

    user.delete()
    company.refresh_from_db()

    assert company.created_by is None


def test_find_by_alias_uses_array_contains():
    toss = Company.objects.create(name="토스", aliases=["비바리퍼블리카", "Toss"])
    Company.objects.create(name="카카오", aliases=["Kakao"])

    assert list(Company.objects.filter(aliases__contains=["Toss"])) == [toss]
