from datetime import timedelta

from django.db import connection
from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response


class BlueskyRisingItemSerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    skill_id = serializers.CharField()
    name = serializers.CharField()
    mention_count = serializers.IntegerField()
    previous_count = serializers.IntegerField()
    change_count = serializers.IntegerField()
    growth_rate = serializers.FloatField(allow_null=True)
    is_new = serializers.BooleanField()


class BlueskyRisingResponseSerializer(serializers.Serializer):
    as_of = serializers.DateTimeField()
    results = BlueskyRisingItemSerializer(many=True)


class BlueskyMentionItemSerializer(serializers.Serializer):
    time = serializers.DateTimeField()
    skill_id = serializers.CharField()
    name = serializers.CharField()
    mention_count = serializers.IntegerField()


class BlueskyMentionsResponseSerializer(serializers.Serializer):
    period = serializers.ChoiceField(choices=["1h", "24h", "7d"])
    as_of = serializers.DateTimeField()
    results = BlueskyMentionItemSerializer(many=True)


def cutoff():
    return timezone.now().replace(second=0, microsecond=0) - timedelta(minutes=5)


def bluesky_table_exists(cursor):
    cursor.execute("SELECT to_regclass('bluesky_skill_mention')")
    return cursor.fetchone()[0] is not None


@extend_schema(
    tags=["trends"],
    responses=BlueskyRisingResponseSerializer,
)
@api_view(["GET"])
def bluesky_rising(request):
    end = cutoff()
    middle = end - timedelta(hours=1)
    start = middle - timedelta(hours=1)

    with connection.cursor() as cur:
        if not bluesky_table_exists(cur):
            return Response({"as_of": end, "results": []})

        cur.execute(
            """
            SELECT s.id, s.name,
                   SUM(CASE WHEN m.window_start >= %s
                       THEN m.mention_count ELSE 0 END),
                   SUM(CASE WHEN m.window_start < %s
                       THEN m.mention_count ELSE 0 END)
            FROM bluesky_skill_mention m
            JOIN skill s ON s.id = m.skill_id
            WHERE m.window_size = '1m'
              AND m.window_start >= %s
              AND m.window_start < %s
            GROUP BY s.id, s.name
            HAVING SUM(CASE WHEN m.window_start >= %s
                       THEN m.mention_count ELSE -m.mention_count END) > 0
            ORDER BY SUM(CASE WHEN m.window_start >= %s
                       THEN m.mention_count ELSE -m.mention_count END) DESC,
                     3 DESC, s.id::text ASC
            LIMIT 10
        """,
            [middle, middle, start, end, middle, middle],
        )
        rows = cur.fetchall()

    results = []
    for skill_id, name, current, previous in rows:
        current, previous = int(current), int(previous)
        results.append(
            {
                "skill_id": str(skill_id),
                "name": name,
                "mention_count": current,
                "previous_count": previous,
                "change_count": current - previous,
                "growth_rate": round((current - previous) / previous * 100, 2)
                if previous
                else None,
                "is_new": previous == 0,
            }
        )

    results.sort(key=lambda r: (-r["change_count"], -r["mention_count"], r["skill_id"]))

    return Response(
        {
            "as_of": end,
            "results": [{"rank": i, **r} for i, r in enumerate(results[:10], 1)],
        }
    )


@extend_schema(
    tags=["trends"],
    parameters=[
        OpenApiParameter(
            "period",
            str,
            enum=["1h", "24h", "7d"],
            description="기본 24h",
        ),
        OpenApiParameter(
            "skill_id",
            str,
            description="없으면 모든 스킬",
        ),
    ],
    responses={
        200: BlueskyMentionsResponseSerializer,
        400: OpenApiResponse(
            description="period는 1h · 24h · 7d 중 하나",
        ),
    },
)
@api_view(["GET"])
def bluesky_mentions(request):
    period = request.query_params.get("period", "24h")
    hours = {"1h": 1, "24h": 24, "7d": 168}.get(period)

    if hours is None:
        raise ValidationError({"error": "Invalid period"})

    end = cutoff()
    start = end - timedelta(hours=hours)
    skill_id = request.query_params.get("skill_id")
    unit = "minute" if period == "1h" else "hour"

    with connection.cursor() as cur:
        if not bluesky_table_exists(cur):
            return Response({"period": period, "as_of": end, "results": []})

        cur.execute(
            """
            SELECT date_trunc(%s, m.window_start AT TIME ZONE 'UTC')
                       AT TIME ZONE 'UTC' AS bucket,
                   s.id, s.name, SUM(m.mention_count)
            FROM bluesky_skill_mention m
            JOIN skill s ON s.id = m.skill_id
            WHERE m.window_size = '1m'
              AND m.window_start >= %s AND m.window_start < %s
              AND (%s = '' OR s.id::text = %s)
            GROUP BY 1, s.id, s.name
            ORDER BY 1, s.id
        """,
            [unit, start, end, skill_id or "", skill_id or ""],
        )
        rows = cur.fetchall()

    return Response(
        {
            "period": period,
            "as_of": end,
            "results": [
                {"time": t, "skill_id": str(s), "name": n, "mention_count": int(c)}
                for t, s, n, c in rows
            ],
        }
    )
