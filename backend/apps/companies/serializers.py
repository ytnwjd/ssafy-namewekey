"""기업 serializer."""

from rest_framework import serializers

from apps.companies.models import Company

Q_MAX = 50


class CompanyListParamsSerializer(serializers.Serializer):
    """목록 쿼리.

    ordering = name(시드 기업 먼저 · 이름순, 기본) / -last_edited_at(위키 최근 편집순).
    """

    # 빈 검색어(?q=)는 검색하지 않은 것으로 본다
    q = serializers.CharField(max_length=Q_MAX, required=False, allow_blank=True)
    ordering = serializers.ChoiceField(choices=["name", "-last_edited_at"], default="name")
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


class CompanyListSerializer(serializers.ModelSerializer):
    """목록의 한 줄. 위키는 편집 수와 마지막 편집 시각만 (편집 전이면 null)."""

    wiki_edit_count = serializers.IntegerField()
    last_edited_at = serializers.DateTimeField(allow_null=True)

    class Meta:
        model = Company
        fields = [
            "id",
            "name",
            "aliases",
            "industry",
            "logo_image",
            "homepage_url",
            "is_featured",
            "wiki_edit_count",
            "last_edited_at",
        ]
