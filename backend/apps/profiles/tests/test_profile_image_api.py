"""프로필 사진 변경 · 삭제 · 조회 API."""

from io import BytesIO

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.chat.serializers import ChatSenderSerializer
from apps.posts.serializers import PostAuthorSerializer
from apps.profiles import images
from apps.wiki.services import create_personal_wiki

pytestmark = pytest.mark.django_db

URL = "/api/v1/users/me/profile-image/"


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    """사진 파일이 실제 media 폴더에 남지 않게 임시 폴더를 쓴다."""
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def classroom():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return classroom


def make_user(name, classroom=None, **kwargs):
    kwargs.setdefault("terms_agreed_at", timezone.now())
    kwargs.setdefault("status", User.Status.APPROVED)
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def user(classroom):
    return make_user("김싸피", classroom)


def image_file(fmt="PNG", size=(400, 300), name="photo.png", exif=None):
    buffer = BytesIO()
    kwargs = {"exif": exif} if exif else {}
    Image.new("RGB", size, "green").save(buffer, fmt, **kwargs)
    return SimpleUploadedFile(name, buffer.getvalue())


def upload(user, file):
    return client_for(user).put(URL, {"image": file}, format="multipart")


def stored_path(user):
    user.refresh_from_db()
    return user.profile_image


# 변경


@pytest.mark.parametrize(("fmt", "name"), [("PNG", "a.png"), ("JPEG", "a.jpg"), ("WEBP", "a.webp")])
def test_upload_makes_square_webp(user, fmt, name):
    res = upload(user, image_file(fmt, name=name))

    assert res.status_code == 200
    path = stored_path(user)
    assert path.startswith("profiles/") and path.endswith(".webp")
    # 응답은 <img>에 바로 넣는 주소
    assert res.json()["data"]["profile_image"] == f"/api/v1/profile-images/{path.split('/')[-1]}"
    with default_storage.open(path) as file, Image.open(file) as saved:
        assert saved.format == "WEBP"
        assert saved.size == (256, 256)


def test_exif_removed(user):
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make

    upload(user, image_file("JPEG", name="a.jpg", exif=exif.tobytes()))

    with default_storage.open(stored_path(user)) as file, Image.open(file) as saved:
        assert not saved.getexif()


def test_replace_deletes_old_file(user, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        upload(user, image_file())
    old = stored_path(user)

    with django_capture_on_commit_callbacks(execute=True):
        upload(user, image_file())
    new = stored_path(user)

    assert new != old
    assert default_storage.exists(new)
    assert not default_storage.exists(old)


def test_old_file_delete_failure_keeps_new_image(
    user, monkeypatch, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        upload(user, image_file())
    old = stored_path(user)

    def broken_delete(path):
        raise OSError("disk error")

    monkeypatch.setattr(images, "delete_profile_image", broken_delete)

    # DB는 이미 커밋됐으니 옛 파일을 못 지워도 요청은 성공하고 새 파일은 남는다
    with django_capture_on_commit_callbacks(execute=True):
        res = upload(user, image_file())
    new = stored_path(user)

    assert res.status_code == 200
    assert new != old
    assert default_storage.exists(new)
    assert APIClient().get(res.json()["data"]["profile_image"]).status_code == 200


@pytest.mark.parametrize(
    "file",
    [
        SimpleUploadedFile("a.png", b"not an image"),
        SimpleUploadedFile("a.txt", b"hello"),
    ],
)
def test_not_image_rejected(user, file):
    res = upload(user, file)

    assert res.status_code == 400
    assert res.json()["code"] == "VALIDATION_ERROR"
    assert stored_path(user) == ""


def test_gif_rejected(user):
    res = upload(user, image_file("GIF", name="a.gif"))

    assert res.status_code == 400
    assert stored_path(user) == ""


def test_too_large_rejected(user, monkeypatch):
    monkeypatch.setattr(images, "MAX_IMAGE_BYTES", 10)

    res = upload(user, image_file())

    assert res.status_code == 400
    assert "5MB" in str(res.json())


def test_too_many_pixels_rejected(user, monkeypatch):
    monkeypatch.setattr(images, "MAX_IMAGE_PIXELS", 100)

    assert upload(user, image_file()).status_code == 400


def test_missing_file(user):
    res = client_for(user).put(URL, {}, format="multipart")

    assert res.status_code == 400


def test_failed_save_leaves_no_file(user, monkeypatch, media_root):
    def broken_save(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(User, "save", broken_save)

    # 예외는 공통 핸들러가 500으로 바꾼다
    assert upload(user, image_file()).status_code == 500

    assert not list((media_root / "profiles").glob("*"))


# 삭제


def test_delete(user, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        upload(user, image_file())
    old = stored_path(user)

    with django_capture_on_commit_callbacks(execute=True):
        res = client_for(user).delete(URL)

    assert res.status_code == 200
    assert res.json()["data"]["profile_image"] == ""
    assert stored_path(user) == ""
    assert not default_storage.exists(old)


def test_delete_without_image(user):
    assert client_for(user).delete(URL).status_code == 200


# 권한


def test_unapproved_forbidden(classroom):
    pending = make_user("대기", classroom, status=User.Status.PENDING)

    assert upload(pending, image_file()).status_code == 403
    assert client_for(pending).delete(URL).status_code == 403


# 조회


def test_get_image_without_login(user):
    url = upload(user, image_file()).json()["data"]["profile_image"]

    res = APIClient().get(url)

    assert res.status_code == 200
    assert res["Content-Type"] == "image/webp"
    assert "immutable" in res["Cache-Control"]
    assert b"".join(res.streaming_content)[:4] == b"RIFF"


@pytest.mark.parametrize(
    "name", ["0" * 32 + ".webp", "x" * 32 + ".webp", "abc.webp", "0" * 32 + ".png"]
)
def test_get_unknown_image_404(name):
    assert APIClient().get(f"/api/v1/profile-images/{name}").status_code == 404


# 다른 응답의 주소


def test_other_responses_use_url(user):
    url = upload(user, image_file()).json()["data"]["profile_image"]
    document = create_personal_wiki(user)
    client = client_for(user)

    assert client.get("/api/v1/users/me/").json()["data"]["profile_image"] == url
    assert client.get("/api/v1/users/me/profile/").json()["data"]["profile_image"] == url
    wiki = client.get(f"/api/v1/wiki-documents/{document.pk}/").json()["data"]
    assert wiki["owner"]["profile_image"] == url


def test_chat_and_post_authors_use_url(user):
    url = upload(user, image_file()).json()["data"]["profile_image"]
    user.refresh_from_db()

    assert ChatSenderSerializer(user).data["profile_image"] == url
    assert PostAuthorSerializer(user).data["profile_image"] == url


def test_empty_image_stays_empty(user):
    assert client_for(user).get("/api/v1/users/me/").json()["data"]["profile_image"] == ""


# 계정 삭제


@pytest.mark.parametrize("how", ["instance", "queryset"])
def test_deleting_user_deletes_image(user, how, django_capture_on_commit_callbacks):
    url = upload(user, image_file()).json()["data"]["profile_image"]
    path = stored_path(user)

    with django_capture_on_commit_callbacks(execute=True):
        if how == "instance":
            user.delete()
        else:
            User.objects.filter(pk=user.pk).delete()

    assert not default_storage.exists(path)
    assert APIClient().get(url).status_code == 404


def test_deleting_user_deletes_latest_image(user, django_capture_on_commit_callbacks):
    stale = User.objects.get(pk=user.pk)
    upload(user, image_file())
    path = stored_path(user)

    # 미리 읽어 둔 객체로 지워도 DB의 최신 경로를 지운다
    with django_capture_on_commit_callbacks(execute=True):
        stale.delete()

    assert not default_storage.exists(path)


def test_deleting_user_keeps_file_when_rolled_back(user, django_capture_on_commit_callbacks):
    upload(user, image_file())
    path = stored_path(user)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        try:
            with transaction.atomic():
                User.objects.filter(pk=user.pk).delete()
                raise RuntimeError("rollback")
        except RuntimeError:
            pass

    assert callbacks == []
    assert default_storage.exists(path)
