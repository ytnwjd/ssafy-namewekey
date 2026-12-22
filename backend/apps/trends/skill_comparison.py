"""Service-database skill comparison. Each source retains its own denominator."""

from datetime import timedelta

from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.accounts.models import User
from apps.jobs.models import JobPosting, JobPostingSkill
from apps.main.github_activity import load_snapshot
from apps.profiles.models import Skill, UserSkill

from .views import cutoff


class SourceSerializer(serializers.Serializer):
    status = serializers.CharField()
    total = serializers.IntegerField(allow_null=True)
    as_of = serializers.DateTimeField(allow_null=True)


class MarketSourceSerializer(SourceSerializer):
    synthetic_count = serializers.IntegerField()


class BlueskySourceSerializer(SourceSerializer):
    latest_bucket = serializers.DateTimeField(allow_null=True)


class GithubSourceSerializer(SourceSerializer):
    unknown = serializers.IntegerField(allow_null=True)
    unmapped = serializers.IntegerField(allow_null=True)


class SkillComparisonItemSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    category = serializers.CharField()
    market_count = serializers.IntegerField(allow_null=True)
    class_count = serializers.IntegerField(allow_null=True)
    bluesky_count = serializers.IntegerField(allow_null=True)
    github_count = serializers.IntegerField(allow_null=True)


class SkillComparisonSerializer(serializers.Serializer):
    market = MarketSourceSerializer()
    classroom = SourceSerializer()
    bluesky = BlueskySourceSerializer()
    github = GithubSourceSerializer()
    results = SkillComparisonItemSerializer(many=True)


def market_counts(now):
    # Match the service's open-posting definition, including unknown deadlines.
    active = JobPosting.objects.filter(posted_at__lte=now).filter(
        Q(is_always_open=True) | Q(deadline_at__isnull=True) | Q(deadline_at__gte=now)
    )
    totals = active.aggregate(
        total=Count("pk"), synthetic_count=Count("pk", filter=Q(source="synthetic"))
    )
    rows = (
        JobPostingSkill.objects.filter(job_posting__in=active)
        .values("skill__slug")
        .annotate(count=Count("job_posting", distinct=True))
    )
    return (
        {
            "status": "available" if totals["total"] else "empty",
            "as_of": now,
            **totals,
        },
        {row["skill__slug"]: row["count"] for row in rows},
    )


def classroom_counts(user, now):
    if user.classroom_id is None:
        return {"status": "unavailable", "total": None, "as_of": now}, {}
    members = User.objects.filter(
        classroom_id=user.classroom_id, is_active=True, status=User.Status.APPROVED
    )
    total = members.count()
    rows = (
        UserSkill.objects.filter(user__in=members, level__gt=UserSkill.Level.NO_EXPERIENCE)
        .values("skill__slug")
        .annotate(count=Count("user", distinct=True))
    )
    return (
        {"status": "available" if total else "empty", "total": total, "as_of": now},
        {row["skill__slug"]: row["count"] for row in rows},
    )


def observation_status(cursor, end):
    # This table is maintained by the optional data stack, not Django migrations.
    cursor.execute("SELECT to_regclass('bluesky_skill_mention')")
    if cursor.fetchone()[0] is None:
        return {"status": "unavailable", "latest_bucket": None, "as_of": end}
    cursor.execute(
        """
        SELECT MAX(window_start) FROM bluesky_skill_mention
        WHERE window_size = '1m' AND window_start < %s
        """,
        [end],
    )
    latest = cursor.fetchone()[0]
    status = (
        "empty"
        if latest is None
        else ("stale" if latest < end - timedelta(minutes=15) else "available")
    )
    return {"status": status, "latest_bucket": latest, "as_of": end}


class BlueskyStatusSerializer(serializers.Serializer):
    status = serializers.CharField()
    latest_bucket = serializers.DateTimeField(allow_null=True)
    as_of = serializers.DateTimeField()


@extend_schema(tags=["trends"], responses=BlueskyStatusSerializer)
@api_view(["GET"])
def bluesky_status(request):
    with connection.cursor() as cursor:
        return Response(observation_status(cursor, cutoff()))


def bluesky_counts(end):
    with connection.cursor() as cursor:
        meta = observation_status(cursor, end)
        if meta["status"] == "unavailable":
            return {**meta, "total": None}, {}
        cursor.execute(
            """
            SELECT s.slug, SUM(m.mention_count)
            FROM bluesky_skill_mention m JOIN skill s ON s.id = m.skill_id
            WHERE m.window_size = '1m' AND m.window_start >= %s AND m.window_start < %s
            GROUP BY s.slug
            """,
            [end - timedelta(hours=24), end],
        )
        counts = {slug: int(count) for slug, count in cursor.fetchall()}
    # A missing row in sparse stream data is unknown, not an observed zero.
    return {**meta, "total": sum(counts.values()) if counts else None}, counts


def github_counts(skills, now):
    try:
        snapshot = load_snapshot()
    except (OSError, ValueError):
        snapshot = None
    if not snapshot or snapshot["end"] is None:
        return {
            "status": "unavailable",
            "total": None,
            "unknown": None,
            "unmapped": None,
            "as_of": None,
        }, {}
    # Exact primary-language identity only, including markup; do not guess frameworks.
    mapping = {
        skill.name.casefold(): skill.slug
        for skill in skills
        if skill.category == Skill.Category.LANGUAGE or skill.slug in {"html", "css"}
    }
    counts = {}
    unmapped = 0
    for entry in snapshot["languages"]:
        slug = mapping.get(entry["language"].casefold())
        if slug is None:
            unmapped += entry["events"]
        else:
            counts[slug] = counts.get(slug, 0) + entry["events"]
    return {
        "status": "stale" if now - snapshot["end"] > timedelta(hours=4) else "available",
        "total": snapshot["total"],
        "unknown": snapshot["unknown"],
        "unmapped": unmapped,
        "as_of": snapshot["end"],
    }, counts


@extend_schema(tags=["trends"], responses=SkillComparisonSerializer)
@api_view(["GET"])
def skill_comparison(request):
    now = timezone.now()
    skills = list(Skill.objects.order_by("slug"))
    market, market_values = market_counts(now)
    classroom, class_values = classroom_counts(request.user, now)
    bluesky, bluesky_values = bluesky_counts(cutoff())
    github, github_values = github_counts(skills, now)
    results = [
        {
            "slug": skill.slug,
            "name": skill.name,
            "category": skill.category,
            "market_count": market_values.get(skill.slug, 0) if market["total"] else None,
            "class_count": class_values.get(skill.slug, 0) if classroom["total"] else None,
            "bluesky_count": bluesky_values.get(skill.slug),
            "github_count": github_values.get(skill.slug),
        }
        for skill in skills
    ]
    return Response(
        SkillComparisonSerializer(
            {
                "market": market,
                "classroom": classroom,
                "bluesky": bluesky,
                "github": github,
                "results": results,
            }
        ).data
    )
