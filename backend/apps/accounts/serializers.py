"""인증 · 내 정보 · 반 목록 serializer."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.models import Classroom, User
from apps.profiles.images import ProfileImageField
from apps.wiki.models import WikiDocument


class EmailField(serializers.EmailField):
    """저장 규칙(앞뒤 공백 제거 · 소문자)에 맞춘 이메일."""

    def __init__(self, **kwargs):
        """DB 컬럼과 같은 길이로 제한한다."""
        kwargs.setdefault("max_length", 254)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        """검증한 이메일을 정규화한다."""
        return User.objects.normalize_email(super().to_internal_value(data))


class LoginRequestSerializer(serializers.Serializer):
    """로그인 요청."""

    email = EmailField()
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class ClassBriefSerializer(serializers.ModelSerializer):
    """사용자에 붙는 반 정보."""

    class Meta:
        model = Classroom
        fields = ["id", "name"]


class MeSerializer(serializers.ModelSerializer):
    """헤더 · 인증 가드가 쓰는 내 기본 정보."""

    profile_image = ProfileImageField()
    wiki_document_id = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "name", "email", "status", "role", "profile_image", "wiki_document_id"]

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다. 루트는 null."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_wiki_document_id(self, user):
        """내 개인 위키 id. 승인 전 · 루트처럼 위키가 없으면 null."""
        return (
            WikiDocument.objects.filter(owner=user, deleted_at__isnull=True)
            .values_list("id", flat=True)
            .first()
        )


class LoginResponseSerializer(serializers.Serializer):
    """로그인 응답. refresh는 쿠키로만 보낸다."""

    access = serializers.CharField()
    user = MeSerializer()


class AccessSerializer(serializers.Serializer):
    """재발급 응답."""

    access = serializers.CharField()


class AuthStatusSerializer(serializers.ModelSerializer):
    """가입 승인 상태. 거절 사유는 거절 상태일 때만 보여 준다."""

    rejected_reason = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["status", "rejected_reason"]

    def get_rejected_reason(self, user) -> str:
        """거절 상태가 아니면 빈 문자열."""
        return user.rejected_reason if user.status == User.Status.REJECTED else ""


class EmailCheckRequestSerializer(serializers.Serializer):
    """이메일 중복 확인 요청."""

    email = EmailField()


class EmailCheckResponseSerializer(serializers.Serializer):
    """이메일 중복 확인 응답."""

    is_available = serializers.BooleanField()


class ClassroomSerializer(serializers.ModelSerializer):
    """회원가입 화면의 반 선택 항목."""

    class Meta:
        model = Classroom
        fields = ["id", "name", "cohort", "region", "class_number"]
