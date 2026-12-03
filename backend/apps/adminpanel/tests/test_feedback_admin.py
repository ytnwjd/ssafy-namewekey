"""피드백 관리 API 테스트 (목록 · 상태 변경 · 스크린샷)."""

from datetime import timedelta

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.feedback.models import Feedback

pytestmark = pytest.mark.django_db

LIST = "/api/v1/admin/feedback/"
PNG = b"\x89PNG\r\n\x1a\nfake"


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    """스크린샷 파일이 실제 media 폴더에 남지 않게 임시 폴더를 쓴다."""
    settings.MEDIA_ROOT = tmp_path

    return tmp_path


@pytest.fixture
def classes():
    """테스트 전용 반 두 개."""
    return [
        Classroom.objects.create(
            name=f"테스트 99기 서울 {number}반", cohort=99, region="서울", class_number=number
        )
        for number in (1, 2)
    ]


@pytest.fixture
def root():
    """승인된 루트 관리자."""
    return make_user("root", role=User.Role.ROOT)


def make_user(name, **kwargs):
    """필수 값을 채운 사용자를 만든다. 이름으로 이메일을 정한다."""
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(f"{name}@example.com", "wekey-test-1234", name=name, **kwargs)


def make_feedback(minutes_ago=0, **kwargs):
    """필수 값을 채운 피드백을 만든다. 보낸 시각을 앞당길 수 있다."""
    kwargs.setdefault("category", Feedback.Category.BUG)
    kwargs.setdefault("content", "버튼이 안 눌려요.")
    feedback = Feedback.objects.create(**kwargs)
    if minutes_ago:
        created_at = timezone.now() - timedelta(minutes=minutes_ago)
        Feedback.objects.filter(pk=feedback.pk).update(created_at=created_at)
        feedback.refresh_from_db()
    return feedback


def client_for(user):
    """access 토큰을 붙인 클라이언트를 만든다."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def ids(response):
    """목록 응답의 피드백 id."""
    return [row["id"] for row in response.json()["data"]["results"]]


def save_screenshot(name="feedback/2026/12/screen.png", content=PNG):
    """스크린샷 파일을 저장하고 경로를 돌려준다."""
    return default_storage.save(name, ContentFile(content))


# 목록


def test_list_newest_first_with_sender_and_class(root, classes):
    sender = make_user("sender", classroom=classes[0])
    old = make_feedback(minutes_ago=30, user=sender, classroom=classes[0])
    new = make_feedback(user=sender, classroom=classes[0], screenshot="feedback/a.png")

    response = client_for(root).get(LIST)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["count"] == 2
    assert ids(response) == [new.pk, old.pk]
    row = data["results"][0]
    assert set(row) == {
        "id",
        "category",
        "page_path",
        "content",
        "has_screenshot",
        "status",
        "admin_memo",
        "user",
        "class",
        "handled_by",
        "created_at",
        "updated_at",
    }
    assert row["user"] == {"id": sender.pk, "name": "sender"}
    assert row["class"] == {"id": classes[0].pk, "name": "테스트 99기 서울 1반"}
    assert row["has_screenshot"] is True
    assert row["handled_by"] is None
    assert data["results"][1]["has_screenshot"] is False


def test_list_shows_null_for_deleted_sender_and_root_sender(root):
    make_feedback(category=Feedback.Category.IDEA)

    row = client_for(root).get(LIST).json()["data"]["results"][0]

    assert row["user"] is None
    assert row["class"] is None


@pytest.mark.parametrize("status", ["new", "checked", "done"])
def test_filter_by_status(root, status):
    expected = {value: make_feedback(status=value).pk for value in ("new", "checked", "done")}

    response = client_for(root).get(LIST, {"status": status})

    assert ids(response) == [expected[status]]


def test_unknown_status_rejected(root):
    response = client_for(root).get(LIST, {"status": "deleted"})

    assert response.status_code == 400
    assert set(response.json()["details"]) == {"status"}


def test_filter_by_class(root, classes):
    mine = make_feedback(classroom=classes[0])
    make_feedback(classroom=classes[1])
    make_feedback()

    response = client_for(root).get(LIST, {"class_id": classes[0].pk})

    assert ids(response) == [mine.pk]


def test_filter_by_status_and_class(root, classes):
    target = make_feedback(classroom=classes[0], status=Feedback.Status.DONE)
    make_feedback(classroom=classes[0])
    make_feedback(classroom=classes[1], status=Feedback.Status.DONE)

    response = client_for(root).get(LIST, {"status": "done", "class_id": classes[0].pk})

    assert ids(response) == [target.pk]


def test_list_is_paginated(root):
    for _ in range(21):
        make_feedback()

    data = client_for(root).get(LIST).json()["data"]

    assert data["count"] == 21
    assert len(data["results"]) == 20
    assert data["next"] == f"{LIST}?page=2"


# 상태 변경


def test_root_changes_status_and_memo(root):
    feedback = make_feedback()

    response = client_for(root).patch(
        f"{LIST}{feedback.pk}/", {"status": "done", "admin_memo": "  12/4 배포에 반영  "}
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "done"
    assert data["admin_memo"] == "12/4 배포에 반영"
    assert data["handled_by"] == {"id": root.pk, "name": "root"}
    feedback.refresh_from_db()
    assert (feedback.status, feedback.admin_memo, feedback.handled_by) == (
        "done",
        "12/4 배포에 반영",
        root,
    )


def test_only_sent_fields_change(root):
    feedback = make_feedback(status=Feedback.Status.CHECKED, admin_memo="원인 확인 중")

    client_for(root).patch(f"{LIST}{feedback.pk}/", {"admin_memo": ""})

    feedback.refresh_from_db()
    assert feedback.status == Feedback.Status.CHECKED
    assert feedback.admin_memo == ""


def test_status_can_go_back_and_last_admin_is_kept(root):
    other_root = make_user("root2", role=User.Role.ROOT)
    feedback = make_feedback(status=Feedback.Status.DONE, handled_by=root)

    response = client_for(other_root).patch(f"{LIST}{feedback.pk}/", {"status": "new"})

    assert response.status_code == 200
    feedback.refresh_from_db()
    assert feedback.status == Feedback.Status.NEW
    assert feedback.handled_by == other_root


def test_content_and_sender_cannot_be_changed(root):
    sender = make_user("sender")
    feedback = make_feedback(user=sender)

    client_for(root).patch(
        f"{LIST}{feedback.pk}/", {"content": "바뀐 내용", "user": root.pk, "status": "checked"}
    )

    feedback.refresh_from_db()
    assert feedback.content == "버튼이 안 눌려요."
    assert feedback.user == sender


@pytest.mark.parametrize(
    "data",
    [{}, {"status": "deleted"}, {"status": ""}, {"admin_memo": "가" * 501}, {"content": "x"}],
    ids=["empty", "unknown-status", "blank-status", "long-memo", "only-unknown-field"],
)
def test_invalid_update_rejected(root, data):
    feedback = make_feedback()

    response = client_for(root).patch(f"{LIST}{feedback.pk}/", data)

    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"
    feedback.refresh_from_db()
    assert feedback.handled_by is None


def test_update_missing_feedback(root):
    response = client_for(root).patch(f"{LIST}999999/", {"status": "done"})

    assert response.status_code == 404


@pytest.mark.parametrize("method", ["get", "put", "delete", "post"])
def test_update_url_only_allows_patch(root, method):
    feedback = make_feedback()

    response = getattr(client_for(root), method)(f"{LIST}{feedback.pk}/")

    assert response.status_code == 405


# 스크린샷


@pytest.mark.parametrize(
    ("name", "content_type"),
    [
        ("feedback/2026/12/a.png", "image/png"),
        ("feedback/2026/12/a.jpg", "image/jpeg"),
        ("feedback/2026/12/a.webp", "image/webp"),
    ],
)
def test_root_downloads_screenshot(root, name, content_type):
    feedback = make_feedback(screenshot=save_screenshot(name))

    response = client_for(root).get(f"{LIST}{feedback.pk}/screenshot/")

    assert response.status_code == 200
    assert response["Content-Type"] == content_type
    assert response["Cache-Control"] == "private, no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert b"".join(response.streaming_content) == PNG


@pytest.mark.parametrize(
    "screenshot",
    ["", "feedback/2026/12/missing.png", "../secret.png", "feedback/2026/12/a.gif"],
    ids=["none", "missing-file", "outside-folder", "unknown-type"],
)
def test_screenshot_not_found(root, screenshot):
    if screenshot.endswith(".gif"):
        save_screenshot(screenshot)
    feedback = make_feedback(screenshot=screenshot)

    response = client_for(root).get(f"{LIST}{feedback.pk}/screenshot/")

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_screenshot_of_missing_feedback(root):
    response = client_for(root).get(f"{LIST}999999/screenshot/")

    assert response.status_code == 404


# 권한


def requests_for(feedback):
    """권한을 확인할 요청 세 가지 (목록, 상태 변경, 스크린샷)."""
    return [
        ("get", LIST, None),
        ("patch", f"{LIST}{feedback.pk}/", {"status": "done"}),
        ("get", f"{LIST}{feedback.pk}/screenshot/", None),
    ]


@pytest.mark.parametrize("index", [0, 1, 2], ids=["list", "update", "screenshot"])
def test_anonymous_gets_401(index):
    feedback = make_feedback(screenshot=save_screenshot())
    method, url, data = requests_for(feedback)[index]

    response = getattr(APIClient(), method)(url, data)

    assert response.status_code == 401


@pytest.mark.parametrize("index", [0, 1, 2], ids=["list", "update", "screenshot"])
@pytest.mark.parametrize("role", [User.Role.LEADER, User.Role.MEMBER])
def test_non_root_gets_403(classes, index, role):
    user = make_user("user", role=role, classroom=classes[0])
    feedback = make_feedback(classroom=classes[0], screenshot=save_screenshot())
    method, url, data = requests_for(feedback)[index]

    response = getattr(client_for(user), method)(url, data)

    assert response.status_code == 403
    assert response.json()["code"] == "PERMISSION_DENIED"
    feedback.refresh_from_db()
    assert feedback.status == Feedback.Status.NEW


def test_unapproved_root_gets_403():
    pending_root = make_user("root", role=User.Role.ROOT, status=User.Status.PENDING)

    response = client_for(pending_root).get(LIST)

    assert response.status_code == 403
    assert response.json()["code"] == "ACCOUNT_NOT_APPROVED"


# 문서


def test_openapi_documents_feedback_admin():
    schema = SchemaGenerator().get_schema(request=None, public=True)

    paths = schema["paths"]

    params = {param["name"] for param in paths[LIST]["get"]["parameters"]}
    assert {"status", "class_id", "page", "page_size"} <= params
    assert set(paths[f"{LIST}{{id}}/"]) == {"patch"}
    screenshot = paths[f"{LIST}{{id}}/screenshot/"]["get"]["responses"]["200"]["content"]
    assert set(screenshot) == {"image/*"}
