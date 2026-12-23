"""채용 공고 검색, 추천, 스크랩 API 계약 및 회귀 테스트."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.jobs.models import (
    JobMatchScore,
    JobPosting,
    JobPostingSkill,
    JobScrap,
)
from apps.profiles.models import (
    JobRole,
    Skill,
    UserDesiredRole,
    UserSkill,
)

pytestmark = pytest.mark.django_db

JOBS = "/api/v1/jobs/"
RECOMMENDED = "/api/v1/jobs/recommended/"
LEGACY_RECOMMENDED = "/api/v1/jobs/recommendations/"
SCRAPS = "/api/v1/users/me/scraps/"
LEGACY_SCRAPS = "/api/v1/jobs/scraps/"


def client_for(user):
    """실제 JWT를 사용하는 API 클라이언트."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def response_data(response, expected_status=200):
    """HTTP 상태와 공통 응답 Envelope를 검증한다."""
    assert response.status_code == expected_status, response.content
    body = response.json()
    assert body["code"] == "SUCCESS"
    assert body["message"] is None
    return body["data"]


def get_page(client, url, **params):
    return response_data(client.get(url, params))


def get_rows(client, url, **params):
    return get_page(client, url, **params)["results"]


def detail_url(posting):
    return f"{JOBS}{posting.pk}/"


def scrap_url(posting):
    return f"{JOBS}{posting.pk}/scrap/"


@pytest.fixture
def users():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=99,
        region="대전",
        class_number=1,
        defaults={"name": "MR66 테스트반"},
    )

    return {
        key: User.objects.create_user(
            email=f"mr66-{key}@example.com",
            password="wekey-test-1234",
            name=f"테스트 {key}",
            status=User.Status.APPROVED,
            classroom=classroom,
            terms_agreed_at=timezone.now(),
        )
        for key in ("a", "b")
    }


@pytest.fixture
def api(users):
    return client_for(users["a"])


@pytest.fixture
def postings(users):
    now = timezone.now()

    categories = {
        "python": "language",
        "kafka": "messaging",
        "spark": "data",
        "java": "language",
        "spring": "backend",
    }

    skills = {
        slug: Skill.objects.get_or_create(
            slug=slug,
            defaults={"name": slug, "category": category},
        )[0]
        for slug, category in categories.items()
    }

    # ID, 등록일 차이, 마감일 차이, 상시 채용, 스킬, 점수
    definitions = [
        ("A", -1, 3, False, ["python", "kafka"], 90),
        ("B", -2, 1, False, ["python", "spark"], 70),
        ("C", -3, 7, False, ["java", "spring"], 40),
        ("D", -5, -1, False, ["python", "kafka"], 100),
        ("E", -4, -2, True, ["python", "kafka", "spark"], 80),
        ("F", -6, None, False, ["python"], 0),
        ("G", 1, 10, False, ["python", "kafka"], 95),
        ("H", -7, 5, False, ["java"], None),
    ]

    result = {}

    for key, posted, deadline, always, slugs, score in definitions:
        posting = JobPosting.objects.create(
            source="saramin",
            source_id=f"mr66-{key}",
            url=f"https://example.com/jobs/{key}",
            company_name_raw=f"MR66 Company {key}",
            title=f"MR66 Job {key}",
            description=f"MR66 contract test {key}",
            career_type="new" if key == "A" else "any",
            location="서울" if key == "A" else "대전",
            job_roles=["backend"] if key in ("A", "C") else ["data"],
            posted_at=now + timedelta(days=posted),
            deadline_at=(now + timedelta(days=deadline) if deadline is not None else None),
            is_always_open=always,
        )

        result[key] = posting

        for slug in slugs:
            JobPostingSkill.objects.create(
                job_posting=posting,
                skill=skills[slug],
                is_required=True,
            )

        if score is not None:
            JobMatchScore.objects.create(
                user=users["a"],
                job_posting=posting,
                score=score,
                matched_skill_slugs=slugs[:1],
                missing_skill_slugs=slugs[1:],
                is_role_matched=True,
                computed_at=now,
            )

    # 다른 사용자의 점수가 노출되지 않아야 한다.
    JobMatchScore.objects.create(
        user=users["b"],
        job_posting=result["H"],
        score=99,
        computed_at=now,
    )

    return result


@pytest.fixture
def scraps(users, postings):
    now = timezone.now()

    for index, key in enumerate(("A", "D", "E", "B", "F")):
        scrap = JobScrap.objects.create(
            user=users["a"],
            job_posting=postings[key],
            memo=f"memo-{key}",
        )
        JobScrap.objects.filter(pk=scrap.pk).update(created_at=now - timedelta(minutes=10 - index))

    JobScrap.objects.create(
        user=users["b"],
        job_posting=postings["C"],
        memo="private memo",
    )


def assert_order(rows, postings, keys):
    assert [row["id"] for row in rows] == [postings[key].pk for key in keys]


# 전체 공고 및 정렬


def test_default_list(api, postings):
    page = get_page(api, JOBS)
    assert page["count"] == 6
    assert_order(page["results"], postings, "ABCEFH")
    assert all(row["is_closed"] is False for row in page["results"])


@pytest.mark.parametrize(
    ("ordering", "expected"),
    [
        ("latest", "ABCEFH"),
        ("deadline", "BAHCFE"),
        ("match", "AEBCFH"),
    ],
)
def test_list_ordering(api, postings, ordering, expected):
    rows = get_rows(api, JOBS, ordering=ordering)
    assert_order(rows, postings, expected)


def test_match_score_zero_and_null(api, postings):
    rows = get_rows(api, JOBS, ordering="match")
    scores = {row["id"]: row["match_score"] for row in rows}

    assert scores[postings["F"].pk] == 0
    assert scores[postings["H"].pk] is None


def test_invalid_ordering(api, postings):
    response = api.get(JOBS, {"ordering": "-posted_at"})
    assert response.status_code == 400


# 검색 및 기술 필터


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"skill": "python"}, "ABEF"),
        ({"skills": "python,kafka"}, "AE"),
        ({"skills": "python,spark"}, "BE"),
        ({"skills": "python,python"}, "ABEF"),
        ({"skills": " python , kafka "}, "AE"),
        ({"skill": "python", "skills": "kafka"}, "AE"),
        ({"skills": "unknown-skill"}, ""),
        ({"q": "MR66 Job A"}, "A"),
        ({"q": "MR66 Company A"}, "A"),
        ({"location": "서울"}, "A"),
        ({"career_type": "new"}, "A"),
        ({"job_role": "backend"}, "AC"),
        (
            {
                "skills": "python,kafka",
                "location": "서울",
                "career_type": "new",
            },
            "A",
        ),
    ],
)
def test_search_filters(api, postings, params, expected):
    page = get_page(api, JOBS, **params)

    assert page["count"] == len(expected)
    assert_order(page["results"], postings, expected)


@pytest.mark.parametrize(
    "skills",
    [
        "",
        ",",
        "python,,kafka",
        "python,",
        "a" * 101,
        ",".join(f"skill-{i}" for i in range(21)),
    ],
)
def test_invalid_skills(api, postings, skills):
    response = api.get(JOBS, {"skills": skills})
    assert response.status_code == 400


# 마감 상태


@pytest.mark.parametrize(
    ("value", "expected", "closed"),
    [
        ("false", "ABCEFH", False),
        ("true", "D", True),
    ],
)
def test_closed_filter(api, postings, value, expected, closed):
    rows = get_rows(api, JOBS, is_closed=value)

    assert_order(rows, postings, expected)
    assert all(row["is_closed"] is closed for row in rows)


def test_invalid_closed_filter(api, postings):
    response = api.get(JOBS, {"is_closed": "invalid"})
    assert response.status_code == 400


@pytest.mark.parametrize("key", ["E", "F"])
def test_always_open_or_no_deadline(api, postings, key):
    data = response_data(api.get(detail_url(postings[key])))
    assert data["is_closed"] is False


def test_future_posting_excluded(api, postings):
    for url in (JOBS, RECOMMENDED):
        rows = get_rows(api, url)
        assert postings["G"].pk not in {row["id"] for row in rows}


# 추천 공고


@pytest.fixture
def recommendation_profiles(users, postings):
    """추천 테스트에서 사용할 사용자 기술 및 희망 직군."""

    for key, roles, slugs in (
        ("a", ("backend", "data"), ("python", "kafka")),
        ("b", ("data",), ("java",)),
    ):
        for slug in roles:
            role, _ = JobRole.objects.get_or_create(
                slug=slug,
                defaults={"name": slug},
            )

            UserDesiredRole.objects.create(
                user=users[key],
                job_role=role,
            )

        for slug in slugs:
            UserSkill.objects.create(
                user=users[key],
                skill=Skill.objects.get(slug=slug),
                level=UserSkill.Level.BEGINNER,
            )

    return users


def test_recommended_order_and_eligibility(api, postings, recommendation_profiles):
    rows = get_rows(api, RECOMMENDED)

    assert_order(rows, postings, "AEB")
    assert [row["match_score"] for row in rows] == [90, 80, 70]
    assert all(row["is_closed"] is False for row in rows)


def test_recommended_alias(api, postings, recommendation_profiles):
    assert get_page(api, RECOMMENDED) == get_page(api, LEGACY_RECOMMENDED)


def test_recommended_filters(api, postings, recommendation_profiles):
    rows = get_rows(api, RECOMMENDED, skills="python,kafka")
    assert_order(rows, postings, "AE")


def test_recommended_closed_filter(api, postings, recommendation_profiles):
    page = get_page(api, RECOMMENDED, is_closed="true")

    assert page["count"] == 0
    assert page["results"] == []


def test_recommended_user_isolation(users, postings, recommendation_profiles):
    rows = get_rows(client_for(users["b"]), RECOMMENDED)

    assert_order(rows, postings, "H")
    assert rows[0]["match_score"] == 99


@pytest.mark.parametrize(
    ("score", "eligible"),
    [(0, False), (59, False), (60, True), (100, True)],
)
def test_recommended_minimum_score(api, users, postings, recommendation_profiles, score, eligible):
    posting = postings["A"]

    JobMatchScore.objects.filter(user=users["a"], job_posting=posting).update(score=score)

    ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    assert (posting.pk in ids) is eligible


def test_recommended_excludes_role_mismatch(api, postings, recommendation_profiles):
    posting = postings["A"]
    posting.job_roles = ["mobile"]
    posting.save(update_fields=["job_roles"])

    ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    assert posting.pk not in ids


def test_recommended_excludes_no_owned_skill_overlap(api, postings, recommendation_profiles):
    posting = postings["A"]

    posting.posting_skills.all().delete()

    JobPostingSkill.objects.create(
        job_posting=posting,
        skill=Skill.objects.get(slug="java"),
        is_required=True,
    )

    ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    assert posting.pk not in ids


def test_recommended_excludes_zero_level_skills(api, users, postings, recommendation_profiles):
    UserSkill.objects.filter(user=users["a"]).update(level=0)

    assert get_page(api, RECOMMENDED)["count"] == 0


def test_recommended_excludes_insufficient_required_coverage(
    api, postings, recommendation_profiles
):
    posting = postings["A"]

    for slug in ("java", "spring", "spark"):
        JobPostingSkill.objects.create(
            job_posting=posting,
            skill=Skill.objects.get(slug=slug),
            is_required=True,
        )

    # 보유 2개 / 필수 5개 = 40%.
    ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    assert posting.pk not in ids


def test_recommended_accepts_exact_half_required_coverage(api, postings, recommendation_profiles):
    posting = postings["A"]

    for slug in ("java", "spring"):
        JobPostingSkill.objects.create(
            job_posting=posting,
            skill=Skill.objects.get(slug=slug),
            is_required=True,
        )

    # 보유 2개 / 필수 4개 = 50%.
    ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    assert posting.pk in ids


def test_recommended_accepts_preferred_only_match(api, postings, recommendation_profiles):
    posting = postings["A"]

    posting.posting_skills.all().update(is_required=False)

    ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    assert posting.pk in ids


def test_recommended_excludes_missing_skill_information(api, postings, recommendation_profiles):
    posting = postings["A"]
    posting.posting_skills.all().delete()

    ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    assert posting.pk not in ids


def test_recommended_excludes_empty_desired_roles(api, users, postings, recommendation_profiles):
    UserDesiredRole.objects.filter(user=users["a"]).delete()

    assert get_page(api, RECOMMENDED)["count"] == 0


def test_recommended_excludes_empty_user_skills(api, users, postings, recommendation_profiles):
    UserSkill.objects.filter(user=users["a"]).delete()

    assert get_page(api, RECOMMENDED)["count"] == 0


def test_recommended_filtering_precedes_pagination(api, postings, recommendation_profiles):
    page = get_page(api, RECOMMENDED, page_size=1)

    assert page["count"] == 3
    assert len(page["results"]) == 1
    assert page["results"][0]["id"] == postings["A"].pk


def test_recommendation_policy_does_not_hide_general_postings(
    api, postings, recommendation_profiles
):
    recommended_ids = {row["id"] for row in get_rows(api, RECOMMENDED)}

    general_ids = {row["id"] for row in get_rows(api, JOBS)}

    assert postings["F"].pk not in recommended_ids
    assert postings["F"].pk in general_ids


# 스크랩 목록


def test_scrap_default_order(api, postings, scraps):
    rows = get_rows(api, SCRAPS)

    assert_order(rows, postings, "FBEDA")
    assert all(row["is_scrapped"] is True for row in rows)


def test_scrap_created_at_order(api, postings, scraps):
    rows = get_rows(api, SCRAPS, ordering="-created_at")
    assert_order(rows, postings, "FBEDA")


def test_scrap_deadline_order(api, postings, scraps):
    rows = get_rows(api, SCRAPS, ordering="deadline_at")
    assert_order(rows, postings, "DBAFE")


def test_scrap_alias(api, postings, scraps):
    assert get_page(api, SCRAPS) == get_page(api, LEGACY_SCRAPS)


def test_invalid_scrap_order(api, postings, scraps):
    response = api.get(SCRAPS, {"ordering": "latest"})
    assert response.status_code == 400


def test_scrap_user_isolation(api, users, postings, scraps):
    rows = get_rows(api, SCRAPS)
    assert postings["C"].pk not in {row["id"] for row in rows}

    other_rows = get_rows(client_for(users["b"]), SCRAPS)
    assert_order(other_rows, postings, "C")
    assert other_rows[0]["memo"] == "private memo"


def test_closed_scrap_visible(api, postings, scraps):
    rows = get_rows(api, SCRAPS)

    row = next(row for row in rows if row["id"] == postings["D"].pk)

    assert row["is_closed"] is True
    assert row["memo"] == "memo-D"


# 상세 조회


def test_closed_posting_detail(api, postings):
    data = response_data(api.get(detail_url(postings["D"])))

    assert data["id"] == postings["D"].pk
    assert data["is_closed"] is True


def test_detail_match_reasons(api, postings):
    data = response_data(api.get(detail_url(postings["A"])))

    assert data["match_score"] == 90
    assert data["matched_skill_slugs"] == ["python"]
    assert data["missing_skill_slugs"] == ["kafka"]
    assert data["is_role_matched"] is True
    assert data["computed_at"] is not None

    assert [item["slug"] for item in data["required_skills"]] == [
        "kafka",
        "python",
    ]
    assert all(item["is_required"] for item in data["required_skills"])


def test_detail_without_match_score(api, postings):
    data = response_data(api.get(detail_url(postings["H"])))

    assert data["match_score"] is None
    assert data["matched_skill_slugs"] is None
    assert data["missing_skill_slugs"] is None


# 인증 및 스크랩 CRUD


@pytest.mark.parametrize(
    "url",
    [JOBS, RECOMMENDED, LEGACY_RECOMMENDED, SCRAPS, LEGACY_SCRAPS],
)
def test_authentication_required(url):
    assert APIClient().get(url).status_code == 401


def test_scrap_create_is_idempotent(api, users, postings):
    posting = postings["A"]
    url = scrap_url(posting)

    first = response_data(api.post(url), 201)
    second = response_data(api.post(url), 200)

    assert first["id"] == second["id"]
    assert JobScrap.objects.filter(user=users["a"], job_posting=posting).count() == 1

    detail = response_data(api.get(detail_url(posting)))
    assert detail["is_scrapped"] is True


def test_scrap_memo_and_delete(api, users, postings):
    posting = postings["A"]
    url = scrap_url(posting)

    response_data(api.post(url), 201)

    updated = response_data(api.patch(url, {"memo": "지원 준비"}, format="json"))
    assert updated["memo"] == "지원 준비"

    scrap = JobScrap.objects.get(user=users["a"], job_posting=posting)
    assert scrap.memo == "지원 준비"

    assert response_data(api.delete(url)) is None
    assert response_data(api.delete(url)) is None
    assert not JobScrap.objects.filter(pk=scrap.pk).exists()

    detail = response_data(api.get(detail_url(posting)))
    assert detail["is_scrapped"] is False


def test_scrap_memo_validation(api, postings):
    url = scrap_url(postings["A"])
    response_data(api.post(url), 201)

    response = api.patch(url, {"memo": "a" * 2001}, format="json")
    assert response.status_code == 400


def test_scrap_mutation_user_isolation(api, users, postings, scraps):
    posting = postings["C"]
    url = scrap_url(posting)

    response = api.patch(url, {"memo": "changed"}, format="json")
    assert response.status_code == 404

    assert response_data(api.delete(url)) is None

    other_scrap = JobScrap.objects.get(user=users["b"], job_posting=posting)
    assert other_scrap.memo == "private memo"


# 페이지네이션


def test_pagination(api, postings):
    pages = [get_page(api, JOBS, page=page, page_size=2) for page in (1, 2, 3)]

    assert all(page["count"] == 6 for page in pages)

    rows = [row for page in pages for row in page["results"]]

    assert_order(rows, postings, "ABCEFH")
    assert len({row["id"] for row in rows}) == 6
    assert pages[0]["previous"] is None
    assert pages[-1]["next"] is None


def test_pagination_stable_when_posted_at_ties(api, postings):
    JobPosting.objects.filter(pk__in=[postings["A"].pk, postings["B"].pk]).update(
        posted_at=postings["A"].posted_at
    )

    first = get_rows(api, JOBS, page=1, page_size=1)
    second = get_rows(api, JOBS, page=2, page_size=1)

    assert_order(first, postings, "B")
    assert_order(second, postings, "A")


# 기업 정보 계약


def test_detail_mapped_company(api, postings):
    posting = postings["A"]
    company = Company.objects.create(name="MR66 정규화 기업")

    posting.company = company
    posting.company_name_raw = "MR66 원본 기업명"
    posting.save(update_fields=["company", "company_name_raw"])

    data = response_data(api.get(detail_url(posting)))

    assert data["company"] == {
        "id": company.pk,
        "name": "MR66 정규화 기업",
    }
    assert data["company_name_raw"] == "MR66 원본 기업명"
    assert data["company_id"] == company.pk
    assert data["company_name"] == "MR66 원본 기업명"


def test_detail_unmapped_company(api, postings):
    posting = postings["A"]

    assert posting.company_id is None

    data = response_data(api.get(detail_url(posting)))

    assert "company" in data
    assert data["company"] is None
    assert data["company_id"] is None
    assert data["company_name_raw"] == posting.company_name_raw
    assert data["company_name"] == posting.company_name_raw


def test_company_contract_does_not_change_list(api, postings):
    posting = postings["A"]
    company = Company.objects.create(name="MR66 목록 검증 기업")

    posting.company = company
    posting.save(update_fields=["company"])

    rows = get_rows(api, JOBS)
    row = next(row for row in rows if row["id"] == posting.pk)

    assert row["company_id"] == company.pk
    assert row["company_name"] == posting.company_name_raw
    assert "company" not in row
    assert "company_name_raw" not in row


def test_refresh_matches_is_scoped_and_repeatable(users, postings):
    from django.core.management import call_command

    scores = JobMatchScore.objects.filter(user=users["a"])
    args = {"user_id": users["a"].pk}
    call_command("refresh_job_matches", **args)
    assert not scores.filter(job_posting=postings["H"]).exists()
    for _ in range(2):
        call_command("refresh_job_matches", save=True, **args)
        assert scores.get(job_posting=postings["H"]).score == 0
        assert scores.get(job_posting=postings["D"]).score == 100
        assert scores.get(job_posting=postings["G"]).score == 95
        assert JobMatchScore.objects.get(user=users["b"], job_posting=postings["H"]).score == 99


def test_refresh_dry_run_never_locks_user(users, postings, monkeypatch):
    from django.core.management import call_command

    def unexpected_lock(*args, **kwargs):
        pytest.fail("dry-run must not acquire a user row lock")

    monkeypatch.setattr(User.objects, "select_for_update", unexpected_lock)
    call_command("refresh_job_matches", user_id=users["a"].pk)


def test_refresh_all_continues_after_database_error(users, monkeypatch):
    from django.core.management import CommandError, call_command
    from django.db import DatabaseError

    from apps.jobs.management.commands import refresh_all_job_matches as command

    called = []

    def refresh(name, **kwargs):
        assert name == "refresh_job_matches"
        called.append(kwargs["user_id"])
        if kwargs["user_id"] == users["a"].pk:
            raise DatabaseError("fixture error")

    monkeypatch.setattr(command, "call_command", refresh)
    with pytest.raises(CommandError, match="일부 회원"):
        call_command("refresh_all_job_matches", save=True)
    assert called == [users["a"].pk, users["b"].pk]


def test_match_refresh_rechecks_profile_before_write(users, postings, monkeypatch):
    from django.core.management import CommandError, call_command

    from apps.jobs.management.commands.refresh_job_matches import Command
    from apps.profiles.models import UserSkill

    original = Command.save_matches
    skill = Skill.objects.create(slug="review-new-skill", name="검증", category="tool")

    def change_profile(self, user_id, levels, desired, batch):
        UserSkill.objects.create(user_id=user_id, skill=skill, level=1)
        return original(self, user_id, levels, desired, batch)

    monkeypatch.setattr(Command, "save_matches", change_profile)
    with pytest.raises(CommandError, match="프로필이 변경"):
        call_command("refresh_job_matches", user_id=users["a"].pk, save=True)
    assert not JobMatchScore.objects.filter(user=users["a"], job_posting=postings["H"]).exists()


def test_recommendation_required_group_counts_as_one(api, users, postings, recommendation_profiles):
    posting = postings["A"]
    posting.posting_skills.all().update(alternative_group=1)
    for slug in ("java", "spring", "spark"):
        JobPostingSkill.objects.create(
            job_posting=posting,
            skill=Skill.objects.get(slug=slug),
            is_required=True,
            alternative_group=2,
        )
    UserSkill.objects.filter(user=users["a"], skill__slug="kafka").delete()
    rows = {row["id"]: row for row in get_rows(api, RECOMMENDED)}
    assert posting.id in rows
    groups = rows[posting.id]["alternative_skill_groups"]
    assert groups[0]["skills"] == ["kafka", "python"]
    assert groups[1]["skills"] == ["java", "spark", "spring"]
    extra = Skill.objects.create(slug="test-group-extra", name="extra", category="backend")
    JobPostingSkill.objects.create(job_posting=posting, skill=extra, is_required=True)
    assert posting.id not in {row["id"] for row in get_rows(api, RECOMMENDED)}
