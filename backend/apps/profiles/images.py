"""프로필 사진 저장 · 삭제 · 주소 변환.

DB(user.profile_image)에는 저장 경로(profiles/uuid.webp)만 두고,
응답에는 <img>에 바로 넣을 수 있는 API 주소로 바꿔 내려준다.
nginx가 /media/를 막고 있어 사진은 GET /api/v1/profile-images/{파일 이름}으로만 보여 준다.
"""

import re
from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from PIL import Image, ImageOps
from rest_framework import serializers

MAX_IMAGE_BYTES = 5 * 1024 * 1024
# 작은 파일로 거대한 이미지를 만드는 압축 폭탄을 막는다 (Pillow 기본 경고 기준보다 작게)
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_SIZE = 256
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}

STORAGE_DIR = "profiles"
URL_PREFIX = "/api/v1/profile-images/"
# uuid4().hex + .webp. 이 모양이 아닌 이름은 경로 조작으로 보고 404
FILE_NAME_PATTERN = re.compile(r"[0-9a-f]{32}\.webp")

IMAGE_ERRORS = (OSError, SyntaxError, ValueError, Image.DecompressionBombError)


def profile_image_url(path):
    """저장 경로를 화면용 주소로 바꾼다. 사진이 없으면 빈 문자열."""
    if not path:
        return ""

    return f"{URL_PREFIX}{path.rsplit('/', 1)[-1]}"


class ProfileImageField(serializers.CharField):
    """user.profile_image를 화면용 주소로 내려주는 읽기 전용 필드."""

    def __init__(self, **kwargs):
        kwargs.setdefault("read_only", True)
        kwargs.setdefault("help_text", "프로필 사진 주소. 없으면 빈 문자열")
        super().__init__(**kwargs)

    def to_representation(self, value):
        return profile_image_url(value)


def make_profile_image(file):
    """올린 이미지를 검사하고 256px 정사각 WebP 바이트로 만든다. 맞지 않으면 400."""
    if file.size > MAX_IMAGE_BYTES:
        raise serializers.ValidationError("프로필 사진은 5MB 이하만 올릴 수 있어요.")

    try:
        with Image.open(file) as image:
            if image.format not in ALLOWED_FORMATS:
                raise serializers.ValidationError("PNG · JPG · WebP 이미지만 올릴 수 있어요.")
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise serializers.ValidationError("이미지 크기가 너무 커요.")

            # 휴대폰 사진의 회전 정보를 적용한 뒤 가운데를 정사각으로 잘라 줄인다
            image = ImageOps.exif_transpose(image)
            image = ImageOps.fit(
                image.convert("RGBA"), (IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.LANCZOS
            )
            output = BytesIO()
            # 새로 저장하면 EXIF(촬영 위치 등)는 따라오지 않는다
            image.save(output, "WEBP", quality=85)
    except IMAGE_ERRORS as error:
        raise serializers.ValidationError("이미지를 읽을 수 없어요.") from error

    return output.getvalue()


def save_profile_image(content):
    """겹치지 않는 이름으로 저장하고 저장 경로를 돌려준다."""
    return default_storage.save(f"{STORAGE_DIR}/{uuid4().hex}.webp", ContentFile(content))


def delete_profile_image(path):
    """옛 사진 파일을 지운다. 없으면 그냥 넘어간다."""
    if path:
        default_storage.delete(path)


def delete_profile_image_on_commit(path):
    """DB 저장이 끝난 뒤 파일을 지운다.

    robust=True라 파일 삭제가 실패해도 이미 끝난 요청을 실패로 만들지 않는다.
    실패는 Django가 로그로 남긴다.
    지우지 못한 파일은 고아로 남으며, 정리 정책은 따로 정한다.
    """
    if path:
        transaction.on_commit(lambda: delete_profile_image(path), robust=True)


def open_profile_image(name):
    """파일 이름으로 사진을 연다. 모양이 틀리거나 없으면 None."""
    if not FILE_NAME_PATTERN.fullmatch(name):
        return None

    try:
        return default_storage.open(f"{STORAGE_DIR}/{name}", "rb")
    except FileNotFoundError:
        return None
