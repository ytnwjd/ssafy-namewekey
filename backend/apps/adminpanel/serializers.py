"""관리자 화면 serializer."""

from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.serializers import ClassBriefSerializer


class SignupRequestSerializer(serializers.ModelSerializer):
    """가입 승인 대기 목록의 한 줄."""

    class Meta:
        model = User
        fields = ["id", "name", "email", "is_demo_consented", "created_at"]

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다. 반이 없으면 null."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields


class SignupDecisionRequestSerializer(serializers.Serializer):
    """가입 승인 · 거절 요청."""

    APPROVE = "approve"
    REJECT = "reject"

    decision = serializers.ChoiceField(choices=[APPROVE, REJECT])
    rejected_reason = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default="", help_text="거절 시 필수"
    )

    def validate(self, attrs):
        """거절이면 사유가 있어야 하고, 승인이면 사유를 저장하지 않는다."""
        if attrs["decision"] == self.APPROVE:
            attrs["rejected_reason"] = ""
        elif not attrs["rejected_reason"]:
            raise serializers.ValidationError({"rejected_reason": ["거절 사유를 입력해 주세요."]})
        return attrs


class SignupDecisionResponseSerializer(serializers.ModelSerializer):
    """가입 승인 · 거절 결과."""

    class Meta:
        model = User
        fields = ["id", "status", "reviewed_at"]
