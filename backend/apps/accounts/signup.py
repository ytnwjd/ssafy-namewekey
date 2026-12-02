"""회원가입 신청."""

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import Classroom, User
from apps.accounts.serializers import EmailField
from apps.accounts.validators import password_error_messages
from apps.common.exceptions import BusinessError
from apps.profiles.models import JobRole, Skill, UserDesiredRole, UserSkill

MAX_SKILLS = 30
MAX_DESIRED_ROLES = 3


class EmailDuplicated(BusinessError):
    """이미 가입한 이메일이다."""

    def __init__(self):
        """화면이 이메일 칸에 표시할 수 있게 details에도 문구를 담는다."""
        message = "이미 사용 중인 이메일이에요."
        super().__init__("EMAIL_DUPLICATED", message, 409, {"email": [message]})


class SignupSkillSerializer(serializers.Serializer):
    """가입할 때 입력하는 보유 기술 하나."""

    skill_slug = serializers.CharField(max_length=50)
    level = serializers.ChoiceField(choices=UserSkill.Level.choices)


def _find_by_slug(queryset, slugs, label):
    """slug 순서대로 객체를 찾는다. 겹치거나 없는 값이 있으면 400."""
    if len(set(slugs)) != len(slugs):
        raise serializers.ValidationError(f"같은 {label}을 두 번 고를 수 없어요.")
    found = {item.slug: item for item in queryset.filter(slug__in=slugs)}
    if len(found) != len(slugs):
        raise serializers.ValidationError(f"선택할 수 없는 {label}이 있어요.")
    return [found[slug] for slug in slugs]


class SignupFormSerializer(serializers.Serializer):
    """회원가입 요청. 역할과 승인 상태는 받지 않는다."""

    email = EmailField()
    password = serializers.CharField(max_length=128, trim_whitespace=False)
    name = serializers.CharField(max_length=30)
    class_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.filter(is_active=True), source="classroom"
    )
    skills = SignupSkillSerializer(many=True, default=list, max_length=MAX_SKILLS)
    desired_roles = serializers.ListField(
        child=serializers.CharField(max_length=30),
        min_length=1,
        max_length=MAX_DESIRED_ROLES,
        help_text="직군 slug. 보낸 순서가 희망 순위",
    )
    terms_agreed = serializers.BooleanField()
    is_demo_consented = serializers.BooleanField(default=False)

    def validate_skills(self, value):
        """slug를 스킬로 바꾼다. 개념(concept)은 공고 매칭용이라 고를 수 없다."""
        skills = Skill.objects.exclude(category=Skill.Category.CONCEPT)
        found = _find_by_slug(skills, [item["skill_slug"] for item in value], "기술")
        return [
            {"skill": skill, "level": item["level"]}
            for skill, item in zip(found, value, strict=True)
        ]

    def validate_desired_roles(self, value):
        """slug를 직군으로 바꾼다."""
        return _find_by_slug(JobRole.objects.all(), value, "직군")

    def validate_terms_agreed(self, value):
        """필수 약관에 동의해야 가입할 수 있다."""
        if not value:
            raise serializers.ValidationError("이용약관과 개인정보 수집에 동의해 주세요.")
        return value

    def validate(self, attrs):
        """비밀번호를 이메일과 비교하며 검사한다."""
        user = User(email=attrs["email"], name=attrs["name"])
        try:
            validate_password(attrs["password"], user)
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password": password_error_messages(e)}) from e
        return attrs


class SignupResultSerializer(serializers.ModelSerializer):
    """회원가입 결과."""

    class Meta:
        model = User
        fields = ["id", "email", "name", "status"]


def create_pending_user(data):
    """검증한 값으로 승인 대기 사용자 · 보유 기술 · 희망 직군을 한 번에 저장한다."""
    if User.objects.filter(email=data["email"]).exists():
        raise EmailDuplicated()

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                data["email"],
                data["password"],
                name=data["name"],
                classroom=data["classroom"],
                is_demo_consented=data["is_demo_consented"],
                terms_agreed_at=timezone.now(),
            )
            UserSkill.objects.bulk_create(UserSkill(user=user, **item) for item in data["skills"])
            UserDesiredRole.objects.bulk_create(
                UserDesiredRole(user=user, job_role=role, priority=priority)
                for priority, role in enumerate(data["desired_roles"], start=1)
            )
    except IntegrityError as e:
        # 확인한 뒤 저장하는 사이에 같은 이메일로 가입한 경우
        if User.objects.filter(email=data["email"]).exists():
            raise EmailDuplicated() from e
        raise

    return user
