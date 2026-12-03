"""피드백 모델의 PostgreSQL 스키마와 저장 규칙."""

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.models import BigAutoField, RestrictedError
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.feedback.models import Feedback

pytestmark = pytest.mark.django_db

COLUMNS = (
    "id user_id class_id category page_path content screenshot status admin_memo "
    "handled_by_id created_at updated_at"
)


def make_user(email="feedback@example.com", **kwargs):
    """필수 값을 채운 사용자를 만든다."""
    kwargs.setdefault("name", "테스트")
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(email, "wekey-test-1234", **kwargs)


def make_feedback(**kwargs):
    """필수 값을 채운 피드백을 만든다."""
    kwargs.setdefault("category", Feedback.Category.BUG)
    kwargs.setdefault("content", "버튼이 안 눌려요.")
    return Feedback.objects.create(**kwargs)


@pytest.fixture
def classroom():
    """시드 반에 기대지 않도록 테스트 전용 반을 만든다."""
    return Classroom.objects.create(
        name="테스트 99기 서울 1반", cohort=99, region="서울", class_number=1
    )


def test_postgresql_schema():
    assert Feedback._meta.db_table == "feedback"
    assert isinstance(Feedback._meta.pk, BigAutoField)
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name, udt_name, is_nullable, is_identity
            FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = 'feedback'
            """
        )
        actual = {name: (udt, nullable, identity) for name, udt, nullable, identity in cursor}
        constraints = connection.introspection.get_constraints(cursor, "feedback")
    assert set(actual) == set(COLUMNS.split())
    assert actual["id"] == ("int8", "NO", "YES")
    assert actual["content"][0] == "text"
    assert actual["created_at"][0] == actual["updated_at"][0] == "timestamptz"
    nullable = {name for name, (_, is_nullable, _) in actual.items() if is_nullable == "YES"}
    assert nullable == {"user_id", "class_id", "handled_by_id"}
    index = constraints["ix_feedback_status_created"]
    assert index["index"] and index["columns"] == ["status", "created_at"]
    assert constraints["ck_feedback_category"]["check"]
    assert constraints["ck_feedback_status"]["check"]


def test_defaults(classroom):
    user = make_user(classroom=classroom)
    feedback = make_feedback(user=user, classroom=classroom)
    feedback.refresh_from_db()
    assert feedback.status == Feedback.Status.NEW
    assert feedback.page_path == feedback.screenshot == feedback.admin_memo == ""
    assert feedback.handled_by is None
    assert timezone.is_aware(feedback.created_at)
    previous = feedback.updated_at
    feedback.status = Feedback.Status.CHECKED
    feedback.save()
    feedback.refresh_from_db()
    assert feedback.updated_at > previous


def test_anonymous_and_root_feedback_allowed():
    feedback = make_feedback(category=Feedback.Category.IDEA, page_path="/wiki/12")
    feedback.refresh_from_db()
    assert feedback.user is None
    assert feedback.classroom is None
    assert feedback.page_path == "/wiki/12"


@pytest.mark.parametrize(
    "field", ["category", "page_path", "content", "screenshot", "status", "admin_memo"]
)
def test_required_fields_reject_null(field):
    feedback = make_feedback()
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        Feedback.objects.filter(pk=feedback.pk).update(**{field: None})
    assert error.value.__cause__.diag.column_name == field


@pytest.mark.parametrize(("field", "value"), [("category", "spam"), ("status", "deleted")])
def test_unknown_choice_rejected_by_db(field, value):
    feedback = make_feedback()
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        Feedback.objects.filter(pk=feedback.pk).update(**{field: value})
    assert error.value.__cause__.diag.constraint_name == f"ck_feedback_{field}"


def test_choices():
    assert Feedback.Category.values == ["bug", "inconvenience", "idea"]
    assert Feedback.Status.values == ["new", "checked", "done"]


def test_deleting_users_keeps_feedback(classroom):
    sender = make_user(classroom=classroom)
    admin = make_user("root@example.com", role=User.Role.ROOT)
    feedback = make_feedback(user=sender, classroom=classroom, handled_by=admin)
    sender.delete()
    admin.delete()
    feedback.refresh_from_db()
    assert feedback.user is None
    assert feedback.handled_by is None
    assert feedback.classroom == classroom


def test_classroom_with_feedback_cannot_be_deleted(classroom):
    make_feedback(classroom=classroom)
    with pytest.raises(RestrictedError):
        classroom.delete()


def test_str():
    feedback = make_feedback(category=Feedback.Category.INCONVENIENCE, content="가" * 40)
    assert str(feedback) == f"[불편] {'가' * 30}"
