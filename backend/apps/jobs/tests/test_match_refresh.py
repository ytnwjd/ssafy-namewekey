"""마이페이지에서 보유 기술 · 희망 직군을 바꾸면 매칭 점수를 바로 다시 계산한다."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.jobs import matching
from apps.jobs.models import JobMatchScore, JobPosting, JobPostingSkill
from apps.profiles.models import JobRole, Skill
from apps.profiles.tests.test_my_profile_api import classroom, client_for, make_user  # noqa: F401

pytestmark = pytest.mark.django_db

SKILLS = "/api/v1/users/me/skills/"
PROFILE = "/api/v1/users/me/profile/"


@pytest.fixture
def me(classroom):  # noqa: F811
    return make_user("홍길동", classroom)


@pytest.fixture
def posting():
    """필수 기술이 Docker 하나인 DevOps 공고."""
    docker, _ = Skill.objects.get_or_create(
        slug="test-docker", defaults={"name": "Test Docker", "category": Skill.Category.DEVOPS}
    )
    posting = JobPosting.objects.create(
        source_id="match-1",
        url="https://example.com/job",
        company_name_raw="가상기업",
        title="DevOps 엔지니어",
        career_type="new",
        job_roles=["test-devops"],
        posted_at=timezone.now(),
        deadline_at=timezone.now() + timedelta(days=30),
    )
    JobPostingSkill.objects.create(job_posting=posting, skill=docker, is_required=True)
    return posting


def match(user, posting):
    return JobMatchScore.objects.get(user=user, job_posting=posting)


def test_refresh_user_matches_saves_current_profile(me, posting):
    assert matching.refresh_user_matches(me) == 1

    found = match(me, posting)
    assert (found.score, found.matched_skill_slugs, found.missing_skill_slugs) == (
        0,
        [],
        ["test-docker"],
    )


def test_refresh_skips_closed_postings(me, posting):
    posting.deadline_at = timezone.now() - timedelta(days=1)
    posting.save(update_fields=["deadline_at"])

    assert matching.refresh_user_matches(me) == 0
    assert not JobMatchScore.objects.filter(user=me).exists()


def test_skill_add_change_delete_refresh_score(me, posting):
    matching.refresh_user_matches(me)
    client = client_for(me)

    # 필수(가중치 2) 하나를 '미숙'으로 채우면 80 × 2/4 = 40점
    assert client.post(SKILLS, {"skill_slug": "test-docker", "level": 1}).status_code == 201
    found = match(me, posting)
    assert (found.score, found.matched_skill_slugs, found.missing_skill_slugs) == (
        40,
        ["test-docker"],
        [],
    )

    assert client.patch(f"{SKILLS}test-docker/", {"level": 2}).status_code == 200
    assert match(me, posting).score == 80

    assert client.delete(f"{SKILLS}test-docker/").status_code == 200
    assert match(me, posting).score == 0


def test_desired_role_change_refreshes_role_bonus(me, posting):
    JobRole.objects.get_or_create(slug="test-devops", defaults={"name": "테스트 데브옵스"})
    matching.refresh_user_matches(me)

    response = client_for(me).patch(PROFILE, {"desired_roles": ["test-devops"]}, format="json")

    assert response.status_code == 200
    found = match(me, posting)
    assert (found.score, found.is_role_matched) == (20, True)


def test_profile_change_without_roles_does_not_refresh(me, posting, monkeypatch):
    calls = []
    monkeypatch.setattr(matching, "refresh_user_matches", lambda user: calls.append(user))

    response = client_for(me).patch(PROFILE, {"bio": "안녕하세요"}, format="json")

    assert response.status_code == 200
    assert calls == []


def test_refresh_failure_keeps_skill_saved(me, posting, monkeypatch):
    def broken(user):
        raise RuntimeError("boom")

    monkeypatch.setattr(matching, "refresh_user_matches", broken)

    response = client_for(me).post(SKILLS, {"skill_slug": "test-docker", "level": 1})

    assert response.status_code == 201
    assert me.user_skills.filter(skill__slug="test-docker").exists()
