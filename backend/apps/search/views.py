"""통합 검색 API."""

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessError
from apps.search.client import SearchUnavailable
from apps.search.documents import KINDS
from apps.search.models import SearchLog
from apps.search.query import search_all, search_kind

SEARCH_UNAVAILABLE = "SEARCH_UNAVAILABLE"
ALL = "all"


class SearchQuerySerializer(serializers.Serializer):
    """검색 조건. type=all은 종류마다 앞의 3개, 그 밖에는 그 종류만 페이지로."""

    q = serializers.CharField(max_length=100)
    type = serializers.ChoiceField(choices=[ALL, *KINDS], default=ALL)
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=10)

    def validate_q(self, value):
        """공백을 하나로 줄인다."""
        return " ".join(value.split())


class SearchSectionSerializer(serializers.Serializer):
    """한 종류의 결과. 항목 모양은 종류마다 다르다 (title_html · snippet_html은 공통)."""

    count = serializers.IntegerField(
        help_text="ES가 찾은 수 (권한으로 빠진 항목이 있으면 results보다 클 수 있음)"
    )
    results = serializers.ListField(child=serializers.DictField())


class SearchResponseSerializer(serializers.Serializer):
    """type=all이면 sections, 그 밖에는 page · page_size · count · results."""

    query = serializers.CharField()
    type = serializers.ChoiceField(choices=[ALL, *KINDS])
    sections = serializers.DictField(child=SearchSectionSerializer(), required=False)
    page = serializers.IntegerField(required=False)
    page_size = serializers.IntegerField(required=False)
    count = serializers.IntegerField(required=False)
    results = serializers.ListField(child=serializers.DictField(), required=False)


class SearchView(APIView):
    """GET /api/v1/search/?q=&type=all|wiki|posts|jobs&page=&page_size="""

    @extend_schema(
        parameters=[SearchQuerySerializer], responses=SearchResponseSerializer, summary="통합 검색"
    )
    def get(self, request):
        params = SearchQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        keyword, kind = params.validated_data["q"], params.validated_data["type"]

        try:
            if kind == ALL:
                sections = search_all(request.user, keyword)
                data = {"query": keyword, "type": ALL, "sections": sections}
                count = sum(section["count"] for section in sections.values())
            else:
                page = params.validated_data["page"]
                page_size = params.validated_data["page_size"]
                found = search_kind(request.user, kind, keyword, page, page_size)
                data = {
                    "query": keyword,
                    "type": kind,
                    "page": page,
                    "page_size": page_size,
                    **found,
                }
        except SearchUnavailable as exc:
            raise BusinessError(
                SEARCH_UNAVAILABLE, "검색을 잠시 쓸 수 없어요. 잠시 후 다시 시도해 주세요.", 503
            ) from exc

        # 검색창에서 들어오는 전체 검색만 남긴다 (탭 · 페이지 이동은 같은 검색이라 세지 않는다)
        if kind == ALL:
            SearchLog.objects.create(
                user=request.user, keyword=keyword, search_type=kind, result_count=count
            )
        return Response(data)
