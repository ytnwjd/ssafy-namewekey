from datetime import timedelta

from django.db import connection
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response


def cutoff():
    return timezone.now().replace(second=0, microsecond=0) - timedelta(minutes=5)


@api_view(["GET"])
def bluesky_rising(request):
    end = cutoff()
    middle = end - timedelta(hours=1)
    start = middle - timedelta(hours=1)

    with connection.cursor() as cur:
        cur.execute("""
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
        """, [middle, middle, start, end, middle, middle])
        rows = cur.fetchall()

    results = []
    for skill_id, name, current, previous in rows:
        current, previous = int(current), int(previous)
        results.append({
            "skill_id": str(skill_id),
            "name": name,
            "mention_count": current,
            "previous_count": previous,
            "change_count": current - previous,
            "growth_rate": round((current - previous) / previous * 100, 2)
            if previous else None,
            "is_new": previous == 0,
        })

    results.sort(key=lambda r: (
        -r["change_count"], -r["mention_count"], r["skill_id"]
    ))

    return Response({
        "as_of": end,
        "results": [{"rank": i, **r} for i, r in enumerate(results[:10], 1)],
    })


@api_view(["GET"])
def bluesky_mentions(request):
    period = request.query_params.get("period", "24h")
    hours = {"1h": 1, "24h": 24, "7d": 168}.get(period)

    if hours is None:
        return Response({"error": "Invalid period"}, status=400)

    end = cutoff()
    start = end - timedelta(hours=hours)
    skill_id = request.query_params.get("skill_id")
    unit = "minute" if period == "1h" else "hour"

    with connection.cursor() as cur:
        cur.execute("""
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
        """, [unit, start, end, skill_id or "", skill_id or ""])
        rows = cur.fetchall()

    return Response({
        "period": period,
        "as_of": end,
        "results": [
            {"time": t, "skill_id": str(s), "name": n, "mention_count": int(c)}
            for t, s, n, c in rows
        ],
    })
