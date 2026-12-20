"""기업 API.

- 목록: GET /companies/?q=
  기업 위키 목록 · 기업 추가 전 중복 안내에서 같이 쓴다.
- 추가: POST /companies/ (승인된 사용자 누구나, 바로 공개)
- 상세: GET /companies/{id}/ (숨긴 기업은 루트만, 아니면 404)
- 뉴스: GET /companies/{id}/news/?category= (뉴스 DB에서 복사해 둔 기사, 최신순)
"""

from datetime import timedelta

from django.db.models import (
    BooleanField,
    Case,
    Count,
    DateTimeField,
    F,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    When,
)
from django.db.models.expressions import RawSQL
from django.db.models.functions import Coalesce, Collate
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.pagination import PageNumberPagination
from apps.common.permissions import MAX_BIGINT, is_root
from apps.companies.models import Company, CompanyNews, make_name_key
from apps.companies.serializers import (
    CompanyCreateSerializer,
    CompanyDetailSerializer,
    CompanyListParamsSerializer,
    CompanyListSerializer,
    CompanyNewsParamsSerializer,
    CompanyNewsSerializer,
)
from apps.companies.services import create_company
from apps.wiki.services import create_company_wiki

# 목록의 "최근 기사 수"는 최근 며칠 동안 발행된 기사로 센다
RECENT_NEWS_DAYS = 7


def recent_news_count():
    """기업별 최근 RECENT_NEWS_DAYS일 기사 수 (없으면 0)."""
    since = timezone.now() - timedelta(days=RECENT_NEWS_DAYS)
    counts = (
        CompanyNews.objects.filter(company=OuterRef("pk"), published_at__gte=since)
        .order_by()
        .values("company")
        .annotate(count=Count("id"))
        .values("count")
    )
    return Coalesce(Subquery(counts, output_field=IntegerField()), 0)


def visible_company(request, pk):
    """보여 줄 수 있는 기업. 없거나 숨긴 기업이면(루트 제외) 404."""
    if pk > MAX_BIGINT:
        raise NotFound()

    company = Company.objects.filter(pk=pk).first()
    if company is None or (company.is_hidden and not is_root(request.user)):
        raise NotFound()

    return company


def escape_like(value):
    """LIKE 패턴에서 %, _, \\를 글자 그대로 찾게 한다."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_companies(companies, q):
    """이름 · 별칭에 q가 들어간 기업. 이름은 공백을 무시하고도 찾는다 ("LG CNS" ↔ "lgcns")."""
    condition = Q(name__icontains=q)
    key = make_name_key(q)

    if key:
        condition |= Q(name_key__contains=key)

    has_alias = RawSQL(
        "EXISTS (SELECT 1 FROM unnest(company.aliases) AS alias WHERE alias ILIKE %s)",
        [f"%{escape_like(q)}%"],
        output_field=BooleanField(),
    )
    return companies.alias(has_alias=has_alias).filter(condition | Q(has_alias=True))


@extend_schema(tags=["companies"])
class CompanyListCreateView(APIView):
    """기업 목록 · 추가."""

    @extend_schema(
        parameters=[CompanyListParamsSerializer], responses=CompanyListSerializer(many=True)
    )
    def get(self, request):
        """숨기지 않은 기업. 기본은 시드 기업 먼저 · 이름순, 아니면 위키 최근 편집순."""
        params = CompanyListParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        params = params.validated_data

        companies = Company.objects.filter(is_hidden=False).annotate(
            wiki_edit_count=Coalesce(
                F("wiki_document__edit_count"), 0, output_field=IntegerField()
            ),
            # 위키를 처음 열 때 문서가 만들어지므로, 편집이 있어야 편집 시각으로 본다
            last_edited_at=Case(
                When(wiki_document__edit_count__gt=0, then=F("wiki_document__updated_at")),
                default=None,
                output_field=DateTimeField(),
            ),
            recent_news_count=recent_news_count(),
        )

        if params.get("q"):
            companies = search_companies(companies, params["q"])

        # DB 기본 정렬(en_US)은 한글 순서가 가나다와 달라서 코드 순서(C)로 정렬한다
        by_name = Collate("name", "C")

        if params["ordering"] == "-last_edited_at":
            # 편집이 없는 기업은 뒤로. 같으면 이름순
            companies = companies.order_by(F("last_edited_at").desc(nulls_last=True), by_name, "id")
        else:
            companies = companies.order_by("-is_featured", by_name, "id")

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(companies, request, view=self)
        return paginator.get_paginated_response(CompanyListSerializer(page, many=True).data)

    @extend_schema(request=CompanyCreateSerializer, responses={201: CompanyDetailSerializer})
    def post(self, request):
        """기업 추가. 기업 위키(기본 섹션 6개)도 같이 만든다."""
        serializer = CompanyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = create_company(request.user, serializer.validated_data)
        return Response(CompanyDetailSerializer(company).data, status=201)


@extend_schema(tags=["companies"])
class CompanyDetailView(APIView):
    """기업 상세 (기업 분석 문서 화면의 기업 정보)."""

    @extend_schema(responses=CompanyDetailSerializer)
    def get(self, request, pk):
        """기업 정보와 기업 위키 문서 id. 위키 본문은 위키 문서 조회 API로 받는다.

        위키가 아직 없으면(수집기로 들어온 기업 등) 처음 열 때 만든다.
        """
        company = visible_company(request, pk)
        create_company_wiki(company)
        company = Company.objects.select_related("wiki_document").get(pk=company.pk)
        return Response(CompanyDetailSerializer(company).data)


@extend_schema(tags=["companies"])
class CompanyNewsView(APIView):
    """기업 뉴스. sync_company_news가 뉴스 DB에서 복사해 둔 기사를 보여 준다."""

    @extend_schema(
        parameters=[CompanyNewsParamsSerializer],
        responses={200: OpenApiTypes.OBJECT},
        summary="기업 뉴스 목록",
    )
    def get(self, request, pk):
        """최신순 기사와 분류별 개수.

        category_counts는 분류 필터와 상관없이 이 기업의 기사 전체로 센다 (많은 순, 같으면 이름순).
        """
        company = visible_company(request, pk)
        params = CompanyNewsParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        category = params.validated_data.get("category", "").strip()

        news = CompanyNews.objects.filter(company=company)
        category_counts = [
            {"category": row["category"], "count": row["count"]}
            for row in news.order_by()
            .values("category")
            .annotate(count=Count("id"))
            .order_by("-count", "category")
        ]

        if category:
            news = news.filter(category=category)

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(
            news.order_by("-published_at", "-id"), request, view=self
        )
        response = paginator.get_paginated_response(CompanyNewsSerializer(page, many=True).data)
        response.data["category_counts"] = category_counts
        return response
