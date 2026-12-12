"""메인 화면 serializer."""

from rest_framework import serializers

from apps.accounts.serializers import ClassBriefSerializer
from apps.main.models import Notice


class NoticeSerializer(serializers.ModelSerializer):
    """사용자에게 보여 줄 공지. class가 null이면 모든 반 공지."""

    class Meta:
        model = Notice
        fields = ["id", "title", "body", "is_pinned", "created_at", "updated_at"]

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields
