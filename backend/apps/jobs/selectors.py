"""채용 공고 조회 및 사용자별 매칭 정보."""

from django.db.models import (
    BooleanField,
    Case,
    CharField,
    Count,
    Exists,
    F,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Cast, Concat
from django.utils import timezone

from apps.jobs.models import (
    JobMatchScore,
    JobPosting,
    JobPostingSkill,
    JobScrap,
)
from apps.profiles.models import UserDesiredRole, UserSkill

MIN_RECOMMENDATION_SCORE = 60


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

    now = timezone.now()

    queryset = JobPosting.objects.annotate(
        is_closed=Case(
            When(
                is_always_open=False,
                deadline_at__lt=now,
                then=Value(True),
            ),
            default=Value(False),
            output_field=BooleanField(),
        ),
        match_score=Subquery(match_scores.values("score")[:1]),
        matched_skill_slugs=Subquery(match_scores.values("matched_skill_slugs")[:1]),
        missing_skill_slugs=Subquery(match_scores.values("missing_skill_slugs")[:1]),
        is_role_matched=Subquery(match_scores.values("is_role_matched")[:1]),
        computed_at=Subquery(match_scores.values("computed_at")[:1]),
        is_scrapped=Exists(scraps),
    )

    if active_only:
        queryset = queryset.filter(
            Q(posted_at__lte=now) | Q(posted_at__isnull=True),
            is_closed=False,
        )

    return queryset


def get_recommended_job_postings(user):
    """현재 사용자 프로필을 기준으로 추천 적격 공고만 조회한다."""

    desired_roles = list(
        UserDesiredRole.objects.filter(
            user_id=user.pk,
        ).values_list("job_role__slug", flat=True)
    )

    owned_skill_ids = list(
        UserSkill.objects.filter(
            user_id=user.pk,
            level__gte=UserSkill.Level.BEGINNER,
        ).values_list("skill_id", flat=True)
    )

    queryset = get_job_postings(user)

    # 희망 직군 또는 보유 기술이 없으면 추천하지 않는다.
    if not desired_roles or not owned_skill_ids:
        return queryset.none()

    matched_skills = JobPostingSkill.objects.filter(
        job_posting_id=OuterRef("pk"),
        skill_id__in=owned_skill_ids,
    )

    queryset = queryset.filter(
        match_score__gte=MIN_RECOMMENDATION_SCORE,
        job_roles__overlap=desired_roles,
    ).filter(
        Exists(matched_skills),
    )

    requirement_key = Case(
        When(
            posting_skills__alternative_group__isnull=False,
            then=Concat(Value("g:"), Cast("posting_skills__alternative_group", CharField())),
        ),
        default=Concat(Value("s:"), Cast("posting_skills__skill_id", CharField())),
        output_field=CharField(),
    )
    queryset = queryset.annotate(
        required_skill_count=Count(
            requirement_key,
            filter=Q(posting_skills__is_required=True),
            distinct=True,
        ),
        matched_required_skill_count=Count(
            requirement_key,
            filter=Q(
                posting_skills__is_required=True,
                posting_skills__skill_id__in=owned_skill_ids,
            ),
            distinct=True,
        ),
    )

    # 필수 기술 충족률 50% 이상.
    # 필수 기술이 없다면 앞의 기술 교집합 조건으로 판단한다.
    return queryset.filter(
        Q(required_skill_count=0)
        | Q(
            required_skill_count__lte=(F("matched_required_skill_count") * 2),
        ),
    )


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

    skills = list(params.get("skills", []))

    # 기존 단일 skill 파라미터도 지원한다.
    if skill := params.get("skill"):
        skills.append(skill)

    # 모든 기술을 포함하는 공고만 조회한다.
    # EXISTS를 사용하여 JOIN에 의한 중복 행을 방지한다.
    for slug in dict.fromkeys(skills):
        queryset = queryset.filter(
            Exists(
                JobPostingSkill.objects.filter(
                    job_posting_id=OuterRef("pk"),
                    skill__slug=slug,
                )
            )
        )

    return queryset


def order_job_postings(queryset, ordering="latest"):
    """정렬 기준과 동일 값의 정렬 순서를 보장한다."""

    if ordering == "match":
        return queryset.order_by(
            F("match_score").desc(nulls_last=True),
            F("posted_at").desc(nulls_last=True),
            "-id",
        )

    if ordering == "deadline":
        return queryset.order_by(
            "is_always_open",
            F("deadline_at").asc(nulls_last=True),
            F("posted_at").desc(nulls_last=True),
            "-id",
        )

    return queryset.order_by(F("posted_at").desc(nulls_last=True), "-id")


def get_scrapped_job_postings(user, ordering="-created_at"):
    """현재 사용자가 스크랩한 공고만 반환한다."""

    scraps = JobScrap.objects.filter(
        user_id=user.pk,
        job_posting_id=OuterRef("pk"),
    )

    queryset = (
        get_job_postings(user, active_only=False)
        .filter(is_scrapped=True)
        .annotate(
            scrap_id=Subquery(scraps.values("id")[:1]),
            memo=Subquery(scraps.values("memo")[:1]),
            scrapped_at=Subquery(scraps.values("created_at")[:1]),
        )
    )

    if ordering == "deadline_at":
        return queryset.order_by(
            "is_always_open",
            F("deadline_at").asc(nulls_last=True),
            "-scrapped_at",
            "-id",
        )

    return queryset.order_by("-scrapped_at", "-id")
