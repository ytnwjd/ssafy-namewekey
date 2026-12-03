"""피드백 보내기 API 테스트."""

from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.feedback.models import Feedback
from apps.feedback.serializers import MAX_CONTENT_LENGTH, MAX_SCREENSHOT_BYTES

pytestmark = pytest.mark.django_db

URL = "/api/v1/feedback/"
VALID = {"category": "bug", "content": "버튼이 안 눌려요.", "page_path": "/wiki/12"}


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    """업로드 파일이 실제 media 폴더에 남지 않게 임시 폴더를 쓴다."""
    settings.MEDIA_ROOT = tmp_path

    return tmp_path


@pytest.fixture
def classroom():
    """시드 반에 기대지 않도록 테스트 전용 반을 만든다."""
    return Classroom.objects.create(
        name="테스트 99기 서울 1반", cohort=99, region="서울", class_number=1
    )


def make_user(name="sender", **kwargs):
    """필수 값을 채운 사용자를 만든다. 기본은 승인된 사용자."""
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(f"{name}@example.com", "wekey-test-1234", name=name, **kwargs)


def client_for(user):
    """access 토큰을 붙인 클라이언트를 만든다."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def image_file(image_format="PNG", name="screen.png"):
    """작은 이미지 파일을 만든다."""
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "white").save(buffer, format=image_format)
    return SimpleUploadedFile(name, buffer.getvalue())


def send_screenshot(upload):
    """승인된 사용자가 스크린샷을 붙여 피드백을 보낸다."""
    data = {**VALID, "screenshot": upload}
    return client_for(make_user()).post(URL, data, format="multipart")


def stored_files(root):
    """media 폴더에 저장된 파일 경로 목록."""
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def test_approved_user_sends_feedback(classroom):
    user = make_user(classroom=classroom)

    response = client_for(user).post(URL, VALID)

    assert response.status_code == 201
    body = response.json()
    assert body["code"] == "SUCCESS"
    data = body["data"]
    assert set(data) == {"id", "category", "page_path", "content", "status", "created_at"}
    assert data["status"] == "new"
    feedback = Feedback.objects.get(pk=data["id"])
    assert feedback.user == user
    assert feedback.classroom == classroom
    assert (feedback.category, feedback.content, feedback.page_path) == (
        "bug",
        "버튼이 안 눌려요.",
        "/wiki/12",
    )
    assert feedback.screenshot == ""


def test_root_without_classroom_sends_feedback():
    root = make_user("root", role=User.Role.ROOT)

    response = client_for(root).post(URL, {"category": "idea", "content": "제안이에요."})

    assert response.status_code == 201
    feedback = Feedback.objects.get()
    assert feedback.classroom is None
    assert feedback.page_path == ""


def test_server_decides_sender_and_status(classroom):
    sender = make_user(classroom=classroom)
    other = make_user("other")
    data = {**VALID, "user": other.pk, "classroom": None, "status": "done", "handled_by": other.pk}

    response = client_for(sender).post(URL, data)

    assert response.status_code == 201
    feedback = Feedback.objects.get()
    assert (feedback.user, feedback.classroom) == (sender, classroom)
    assert feedback.status == Feedback.Status.NEW
    assert feedback.handled_by is None


@pytest.mark.parametrize(
    ("image_format", "extension"), [("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp")]
)
def test_screenshot_saved_with_real_format(media_root, image_format, extension):
    # 파일 이름의 확장자가 달라도 실제 형식으로 저장한다
    upload = image_file(image_format, name="screen.gif")

    response = send_screenshot(upload)

    assert response.status_code == 201
    assert "screenshot" not in response.json()["data"]
    path = Feedback.objects.get().screenshot
    assert path.startswith(f"feedback/{timezone.localdate():%Y/%m}/")
    assert path.endswith(f".{extension}")
    assert stored_files(media_root) == [path]


@pytest.mark.parametrize(
    "upload",
    [
        SimpleUploadedFile("screen.png", b"not an image"),
        SimpleUploadedFile("screen.png", b"\x89PNG\r\n\x1a\nbroken"),
        image_file("GIF", name="screen.gif"),
        image_file("BMP", name="screen.png"),
    ],
    ids=["text", "broken-png", "gif", "bmp-named-png"],
)
def test_screenshot_must_be_png_jpg_or_webp(media_root, upload):
    response = send_screenshot(upload)

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"]["screenshot"] == ["PNG · JPG · WebP 이미지만 올릴 수 있어요."]
    assert not Feedback.objects.exists()
    assert stored_files(media_root) == []


def test_screenshot_over_5mb_rejected(media_root):
    # 진짜 PNG 뒤에 빈 바이트를 붙여 5MB를 1바이트 넘긴다
    png = image_file().read()
    padding = b"\0" * (MAX_SCREENSHOT_BYTES + 1 - len(png))
    upload = SimpleUploadedFile("screen.png", png + padding)

    response = send_screenshot(upload)

    assert response.status_code == 400
    assert response.json()["details"]["screenshot"] == ["스크린샷은 5MB 이하만 올릴 수 있어요."]
    assert stored_files(media_root) == []


def test_screenshot_removed_when_saving_feedback_fails(media_root, monkeypatch):
    def fail(*args, **kwargs):
        """DB 저장이 실패한 상황."""
        raise RuntimeError("db down")

    monkeypatch.setattr(Feedback.objects, "create", fail)
    client = client_for(make_user())
    client.raise_request_exception = False

    response = client.post(URL, {**VALID, "screenshot": image_file()}, format="multipart")

    assert response.status_code == 500
    assert stored_files(media_root) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("category", "spam"),
        ("category", ""),
        ("content", ""),
        ("content", "   "),
        ("content", "가" * (MAX_CONTENT_LENGTH + 1)),
        ("page_path", "wiki/12"),
        ("page_path", "/" + "a" * 200),
    ],
)
def test_invalid_fields_rejected(field, value):
    response = client_for(make_user()).post(URL, {**VALID, field: value})

    assert response.status_code == 400
    assert set(response.json()["details"]) == {field}
    assert not Feedback.objects.exists()


@pytest.mark.parametrize("field", ["category", "content"])
def test_required_fields(field):
    data = {key: value for key, value in VALID.items() if key != field}

    response = client_for(make_user()).post(URL, data)

    assert response.status_code == 400
    assert set(response.json()["details"]) == {field}


def test_content_is_trimmed_and_can_be_max_length():
    content = "가" * MAX_CONTENT_LENGTH

    response = client_for(make_user()).post(URL, {**VALID, "content": f"  {content}\n"})

    assert response.status_code == 201
    assert Feedback.objects.get().content == content


def test_anonymous_cannot_send():
    response = APIClient().post(URL, VALID)

    assert response.status_code == 401
    assert response.json()["code"] == "TOKEN_INVALID"
    assert not Feedback.objects.exists()


@pytest.mark.parametrize("status", [User.Status.PENDING, User.Status.REJECTED])
def test_unapproved_user_cannot_send(status):
    response = client_for(make_user(status=status)).post(URL, VALID)

    assert response.status_code == 403
    assert response.json()["code"] == "ACCOUNT_NOT_APPROVED"
    assert not Feedback.objects.exists()


def test_eleventh_feedback_in_an_hour_is_throttled():
    sender = make_user()
    client = client_for(sender)
    statuses = [client.post(URL, VALID).status_code for _ in range(10)]

    response = client.post(URL, VALID)

    assert statuses == [201] * 10
    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "TOO_MANY_REQUESTS"
    assert 0 < body["details"]["retry_after"] <= 3600
    assert Feedback.objects.count() == 10
    # 제한은 사용자마다 따로 센다
    assert client_for(make_user("other")).post(URL, VALID).status_code == 201


@pytest.mark.parametrize("method", ["get", "put", "patch", "delete"])
def test_only_post_allowed(method):
    response = getattr(client_for(make_user()), method)(URL)

    assert response.status_code == 405


def test_openapi_documents_multipart_request():
    schema = SchemaGenerator().get_schema(request=None, public=True)

    operation = schema["paths"][URL]["post"]

    content = operation["requestBody"]["content"]
    assert {"multipart/form-data", "application/json"} <= set(content)
    assert "201" in operation["responses"]
