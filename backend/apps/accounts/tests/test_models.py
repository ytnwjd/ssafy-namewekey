"""반 · 사용자 모델 테스트."""

import pytest
from django.contrib.auth import authenticate
from django.db import IntegrityError, connection
from django.db.models import RestrictedError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Classroom, User

pytestmark = pytest.mark.django_db

PASSWORD = "wekey-test-1234"


def make_user(email="member@example.com", **kwargs):
    """필수 값을 채운 사용자를 만든다."""
    kwargs.setdefault("name", "테스트")
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(email, PASSWORD, **kwargs)


def get_columns(table):
    """DB에 실제로 만들어진 컬럼 이름을 가져온다."""
    with connection.cursor() as cursor:
        return {c.name for c in connection.introspection.get_table_description(cursor, table)}


def test_initial_classroom_is_seeded():
    classroom = Classroom.objects.get()
    assert classroom.name == "16기 대전 5반"
    assert (classroom.cohort, classroom.region, classroom.class_number) == (16, "대전", 5)
    assert classroom.is_active


def test_classroom_identity_is_unique():
    with pytest.raises(IntegrityError):
        Classroom.objects.create(name="다른 이름", cohort=16, region="대전", class_number=5)


def test_tables_match_erd():
    assert get_columns("class") == {
        *("id", "name", "cohort", "region", "class_number"),
        *("is_active", "created_at", "updated_at"),
    }
    assert get_columns("app_user") == {
        *("id", "email", "password", "last_login", "is_active", "is_staff", "is_superuser"),
        *("name", "class_id", "role", "status"),
        *("rejected_reason", "reviewed_at", "reviewed_by_id"),
        *("headline", "profile_image", "github_url", "main_layout", "notification_settings"),
        *("terms_agreed_at", "is_demo_consented", "created_at", "updated_at"),
    }


def test_new_user_is_pending_member():
    user = make_user()
    assert (user.role, user.status) == (User.Role.MEMBER, User.Status.PENDING)
    assert not user.is_staff
    assert not user.is_superuser
    assert user.check_password(PASSWORD)


def test_email_is_required():
    with pytest.raises(ValueError):
        make_user(email="  ")


def test_terms_agreement_is_required():
    with pytest.raises(IntegrityError):
        make_user(terms_agreed_at=None)


def test_email_is_unique_ignoring_case():
    make_user(email="Member@Example.com")
    with pytest.raises(IntegrityError):
        make_user(email="member@example.com")


def test_login_ignores_email_case():
    user = make_user(email="Member@Example.com")
    assert authenticate(username="MEMBER@example.com", password=PASSWORD) == user


def test_superuser_is_approved_root_without_classroom():
    root = User.objects.create_superuser("root@example.com", PASSWORD, name="루트")
    assert (root.role, root.status) == (User.Role.ROOT, User.Status.APPROVED)
    assert root.is_staff
    assert root.is_superuser
    assert root.classroom is None
    assert root.terms_agreed_at is not None


def test_classroom_with_users_cannot_be_deleted():
    classroom = Classroom.objects.get()
    make_user(classroom=classroom)
    with pytest.raises(RestrictedError):
        classroom.delete()


def test_deleting_reviewer_keeps_reviewed_user():
    reviewer = make_user(email="leader@example.com", role=User.Role.LEADER)
    user = make_user(reviewed_by=reviewer)
    reviewer.delete()
    user.refresh_from_db()
    assert user.reviewed_by is None


@pytest.fixture
def root_client(client):
    """루트 관리자로 로그인한 테스트 클라이언트."""
    client.force_login(User.objects.create_superuser("root@example.com", PASSWORD, name="루트"))
    return client


def add_user_from_admin(client, email):
    """admin 사용자 추가 폼을 제출한다."""
    return client.post(
        reverse("admin:accounts_user_add"),
        {
            "email": email,
            "usable_password": "true",
            "password1": PASSWORD,
            "password2": PASSWORD,
            "name": "추가",
            "role": "member",
            "status": "approved",
            "terms_agreed_at_0": "2026-11-30",
            "terms_agreed_at_1": "12:00:00",
        },
    )


def test_admin_can_add_and_open_user(root_client):
    assert add_user_from_admin(root_client, "New@Example.com").status_code == 302
    user = User.objects.get(email="new@example.com")
    change_url = reverse("admin:accounts_user_change", args=[user.pk])
    assert root_client.get(change_url).status_code == 200
    assert root_client.get(reverse("admin:accounts_user_changelist")).status_code == 200


def test_admin_rejects_duplicate_email_with_different_case(root_client):
    make_user(email="new@example.com")
    assert add_user_from_admin(root_client, "NEW@example.com").status_code == 200
    assert User.objects.filter(email="new@example.com").count() == 1
