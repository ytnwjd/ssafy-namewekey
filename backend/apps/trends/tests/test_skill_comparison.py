import json
from datetime import UTC, datetime, timedelta

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Classroom, User
from apps.jobs.models import JobPosting, JobPostingSkill
from apps.profiles.models import Skill, UserSkill

pytestmark = pytest.mark.django_db
URL = "/api/v1/trends/skills/comparison/"


@pytest.fixture
def sample(tmp_path, monkeypatch):
    now = datetime(2026, 12, 21, 4, 0, 59, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    room = Classroom.objects.create(name="trend-test", cohort=99, region="대전", class_number=97)
    other = Classroom.objects.create(name="trend-other", cohort=99, region="대전", class_number=98)

    def member(label, classroom, status=User.Status.APPROVED, active=True):
        return User.objects.create_user(
            email=f"{label}@trends.example",
            name=label,
            password="test-pass123",
            classroom=classroom,
            status=status,
            is_active=active,
            terms_agreed_at=now,
        )

    owner = member("owner", room)
    peer = member("peer", room)
    excluded = [
        member("pending", room, User.Status.PENDING),
        member("inactive", room, active=False),
        member("other", other),
    ]
    python, _ = Skill.objects.update_or_create(
        slug="python", defaults={"name": "Python", "category": "language"}
    )
    kafka, _ = Skill.objects.update_or_create(
        slug="kafka", defaults={"name": "Kafka", "category": "messaging"}
    )
    for user in [owner, *excluded]:
        UserSkill.objects.create(user=user, skill=python, level=2)
    UserSkill.objects.create(user=peer, skill=python, level=0)
    UserSkill.objects.create(user=peer, skill=kafka, level=1)

    for label, posted, deadline, always, source, skill, required in [
        ("open", -1, 1, False, "synthetic", python, True),
        ("preferred", -1, 1, False, "saramin", python, False),
        ("no-deadline", -1, None, False, "saramin", kafka, False),
        ("always", -3, -1, True, "saramin", kafka, True),
        ("expired", -3, -1, False, "saramin", python, True),
        ("future", 1, 2, False, "saramin", python, True),
    ]:
        job = JobPosting.objects.create(
            source=source,
            source_id=f"trends-{label}",
            url="https://example.com/job",
            company_name_raw="Test",
            title=label,
            career_type="any",
            posted_at=now + timedelta(days=posted),
            deadline_at=now + timedelta(days=deadline) if deadline is not None else None,
            is_always_open=always,
        )
        JobPostingSkill.objects.create(job_posting=job, skill=skill, is_required=required)

    # Transaction-local table; does not rely on the optional collector creating it.
    end = now.replace(second=0, microsecond=0) - timedelta(minutes=5)
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TEMP TABLE bluesky_skill_mention (
                skill_id bigint, window_start timestamptz, window_size text, mention_count bigint
            ) ON COMMIT DROP
            """
        )
        cursor.executemany(
            "INSERT INTO bluesky_skill_mention VALUES (%s, %s, %s, %s)",
            [
                (python.pk, end - timedelta(minutes=1), "1m", 8),
                (kafka.pk, end - timedelta(minutes=2), "1m", 2),
                (python.pk, end, "1m", 99),
                (python.pk, end - timedelta(days=2), "1m", 99),
                (python.pk, end - timedelta(minutes=1), "1h", 99),
            ],
        )
    path = tmp_path / "snapshot.json"
    path.write_text(
        json.dumps(
            {
                "end": now.isoformat(),
                "total": 100,
                "unknown": 20,
                "languages": [
                    {"language": "Python", "events": 60, "previous": 40, "change": 50},
                    {"language": "Kafka", "events": 20, "previous": 20, "change": 0},
                ],
                "repos": [],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("GH_SNAPSHOT", str(path))
    client = APIClient()
    client.force_authenticate(user=owner)
    return client, owner


def test_skill_comparison(sample):
    client, _ = sample
    response = client.get(URL)
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["code"] == "SUCCESS"
    data = body["data"]
    assert data["market"]["total"] == 4
    assert data["market"]["synthetic_count"] == 1
    assert data["classroom"]["total"] == 2
    assert data["bluesky"]["total"] == 10
    assert data["bluesky"]["status"] == "available"
    assert data["github"]["total"] == 100
    assert data["github"]["unknown"] == 20
    assert data["github"]["unmapped"] == 20
    rows = {row["slug"]: row for row in data["results"]}
    assert rows["python"]["market_count"] == 2
    assert rows["python"]["class_count"] == 1
    assert rows["python"]["bluesky_count"] == 8
    assert rows["python"]["github_count"] == 60
    assert rows["kafka"]["market_count"] == 2
    assert rows["kafka"]["class_count"] == 1
    assert rows["kafka"]["github_count"] is None
    assert rows["kafka"]["bluesky_count"] == 2


def test_no_class_and_missing_snapshot(sample, monkeypatch):
    client, user = sample
    user.classroom = None
    user.save(update_fields=["classroom"])
    user.refresh_from_db()
    assert user.classroom_id is None
    client.force_authenticate(user=user)
    monkeypatch.setenv("GH_SNAPSHOT", "/nonexistent/trends-snapshot.json")
    data = client.get(URL).json()["data"]
    assert data["classroom"]["status"] == "unavailable"
    assert data["classroom"]["total"] is None
    assert data["github"]["status"] == "unavailable"
    assert all(
        row["class_count"] is None and row["github_count"] is None for row in data["results"]
    )


def test_bluesky_status(sample):
    client, _ = sample
    response = client.get("/api/v1/trends/bluesky/status/")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "available"
    assert data["latest_bucket"] is not None
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM bluesky_skill_mention")
    assert client.get("/api/v1/trends/bluesky/status/").json()["data"]["status"] == "empty"


def test_authentication_required():
    assert APIClient().get(URL).status_code == 401
