"""기업 serializer."""

import re

from rest_framework import serializers

from apps.companies.models import Company, CompanyNews, make_name_key

# 기업 이름(100자)으로 비슷한 기업을 찾으므로 같은 길이까지 받는다
Q_MAX = 100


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
    recent_news_count = serializers.IntegerField()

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
            "recent_news_count",
        ]


NAME_MAX = 100
ALIAS_MAX = 50
ALIASES_MAX = 10
INDUSTRY_MAX = 30


def clean_text(value):
    """앞뒤 공백을 빼고 가운데 공백은 하나로 줄인다."""
    return " ".join(value.split())


class CompanyCreateSerializer(serializers.Serializer):
    """기업 추가. 이름만 꼭 쓰고 별칭 · 업종은 선택."""

    name = serializers.CharField(max_length=NAME_MAX)
    aliases = serializers.ListField(
        child=serializers.CharField(max_length=ALIAS_MAX, allow_blank=True),
        max_length=ALIASES_MAX,
        required=False,
        default=list,
    )
    industry = serializers.CharField(
        max_length=INDUSTRY_MAX, required=False, allow_blank=True, default=""
    )

    def validate_name(self, name):
        """공백을 정리한다. 글자 · 숫자가 없으면(공백 · 기호만) 거절한다."""
        name = clean_text(name)

        if not re.search(r"[^\W_]", name):
            raise serializers.ValidationError("기업 이름을 입력해 주세요.")

        return name

    def validate_industry(self, industry):
        """공백을 정리한다."""
        return clean_text(industry)

    def validate(self, attrs):
        """별칭 공백을 정리하고 빈 값 · 이름과 같은 값 · 겹치는 값(공백 · 대소문자 무시)을 뺀다."""
        seen = {make_name_key(attrs["name"])}
        aliases = []

        for alias in attrs["aliases"]:
            alias = clean_text(alias)
            key = make_name_key(alias)

            if key and key not in seen:
                seen.add(key)
                aliases.append(alias)

        attrs["aliases"] = aliases
        return attrs


class CompanyCandidateSerializer(serializers.ModelSerializer):
    """중복 안내에 보여 줄 비슷한 기업."""

    class Meta:
        model = Company
        fields = ["id", "name", "aliases"]


class CompanyDetailSerializer(serializers.ModelSerializer):
    """기업 정보와 기업 위키 문서 id (본문은 위키 문서 조회 API로 받는다)."""

    wiki_document_id = serializers.IntegerField(source="wiki_document.id")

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
            "wiki_document_id",
        ]


# 뉴스 분류(categories.yaml의 name)와 같은 길이까지 받는다
CATEGORY_MAX = 30


class CompanyNewsParamsSerializer(serializers.Serializer):
    """기업 뉴스 쿼리. category가 없거나 비었으면 전체."""

    category = serializers.CharField(max_length=CATEGORY_MAX, required=False, allow_blank=True)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


class CompanyNewsSerializer(serializers.ModelSerializer):
    """기업 기사 한 건. 누르면 원문(url)으로 간다."""

    class Meta:
        model = CompanyNews
        fields = ["id", "title", "summary", "publisher", "url", "category", "published_at"]
