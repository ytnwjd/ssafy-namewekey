from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Classroom, User
from apps.jobs.models import JobPosting, JobPostingSkill
from apps.profiles.models import JobRole, Skill

pytestmark = pytest.mark.django_db

URL = "/api/v1/trends/jobs/role-skills/"


@pytest.fixture
def sample(monkeypatch):
    now = datetime(2026, 12, 23, 7, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)

    classroom = Classroom.objects.create(
        name="role-trend-test",
        cohort=99,
        region="대전",
        class_number=96,
    )

    user = User.objects.create_user(
        email="role-test@trends.example",
        name="Role Test",
        password="test-pass123",
        classroom=classroom,
        status=User.Status.APPROVED,
        is_active=True,
        terms_agreed_at=now,
    )

    for index, slug in enumerate(["backend", "frontend", "mobile"]):
        JobRole.objects.update_or_create(
            slug=slug,
            defaults={
                "name": f"QA {slug}",
                "sort_order": index,
                "saramin_codes": [],
            },
        )

    skills = {}

    for slug in [
        "python",
        "docker",
        "sql",
        "git",
        "react",
        "java",
        "go",
    ]:
        skill, _ = Skill.objects.get_or_create(
            slug=slug,
            defaults={
                "name": slug.title(),
                "category": "language",
            },
        )
        skills[slug] = skill

    def posting(
        label,
        roles,
        skill_slugs,
        *,
        posted=-1,
        deadline=1,
        always=False,
        source="saramin",
        required=True,
    ):
        job = JobPosting.objects.create(
            source=source,
            source_id=f"role-trends-{label}",
            url="https://example.com/job",
            company_name_raw="Test",
            title=label,
            career_type="any",
            job_roles=roles,
            posted_at=(now + timedelta(days=posted) if posted is not None else None),
            deadline_at=(now + timedelta(days=deadline) if deadline is not None else None),
            is_always_open=always,
        )

        for slug in skill_slugs:
            JobPostingSkill.objects.create(
                job_posting=job,
                skill=skills[slug],
                is_required=required,
            )

        return job

    posting(
        "multi-role",
        ["backend", "backend", "frontend"],
        ["python", "docker"],
        source="synthetic",
    )

    posting(
        "required-and-preferred",
        ["backend"],
        ["python", "sql", "git", "react", "java", "go"],
        required=False,
    )

    posting("no-skills", ["backend"], [])

    posting(
        "open-ended",
        ["backend"],
        ["python"],
        deadline=None,
    )

    posting(
        "always",
        ["frontend"],
        ["docker"],
        deadline=-1,
        always=True,
    )

    posting(
        "expired",
        ["backend"],
        ["python"],
        deadline=-1,
    )

    posting(
        "scheduled",
        ["backend"],
        ["python"],
        posted=1,
        deadline=2,
    )

    posting(
        "unknown-posted",
        ["backend"],
        ["python"],
        posted=None,
    )

    posting(
        "unclassified",
        [],
        ["python"],
    )

    client = APIClient()
    client.force_authenticate(user=user)

    return client


def test_role_skill_demand(sample):
    response = sample.get(URL)

    assert response.status_code == 200, response.content

    body = response.json()
    assert body["code"] == "SUCCESS"

    roles = {role["slug"]: role for role in body["data"]["results"]}

    backend = roles["backend"]

    assert backend["total"] == 4
    assert backend["synthetic_count"] == 1
    assert len(backend["skills"]) == 5

    assert [(skill["slug"], skill["count"]) for skill in backend["skills"]] == [
        ("python", 3),
        ("docker", 1),
        ("git", 1),
        ("go", 1),
        ("java", 1),
    ]

    frontend = roles["frontend"]

    assert frontend["total"] == 2
    assert frontend["synthetic_count"] == 1

    assert [(skill["slug"], skill["count"]) for skill in frontend["skills"]] == [
        ("docker", 2),
        ("python", 1),
    ]

    mobile = roles["mobile"]

    assert mobile["total"] == 0
    assert mobile["synthetic_count"] == 0
    assert mobile["skills"] == []


def test_role_skill_demand_empty_market(sample):
    JobPosting.objects.all().delete()

    response = sample.get(URL)

    assert response.status_code == 200

    results = response.json()["data"]["results"]

    assert results
    assert all(
        role["total"] == 0 and role["synthetic_count"] == 0 and role["skills"] == []
        for role in results
    )


def test_role_skill_demand_authentication_required():
    assert APIClient().get(URL).status_code == 401
