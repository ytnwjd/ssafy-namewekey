"""관리자 화면 serializer."""

from rest_framework import serializers

from apps.accounts.models import Classroom, User
from apps.accounts.serializers import ClassBriefSerializer
from apps.common.banned_words import normalize_word
from apps.common.models import BannedWord
from apps.feedback.models import Feedback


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


class UserBriefSerializer(serializers.ModelSerializer):
    """피드백을 보낸 사람 · 확인한 관리자. 탈퇴했으면 null."""

    class Meta:
        model = User
        fields = ["id", "name"]


class FeedbackAdminSerializer(serializers.ModelSerializer):
    """피드백 관리 목록의 한 줄. 상태 변경 응답도 같은 모양이다."""

    user = UserBriefSerializer(read_only=True, allow_null=True)
    handled_by = UserBriefSerializer(read_only=True, allow_null=True)
    has_screenshot = serializers.SerializerMethodField()

    class Meta:
        model = Feedback
        fields = [
            "id",
            "category",
            "page_path",
            "content",
            "has_screenshot",
            "status",
            "admin_memo",
            "user",
            "handled_by",
            "created_at",
            "updated_at",
        ]

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다. 반이 없으면 null."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields

    def get_has_screenshot(self, feedback) -> bool:
        """스크린샷 파일이 있는지. 파일은 스크린샷 API로 받는다."""
        return bool(feedback.screenshot)


class FeedbackUpdateSerializer(serializers.ModelSerializer):
    """피드백 처리 상태 · 메모 변경. 보낸 값만 바꾼다."""

    class Meta:
        model = Feedback
        fields = ["status", "admin_memo"]
        extra_kwargs = {"status": {"required": False}, "admin_memo": {"required": False}}

    def validate(self, attrs):
        """바꿀 값이 하나도 없으면 400."""
        if not attrs:
            raise serializers.ValidationError("바꿀 상태나 메모를 보내 주세요.")
        return attrs


class BannedWordSerializer(serializers.ModelSerializer):
    """금칙어 목록의 한 줄. 추가 응답도 같은 모양이다. class가 null이면 모든 반 적용."""

    created_by = UserBriefSerializer(read_only=True, allow_null=True)

    class Meta:
        model = BannedWord
        fields = ["id", "word", "is_active", "created_by", "created_at"]

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields


class BannedWordCreateSerializer(serializers.Serializer):
    """금칙어 추가 요청. 반장은 class_id를 보내지 않아도 자기 반으로 들어간다."""

    word = serializers.CharField(max_length=50)
    class_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
        source="classroom",
        allow_null=True,
        required=False,
        default=None,
        help_text="루트만. null이면 모든 반 적용",
    )

    def validate_word(self, value):
        """소문자 · 공백 하나로 정리해서 저장한다."""
        word = normalize_word(value)
        if not word:
            raise serializers.ValidationError("단어를 입력해 주세요.")
        return word


class ClassMemberSerializer(serializers.ModelSerializer):
    """반장 지정 화면의 반 구성원 한 줄. 역할 변경 응답도 같은 모양이다."""

    class Meta:
        model = User
        fields = ["id", "name", "email", "role", "created_at"]


class ClassMemberRoleSerializer(serializers.Serializer):
    """반장 지정 · 해제 요청."""

    role = serializers.ChoiceField(
        choices=[User.Role.LEADER, User.Role.MEMBER], help_text="leader 지정 · member 해제"
    )
