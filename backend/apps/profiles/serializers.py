"""프로필 API의 요청 및 응답 형식."""

import re

from rest_framework import serializers

from apps.profiles.models import JobRole, Skill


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
