from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Classroom, User
from apps.jobs.models import JobPosting, JobPostingSkill
from apps.profiles.models import Skill

pytestmark = pytest.mark.django_db

URL = "/api/v1/trends/jobs/weekly-skills/"


@pytest.fixture
def sample(monkeypatch):
    now = datetime(2026, 12, 23, 7, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)

    room = Classroom.objects.create(
        name="weekly-trend-test",
        cohort=99,
        region="대전",
        class_number=95,
    )

    user = User.objects.create_user(
        email="weekly-trends@trends.example",
        name="Weekly Test",
        password="test-pass123",
        classroom=room,
        status=User.Status.APPROVED,
        is_active=True,
        terms_agreed_at=now,
    )

    skills = {}

    for slug in ["python", "sql", "docker", "go"]:
        skill, _ = Skill.objects.get_or_create(
            slug=slug,
            defaults={
                "name": slug.title(),
                "category": "language",
            },
        )
        skills[slug] = skill

    # Monday 00:00 KST = Sunday 15:00 UTC.
    current_start = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)

    first_start = current_start - timedelta(weeks=7)

    def posting(
        label,
        posted_at,
        skill_slugs,
        *,
        source="saramin",
        expired=False,
        required=True,
    ):
        job = JobPosting.objects.create(
            source=source,
            source_id=f"weekly-trends-{label}",
            url="https://example.com/job",
            company_name_raw="Test",
            title=label,
            career_type="any",
            posted_at=posted_at,
            deadline_at=now + timedelta(days=-1 if expired else 1),
        )

        for slug in skill_slugs:
            JobPostingSkill.objects.create(
                job_posting=job,
                skill=skills[slug],
                is_required=required,
            )

        return job

    posting(
        "current-boundary",
        current_start,
        ["python", "sql"],
        source="synthetic",
    )

    posting(
        "current-now",
        now,
        ["python"],
        required=False,
    )

    posting(
        "current-no-skills",
        now - timedelta(hours=1),
        [],
    )

    posting(
        "previous-boundary",
        current_start - timedelta(seconds=1),
        ["python", "docker"],
        expired=True,
    )

    posting(
        "previous",
        current_start - timedelta(days=3),
        ["sql", "docker", "go"],
    )

    posting(
        "first-boundary",
        first_start,
        ["sql"],
        expired=True,
    )

    posting(
        "outside-range",
        first_start - timedelta(seconds=1),
        ["python"],
    )

    posting(
        "future",
        now + timedelta(seconds=1),
        ["python"],
    )

    posting(
        "unknown-posted",
        None,
        ["python"],
    )

    client = APIClient()
    client.force_authenticate(user=user)

    return client


def test_weekly_skill_demand(sample):
    response = sample.get(URL)

    assert response.status_code == 200, response.content

    body = response.json()
    assert body["code"] == "SUCCESS"

    data = body["data"]
    weeks = data["weeks"]

    assert len(weeks) == 8

    assert weeks[0]["start_date"] == "2026-11-02"
    assert weeks[-1]["start_date"] == "2026-12-21"

    assert [week["total"] for week in weeks] == [1, 0, 0, 0, 0, 0, 2, 3]

    assert [week["is_partial"] for week in weeks] == [
        False,
        False,
        False,
        False,
        False,
        False,
        False,
        True,
    ]

    assert weeks[-1]["synthetic_count"] == 1

    assert [row["slug"] for row in data["series"]] == ["python", "sql", "docker"]

    series = {row["slug"]: row["points"] for row in data["series"]}

    assert series["python"][-1]["count"] == 2
    assert series["python"][-1]["rate"] == 66.7

    assert series["sql"][-1]["count"] == 1
    assert series["sql"][-1]["rate"] == 33.3

    assert series["docker"][-2]["count"] == 2
    assert series["docker"][-2]["rate"] == 100.0

    assert series["docker"][-1]["count"] == 0
    assert series["docker"][-1]["rate"] == 0.0

    for points in series.values():
        assert len(points) == 8

        # No postings is not an observed zero-percent rate.
        assert points[1]["rate"] is None

        assert [point["week_start"] for point in points] == [week["start_date"] for week in weeks]


def test_weekly_skill_demand_empty_market(sample):
    JobPosting.objects.all().delete()

    response = sample.get(URL)

    assert response.status_code == 200

    data = response.json()["data"]

    assert len(data["weeks"]) == 8
    assert data["series"] == []

    assert all(week["total"] == 0 and week["synthetic_count"] == 0 for week in data["weeks"])


def test_weekly_skill_demand_requires_authentication():
    assert APIClient().get(URL).status_code == 401
