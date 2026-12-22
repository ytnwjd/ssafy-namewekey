"""프로필 API의 요청 및 응답 형식."""

import re
from urllib.parse import urlsplit

from django.db import transaction
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.serializers import ClassBriefSerializer
from apps.companies.models import Company
from apps.jobs.matching import MATCH_PROFILE_FIELDS, refresh_after_commit
from apps.profiles.images import ProfileImageField, make_profile_image
from apps.profiles.models import (
    JobRole,
    Skill,
    UserDesiredRole,
    UserInterestCompany,
    UserSkill,
)

MAX_DESIRED_ROLES = 3
MAX_INTEREST_COMPANIES = 10
GITHUB_HOSTS = {"github.com", "www.github.com"}


def find_by_slug(queryset, slugs, label):
    """slug 순서대로 객체를 찾는다. 겹치거나 없는 값이 있으면 400."""
    if len(set(slugs)) != len(slugs):
        raise serializers.ValidationError(f"같은 {label}을 두 번 고를 수 없어요.")
    found = {item.slug: item for item in queryset.filter(slug__in=slugs)}
    if len(found) != len(slugs):
        raise serializers.ValidationError(f"선택할 수 없는 {label}이 있어요.")
    return [found[slug] for slug in slugs]


class JobRoleSerializer(serializers.ModelSerializer):
    """공개 직군 목록의 항목."""

    class Meta:
        model = JobRole
        fields = ("id", "slug", "name", "sort_order")
        read_only_fields = fields


class SkillSearchSerializer(serializers.ModelSerializer):
    """공개 스킬 검색 결과의 항목."""

    class Meta:
        model = Skill
        fields = ("id", "slug", "name", "category", "roles")
        read_only_fields = fields


class SkillSearchLimitField(serializers.IntegerField):
    """정수 표기만 허용하는 검색 개수 필드."""

    def to_internal_value(self, data):
        if re.fullmatch(r"[0-9]+", str(data)) is None:
            self.fail("invalid")
        return super().to_internal_value(data)


class SkillSearchParamsSerializer(serializers.Serializer):
    """공백을 제거한 검색어와 반환 개수를 검증한다."""

    q = serializers.CharField(max_length=100, allow_blank=True, default="")
    limit = SkillSearchLimitField(min_value=1, max_value=50, default=20)


class MyDesiredRoleSerializer(serializers.Serializer):
    """희망 직군 하나. 목록 순서가 우선순위다."""

    slug = serializers.CharField(source="job_role.slug")
    name = serializers.CharField(source="job_role.name")


class MySkillSerializer(serializers.Serializer):
    """보유 기술 하나."""

    slug = serializers.CharField(source="skill.slug")
    name = serializers.CharField(source="skill.name")
    level = serializers.IntegerField()


class MyInterestCompanySerializer(serializers.Serializer):
    """관심 기업 하나."""

    id = serializers.IntegerField(source="company.id")
    name = serializers.CharField(source="company.name")
    industry = serializers.CharField(source="company.industry")


class MyProfileSerializer(serializers.ModelSerializer):
    """마이페이지 기본 정보 (이름 · 이메일 · 반은 못 바꾸고, 보유 기술은 /users/me/skills/)."""

    profile_image = ProfileImageField()
    desired_roles = serializers.SerializerMethodField()
    skills = serializers.SerializerMethodField()
    interest_companies = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "name",
            "email",
            "headline",
            "profile_image",
            "github_url",
            "is_demo_consented",
            "desired_roles",
            "skills",
            "interest_companies",
        ]
        read_only_fields = fields

    def get_fields(self):
        """class는 파이썬 예약어라 여기서 추가한다. 루트는 null."""
        fields = super().get_fields()
        fields["class"] = ClassBriefSerializer(source="classroom", read_only=True, allow_null=True)
        return fields

    @extend_schema_field(MyDesiredRoleSerializer(many=True))
    def get_desired_roles(self, user):
        """희망 직군을 우선순위순으로."""
        roles = sorted(user.desired_roles.all(), key=lambda role: role.priority)
        return MyDesiredRoleSerializer(roles, many=True).data

    @extend_schema_field(MySkillSerializer(many=True))
    def get_skills(self, user):
        """보유 기술을 숙련도 높은 순, 같으면 이름순으로. 경험 없음(0)도 보여 준다."""
        skills = sorted(
            user.user_skills.all(), key=lambda item: (-item.level, item.skill.name.lower())
        )
        return MySkillSerializer(skills, many=True).data

    @extend_schema_field(MyInterestCompanySerializer(many=True))
    def get_interest_companies(self, user):
        """관심 기업을 담은 순으로. 숨긴 기업은 빼고 보여 준다."""
        items = sorted(
            (item for item in user.interest_companies.all() if not item.company.is_hidden),
            key=lambda item: (item.created_at, item.pk),
        )
        return MyInterestCompanySerializer(items, many=True).data


class MySkillCreateSerializer(serializers.Serializer):
    """보유 기술 추가 요청."""

    skill_slug = serializers.CharField(max_length=50)
    level = serializers.ChoiceField(choices=UserSkill.Level.choices)

    def validate_skill_slug(self, value):
        """slug를 스킬로 바꾼다. 개념(concept)은 공고 매칭용이라 고를 수 없다 (가입과 같다)."""
        skills = Skill.objects.exclude(category=Skill.Category.CONCEPT)
        return find_by_slug(skills, [value], "기술")[0]


class MySkillAddedSerializer(MyProfileSerializer):
    """보유 기술 추가 응답. 내 정보에 위키 하위 섹션을 새로 만들었는지 더한다."""

    wiki_section_added = serializers.SerializerMethodField(
        help_text="false = 위키가 없음 · 취준 현황 숨김 · 같은 제목이 이미 있음 · 하위 섹션 한도"
    )

    class Meta(MyProfileSerializer.Meta):
        fields = [*MyProfileSerializer.Meta.fields, "wiki_section_added"]

    def get_wiki_section_added(self, obj) -> bool:
        """view가 context로 넘긴 값."""
        return self.context.get("wiki_section_added", False)


class MySkillUpdateSerializer(serializers.Serializer):
    """보유 기술 숙련도 변경 요청."""

    level = serializers.ChoiceField(choices=UserSkill.Level.choices)


class MyProfileUpdateSerializer(serializers.Serializer):
    """기본 정보 수정 요청. 보낸 필드만 바꾼다."""

    headline = serializers.CharField(max_length=100, allow_blank=True, required=False)
    github_url = serializers.URLField(max_length=200, allow_blank=True, required=False)
    desired_roles = serializers.ListField(
        child=serializers.CharField(max_length=30),
        min_length=1,
        max_length=MAX_DESIRED_ROLES,
        required=False,
        help_text="직군 slug. 보낸 순서가 희망 순위",
    )
    is_demo_consented = serializers.BooleanField(required=False)

    def validate_github_url(self, value):
        """GitHub 주소만 받는다. 끝의 /는 떼고 https로 맞춘다."""
        if not value:
            return ""
        parts = urlsplit(value)
        path = parts.path.rstrip("/")
        if parts.hostname not in GITHUB_HOSTS or not path:
            raise serializers.ValidationError("https://github.com/아이디 형식으로 입력해 주세요.")
        return f"https://github.com{path}"

    def validate_desired_roles(self, value):
        """slug를 직군으로 바꾼다."""
        return find_by_slug(JobRole.objects.all(), value, "직군")

    def update(self, user, validated_data):
        """사용자 필드와 희망 직군을 한 트랜잭션으로 저장한다.

        사용자 행을 먼저 잠가서, 같은 사람의 수정 요청이 동시에 와도 하나씩 처리한다.
        잠그지 않으면 두 요청이 모두 희망 직군을 지운 뒤 다시 넣다가 유니크에 걸려 500이 난다.
        """
        # 매칭 점수에 쓰이는 필드가 바뀌면 커밋 뒤 점수를 다시 계산한다
        affects_match = bool(MATCH_PROFILE_FIELDS & validated_data.keys())
        roles = validated_data.pop("desired_roles", None)
        with transaction.atomic():
            User.objects.select_for_update().filter(pk=user.pk).exists()
            for field, value in validated_data.items():
                setattr(user, field, value)
            if validated_data:
                user.save(update_fields=[*validated_data, "updated_at"])
            if roles is not None:
                # 순위가 바뀌면 (user, job_role) 유니크와 겹치므로 지우고 다시 만든다
                user.desired_roles.all().delete()
                UserDesiredRole.objects.bulk_create(
                    UserDesiredRole(user=user, job_role=role, priority=priority)
                    for priority, role in enumerate(roles, start=1)
                )
            if affects_match:
                refresh_after_commit(user)
        return user


class MyInterestCompaniesUpdateSerializer(serializers.Serializer):
    """관심 기업 저장 요청. 보낸 목록으로 전체를 바꾼다."""

    company_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        max_length=MAX_INTEREST_COMPANIES,
        allow_empty=True,
        help_text=f"기업 id. {MAX_INTEREST_COMPANIES}개까지, 빈 목록이면 모두 뺀다",
    )

    def validate_company_ids(self, value):
        """겹치거나 없는(숨긴) 기업이 있으면 400."""
        if len(set(value)) != len(value):
            raise serializers.ValidationError("같은 기업을 두 번 고를 수 없어요.")
        found = Company.objects.filter(pk__in=value, is_hidden=False).count()
        if found != len(value):
            raise serializers.ValidationError("선택할 수 없는 기업이 있어요.")
        return value

    def update(self, user, validated_data):
        """빠진 기업은 지우고 새 기업만 더한다. 이미 있던 기업은 담은 시각을 그대로 둔다.

        사용자 행을 먼저 잠가서, 같은 사람의 저장 요청이 동시에 와도 하나씩 처리한다.
        숨긴 기업은 화면에 보이지 않아 목록에 없으므로 지우지 않고 남겨 둔다.
        """
        company_ids = validated_data["company_ids"]
        with transaction.atomic():
            User.objects.select_for_update().filter(pk=user.pk).exists()
            visible = UserInterestCompany.objects.filter(user=user, company__is_hidden=False)
            visible.exclude(company_id__in=company_ids).delete()
            existing = set(visible.values_list("company_id", flat=True))
            UserInterestCompany.objects.bulk_create(
                UserInterestCompany(user=user, company_id=company_id)
                for company_id in company_ids
                if company_id not in existing
            )
        return user


class ProfileImageUploadSerializer(serializers.Serializer):
    """프로필 사진 변경 요청. 검사를 통과하면 저장할 WebP 바이트로 바꾼다."""

    image = serializers.FileField(help_text="PNG · JPG · WebP, 5MB 이하")

    def validate_image(self, file):
        return make_profile_image(file)
