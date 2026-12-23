"""주차별 신규 채용 공고의 기술 수요 집계."""

from collections import Counter
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Q
from django.db.models.functions import TruncWeek
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.jobs.models import JobPosting, JobPostingSkill

KST = ZoneInfo("Asia/Seoul")
WEEK_COUNT = 8
TOP_SKILLS = 3


class WeeklyBucketSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    total = serializers.IntegerField(min_value=0)
    synthetic_count = serializers.IntegerField(min_value=0)
    is_partial = serializers.BooleanField()


class WeeklySkillPointSerializer(serializers.Serializer):
    week_start = serializers.DateField()
    count = serializers.IntegerField(min_value=0)
    rate = serializers.FloatField(allow_null=True)


class WeeklySkillSeriesSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    points = WeeklySkillPointSerializer(many=True)


class WeeklySkillDemandSerializer(serializers.Serializer):
    as_of = serializers.DateTimeField()
    weeks = WeeklyBucketSerializer(many=True)
    series = WeeklySkillSeriesSerializer(many=True)


def build_weekly_skill_demand(now):
    """최근 8주 신규 공고의 기술별 요구 비율을 집계한다."""
    local_now = timezone.localtime(now, KST)

    monday = local_now.date() - timedelta(days=local_now.weekday())

    current_week = datetime.combine(monday, time.min, tzinfo=KST)

    start = current_week - timedelta(weeks=WEEK_COUNT - 1)

    week_dates = [(start + timedelta(weeks=index)).date() for index in range(WEEK_COUNT)]

    postings = JobPosting.objects.filter(
        posted_at__gte=start,
        posted_at__lte=now,
    )

    weekly_rows = (
        postings.annotate(week=TruncWeek("posted_at", tzinfo=KST))
        .values("week")
        .annotate(
            total=Count("pk"),
            synthetic_count=Count(
                "pk",
                filter=Q(source="synthetic"),
            ),
        )
        .order_by("week")
    )

    totals = {row["week"].date(): row for row in weekly_rows}

    weeks = [
        {
            "start_date": date,
            "total": totals.get(date, {}).get("total", 0),
            "synthetic_count": totals.get(date, {}).get("synthetic_count", 0),
            "is_partial": date == monday,
        }
        for date in week_dates
    ]

    skill_rows = (
        JobPostingSkill.objects.filter(job_posting__in=postings)
        .annotate(
            week=TruncWeek(
                "job_posting__posted_at",
                tzinfo=KST,
            )
        )
        .values("week", "skill__slug", "skill__name")
        .annotate(count=Count("job_posting_id", distinct=True))
        .order_by("week", "skill__slug")
    )

    skill_totals = Counter()
    skill_names = {}
    skill_counts = {}

    for row in skill_rows:
        slug = row["skill__slug"]
        date = row["week"].date()

        skill_names[slug] = row["skill__name"]
        skill_totals[slug] += row["count"]
        skill_counts[(date, slug)] = row["count"]

    top_slugs = sorted(
        skill_totals,
        key=lambda slug: (-skill_totals[slug], slug),
    )[:TOP_SKILLS]

    series = []

    for slug in top_slugs:
        points = []

        for week in weeks:
            count = skill_counts.get(
                (week["start_date"], slug),
                0,
            )

            rate = round(count / week["total"] * 100, 1) if week["total"] else None

            points.append(
                {
                    "week_start": week["start_date"],
                    "count": count,
                    "rate": rate,
                }
            )

        series.append(
            {
                "slug": slug,
                "name": skill_names[slug],
                "points": points,
            }
        )

    return {
        "as_of": now,
        "weeks": weeks,
        "series": series,
    }


@extend_schema(
    tags=["trends"],
    responses=WeeklySkillDemandSerializer,
)
@api_view(["GET"])
def weekly_skill_demand(request):
    data = build_weekly_skill_demand(timezone.now())
    return Response(WeeklySkillDemandSerializer(data).data)
