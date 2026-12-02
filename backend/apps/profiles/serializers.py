"""프로필 API의 직군 응답."""

from rest_framework import serializers

from apps.profiles.models import JobRole


class JobRoleSerializer(serializers.ModelSerializer):
    """공개 직군 목록의 항목."""

    class Meta:
        model = JobRole
        fields = ("id", "slug", "name", "sort_order")
        read_only_fields = fields
