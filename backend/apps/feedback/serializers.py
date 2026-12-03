"""피드백 API serializer."""

from dataclasses import dataclass
from uuid import uuid4

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework import serializers

from apps.feedback.models import Feedback

MAX_CONTENT_LENGTH = 2000
MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024

# Pillow가 읽은 실제 형식 → 저장할 확장자. 파일 이름의 확장자는 믿지 않는다
SCREENSHOT_EXTENSIONS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}

# 이미지가 아니거나 깨졌을 때 Pillow가 내는 예외
IMAGE_ERRORS = (OSError, SyntaxError, ValueError, Image.DecompressionBombError)


@dataclass
class Screenshot:
    """검사를 통과한 스크린샷과 저장할 확장자."""

    file: UploadedFile
    extension: str


def save_screenshot(screenshot):
    """스크린샷을 media/feedback/연/월/ 아래에 겹치지 않는 이름으로 저장하고 경로를 돌려준다."""
    name = f"feedback/{timezone.localdate():%Y/%m}/{uuid4().hex}.{screenshot.extension}"

    return default_storage.save(name, screenshot.file)


class FeedbackCreateSerializer(serializers.ModelSerializer):
    """피드백 보내기 요청과 응답. 보낸 사람 · 반은 view가 로그인 정보로 채운다."""

    content = serializers.CharField(max_length=MAX_CONTENT_LENGTH)
    page_path = serializers.CharField(
        max_length=200, required=False, default="", help_text="보낸 화면 경로. 예: /wiki/12"
    )
    screenshot = serializers.FileField(
        required=False, write_only=True, help_text="PNG · JPG · WebP, 5MB 이하"
    )

    class Meta:
        model = Feedback
        fields = ["id", "category", "page_path", "content", "screenshot", "status", "created_at"]
        read_only_fields = ["id", "status", "created_at"]

    def validate_page_path(self, value):
        """화면 경로는 /로 시작해야 한다. 없으면 빈 문자열로 둔다."""
        if value and not value.startswith("/"):
            raise serializers.ValidationError("화면 경로는 /로 시작해야 해요.")

        return value

    def validate_screenshot(self, file):
        """용량과 실제 이미지 형식을 검사한다."""
        if file.size > MAX_SCREENSHOT_BYTES:
            raise serializers.ValidationError("스크린샷은 5MB 이하만 올릴 수 있어요.")

        try:
            with Image.open(file) as image:
                image_format = image.format
                image.verify()
        except IMAGE_ERRORS:
            image_format = None

        if image_format not in SCREENSHOT_EXTENSIONS:
            raise serializers.ValidationError("PNG · JPG · WebP 이미지만 올릴 수 있어요.")

        file.seek(0)

        return Screenshot(file, SCREENSHOT_EXTENSIONS[image_format])

    def create(self, validated_data):
        """스크린샷을 먼저 저장하고, 피드백 저장에 실패하면 파일도 지운다."""
        screenshot = validated_data.pop("screenshot", None)
        if screenshot is None:
            return super().create(validated_data)

        path = save_screenshot(screenshot)
        try:
            return super().create({**validated_data, "screenshot": path})
        except Exception:
            default_storage.delete(path)
            raise
