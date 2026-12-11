"""채용 공고 조회 및 사용자별 매칭 정보."""

from django.db.models import Exists, F, OuterRef, Q, Subquery
from django.utils import timezone

from apps.jobs.models import (
    JobMatchScore,
    JobPosting,
    JobScrap,
)


def get_job_postings(user, *, active_only=True):
    """사용자별 매칭 점수와 스크랩 여부를 포함한다."""

    match_scores = JobMatchScore.objects.filter(
        user_id=user.pk,
        job_posting_id=OuterRef("pk"),
    )

    scraps = JobScrap.objects.filter(
        user_id=user.pk,
        job_posting_id=OuterRef("pk"),
    )

    queryset = JobPosting.objects.annotate(
        match_score=Subquery(match_scores.values("score")[:1]),
        matched_skill_slugs=Subquery(match_scores.values("matched_skill_slugs")[:1]),
        missing_skill_slugs=Subquery(match_scores.values("missing_skill_slugs")[:1]),
        is_role_matched=Subquery(match_scores.values("is_role_matched")[:1]),
        computed_at=Subquery(match_scores.values("computed_at")[:1]),
        is_scrapped=Exists(scraps),
    )

    if active_only:
        now = timezone.now()

        queryset = queryset.filter(
            posted_at__lte=now,
        ).filter(Q(is_always_open=True) | Q(deadline_at__isnull=True) | Q(deadline_at__gte=now))

    return queryset


def filter_job_postings(queryset, params):
    """검색어 및 필터 조건을 적용한다."""

    keyword = params.get("q")

    if keyword:
        queryset = queryset.filter(
            Q(title__icontains=keyword)
            | Q(company_name_raw__icontains=keyword)
            | Q(description__icontains=keyword)
        )

    if location := params.get("location"):
        queryset = queryset.filter(location__icontains=location)

    if career_type := params.get("career_type"):
        queryset = queryset.filter(career_type=career_type)

    if job_role := params.get("job_role"):
        queryset = queryset.filter(job_roles__contains=[job_role])

    if skill := params.get("skill"):
        queryset = queryset.filter(posting_skills__skill__slug=skill)

    return queryset


def order_job_postings(queryset, ordering="latest"):
    """정렬 기준과 동일 값의 정렬 순서를 보장한다."""

    if ordering == "match":
        return queryset.order_by(
            F("match_score").desc(nulls_last=True),
            "-posted_at",
            "-id",
        )

    if ordering == "deadline":
        return queryset.order_by(
            F("deadline_at").asc(nulls_last=True),
            "-posted_at",
            "-id",
        )

    return queryset.order_by("-posted_at", "-id")


def get_scrapped_job_postings(user):
    """현재 사용자가 스크랩한 공고만 반환한다."""

    scraps = JobScrap.objects.filter(
        user_id=user.pk,
        job_posting_id=OuterRef("pk"),
    )

    return (
        get_job_postings(user, active_only=False)
        .filter(is_scrapped=True)
        .annotate(
            scrap_id=Subquery(scraps.values("id")[:1]),
            memo=Subquery(scraps.values("memo")[:1]),
            scrapped_at=Subquery(scraps.values("created_at")[:1]),
        )
        .order_by("-scrapped_at", "-id")
    )
