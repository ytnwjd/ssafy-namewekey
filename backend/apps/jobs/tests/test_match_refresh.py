"""마이페이지에서 보유 기술 · 희망 직군을 바꾸면 매칭 점수를 바로 다시 계산한다.

- 계산 대상: 게시됐고 마감되지 않은 공고 (상시 채용 · 마감일 없음 포함)
- 다시 계산하는 때: 기술 추가 · 숙련도 변경 · 삭제, 희망 직군 변경 (성공했을 때만)
- 다시 계산이 실패해도 프로필 저장은 그대로 성공한다
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.jobs import matching
from apps.jobs.models import JobMatchScore, JobPosting, JobPostingSkill
from apps.profiles.models import JobRole, Skill, UserSkill
from apps.profiles.serializers import MyProfileUpdateSerializer
from apps.profiles.tests.test_my_profile_api import classroom, client_for, make_user  # noqa: F401
from apps.profiles.views import MAX_SKILLS

pytestmark = pytest.mark.django_db

SKILLS = "/api/v1/users/me/skills/"
PROFILE = "/api/v1/users/me/profile/"
PROFILE_FIELDS = MyProfileUpdateSerializer().fields


def skill(slug):
    found, _ = Skill.objects.get_or_create(
        slug=slug, defaults={"name": slug.title(), "category": Skill.Category.DEVOPS}
    )
    return found


def make_posting(source_id, skills=(), roles=("test-devops",), **kwargs):
    """skills: [(slug, 필수 여부)]. 기본은 오늘 게시 · 30일 뒤 마감."""
    now = timezone.now()
    kwargs.setdefault("posted_at", now)
    kwargs.setdefault("deadline_at", now + timedelta(days=30))
    posting = JobPosting.objects.create(
        source_id=source_id,
        url="https://example.com/job",
        company_name_raw="가상기업",
        title=f"공고 {source_id}",
        career_type="new",
        job_roles=list(roles),
        **kwargs,
    )
    for slug, required in skills:
        JobPostingSkill.objects.create(job_posting=posting, skill=skill(slug), is_required=required)
    return posting


def match(user, posting):
    return JobMatchScore.objects.get(user=user, job_posting=posting)


def give(user, slug, level):
    UserSkill.objects.create(user=user, skill=skill(slug), level=level)


@pytest.fixture
def me(classroom):  # noqa: F811
    return make_user("홍길동", classroom)


@pytest.fixture
def posting():
    """필수 기술이 test-docker 하나인 DevOps 공고."""
    return make_posting("devops", [("test-docker", True)])


@pytest.fixture
def calls(monkeypatch):
    """다시 계산을 부른 기록 (실제 계산은 하지 않는다)."""
    recorded = []
    monkeypatch.setattr(matching, "refresh_user_matches", lambda user: recorded.append(user.pk))
    return recorded


# ---- 계산 대상과 점수 ----


def test_refresh_user_matches_saves_current_profile(me, posting):
    assert matching.refresh_user_matches(me) == 1

    found = match(me, posting)
    assert (found.score, found.matched_skill_slugs, found.missing_skill_slugs) == (
        0,
        [],
        ["test-docker"],
    )


def test_refresh_targets_only_open_published_postings(me):
    now = timezone.now()
    open_ = make_posting("open")
    always = make_posting("always", is_always_open=True, deadline_at=now - timedelta(days=1))
    no_deadline = make_posting("no-deadline", deadline_at=None)
    closed = make_posting("closed", deadline_at=now - timedelta(days=1))
    future = make_posting("future", posted_at=now + timedelta(days=1))

    assert matching.refresh_user_matches(me) == 3

    scored = set(JobMatchScore.objects.filter(user=me).values_list("job_posting_id", flat=True))
    assert scored == {open_.id, always.id, no_deadline.id}
    assert closed.id not in scored and future.id not in scored


def test_refresh_updates_existing_row_instead_of_adding(me, posting):
    matching.refresh_user_matches(me)
    first = match(me, posting).computed_at
    give(me, "test-docker", UserSkill.Level.PROFICIENT)

    matching.refresh_user_matches(me)

    assert JobMatchScore.objects.filter(user=me).count() == 1
    found = match(me, posting)
    assert found.score == 80 and found.computed_at >= first


@pytest.mark.parametrize(
    ("levels", "expected"),
    [
        # '경험 없음'(0)은 보유가 아니라 부족 기술로 센다
        ({"test-docker": 0}, (0, [], ["test-aws", "test-docker"])),
        # 필수(가중치 2) 숙련 + 우대(가중치 1) 없음 → 80 × 4/6 = 53
        ({"test-docker": 2}, (53, ["test-docker"], ["test-aws"])),
        # 우대만 미숙 → 80 × 1/6 = 13
        ({"test-aws": 1}, (13, ["test-aws"], ["test-docker"])),
        ({"test-docker": 2, "test-aws": 2}, (80, ["test-aws", "test-docker"], [])),
    ],
)
def test_refresh_weights_required_and_preferred_skills(me, levels, expected):
    posting = make_posting("weights", [("test-docker", True), ("test-aws", False)])
    for slug, level in levels.items():
        give(me, slug, level)

    matching.refresh_user_matches(me)

    found = match(me, posting)
    assert (found.score, found.matched_skill_slugs, found.missing_skill_slugs) == expected


def test_posting_without_skills_scores_only_role_bonus(me):
    posting = make_posting("no-skills")
    role, _ = JobRole.objects.get_or_create(
        slug="test-devops", defaults={"name": "테스트 데브옵스"}
    )
    me.desired_roles.create(job_role=role, priority=1)

    matching.refresh_user_matches(me)

    found = match(me, posting)
    assert (found.score, found.is_role_matched, found.missing_skill_slugs) == (20, True, [])


def test_refresh_does_not_touch_other_users(me, posting, classroom):  # noqa: F811
    other = make_user("김철수", classroom)
    matching.refresh_user_matches(other)
    before = match(other, posting).computed_at
    give(me, "test-docker", 2)

    matching.refresh_user_matches(me)

    assert match(other, posting).computed_at == before
    assert match(other, posting).score == 0


def test_refresh_query_count_does_not_grow_with_postings(me):
    def queries(count):
        for index in range(count):
            make_posting(f"bulk-{count}-{index}", [("test-docker", True), ("test-aws", False)])
        with CaptureQueriesContext(connection) as captured:
            matching.refresh_user_matches(me)
        return len(captured)

    assert queries(2) == queries(10)


# ---- 마이페이지 API에서 다시 계산 (커밋 뒤에 돈다) ----


@pytest.fixture
def api(django_capture_on_commit_callbacks):
    """요청을 보내고, 커밋 뒤에 예약된 콜백(점수 다시 계산)까지 실행한다."""

    def send(user, method, path, body=None):
        with django_capture_on_commit_callbacks(execute=True):
            return getattr(client_for(user), method)(path, body, format="json")

    return send


def test_skill_add_change_delete_refresh_score(me, posting, api):
    matching.refresh_user_matches(me)

    # 필수(가중치 2) 하나를 '미숙'으로 채우면 80 × 2/4 = 40점
    assert api(me, "post", SKILLS, {"skill_slug": "test-docker", "level": 1}).status_code == 201
    found = match(me, posting)
    assert (found.score, found.matched_skill_slugs, found.missing_skill_slugs) == (
        40,
        ["test-docker"],
        [],
    )

    assert api(me, "patch", f"{SKILLS}test-docker/", {"level": 2}).status_code == 200
    assert match(me, posting).score == 80

    assert api(me, "delete", f"{SKILLS}test-docker/").status_code == 200
    assert match(me, posting).score == 0


def test_refresh_runs_only_after_commit(me, posting, django_capture_on_commit_callbacks):
    give(me, "test-docker", 1)
    matching.refresh_user_matches(me)
    before = match(me, posting).computed_at

    # 실패한 삭제(내 기술이 아님)는 계산을 예약하지 않는다
    with django_capture_on_commit_callbacks() as callbacks:
        assert client_for(me).delete(f"{SKILLS}test-aws/").status_code == 404
    assert callbacks == []

    # 성공한 삭제는 커밋 뒤 계산을 하나 예약하고, 커밋 전에는 점수가 그대로다
    with django_capture_on_commit_callbacks() as callbacks:
        assert client_for(me).delete(f"{SKILLS}test-docker/").status_code == 200
    assert len(callbacks) == 1
    assert (match(me, posting).score, match(me, posting).computed_at) == (40, before)

    callbacks[0]()
    found = match(me, posting)
    assert found.score == 0 and found.computed_at > before


def test_first_skill_creates_scores_for_user_without_any(me, posting, api):
    # 한 번도 계산된 적 없는 사용자도 기술을 넣으면 점수가 생긴다
    assert not JobMatchScore.objects.filter(user=me).exists()

    api(me, "post", SKILLS, {"skill_slug": "test-docker", "level": 2})

    assert match(me, posting).score == 80


def test_job_detail_and_recommendations_show_new_score(me, posting, api):
    role, _ = JobRole.objects.get_or_create(
        slug="test-devops", defaults={"name": "테스트 데브옵스"}
    )
    me.desired_roles.create(job_role=role, priority=1)

    matching.refresh_user_matches(me)

    client = client_for(me)

    # 희망 직군만 일치하고 보유 기술이 없으면 추천하지 않는다.
    detail = client.get(f"/api/v1/jobs/{posting.id}/").json()["data"]
    assert detail["match_score"] == 20
    recommended = client.get("/api/v1/jobs/recommended/").json()["data"]["results"]
    assert recommended == []

    # 기술을 추가하면 매칭 점수가 갱신되고 추천 대상이 된다.
    assert api(me, "post", SKILLS, {"skill_slug": "test-docker", "level": 2}).status_code == 201

    detail = client.get(f"/api/v1/jobs/{posting.id}/").json()["data"]
    assert (detail["match_score"], detail["missing_skill_slugs"]) == (100, [])
    recommended = client.get("/api/v1/jobs/recommended/").json()["data"]["results"]
    assert [(job["id"], job["match_score"]) for job in recommended] == [(posting.id, 100)]

    # 기술 점수가 충분하더라도 희망 직군이 다르면 추천하지 않는다.
    JobRole.objects.get_or_create(slug="test-backend", defaults={"name": "테스트 백엔드"})
    assert api(me, "patch", PROFILE, {"desired_roles": ["test-backend"]}).status_code == 200

    detail = client.get(f"/api/v1/jobs/{posting.id}/").json()["data"]
    assert (detail["match_score"], detail["missing_skill_slugs"]) == (80, [])
    recommended = client.get("/api/v1/jobs/recommended/").json()["data"]["results"]
    assert recommended == []


def test_desired_role_change_refreshes_role_bonus(me, posting, api):
    # 희망 직군은 비울 수 없어서(최소 1개) 다른 직군으로 바꿔 가산점이 빠지는지 본다
    JobRole.objects.get_or_create(slug="test-devops", defaults={"name": "테스트 데브옵스"})
    JobRole.objects.get_or_create(slug="test-backend", defaults={"name": "테스트 백엔드"})
    matching.refresh_user_matches(me)

    assert api(me, "patch", PROFILE, {"desired_roles": ["test-devops"]}).status_code == 200
    assert (match(me, posting).score, match(me, posting).is_role_matched) == (20, True)

    assert api(me, "patch", PROFILE, {"desired_roles": ["test-backend"]}).status_code == 200
    assert (match(me, posting).score, match(me, posting).is_role_matched) == (0, False)


@pytest.mark.parametrize(
    ("body", "refreshed"),
    [
        ({"desired_roles": ["test-devops"]}, True),
        ({"headline": "백엔드 지망생"}, False),
        ({"github_url": "https://github.com/example"}, False),
        ({"is_demo_consented": True}, False),
    ],
)
def test_only_match_fields_refresh_on_profile_patch(me, posting, api, body, refreshed):
    JobRole.objects.get_or_create(slug="test-devops", defaults={"name": "테스트 데브옵스"})
    matching.refresh_user_matches(me)
    before = match(me, posting).computed_at

    assert api(me, "patch", PROFILE, body).status_code == 200

    assert (match(me, posting).computed_at > before) is refreshed
    assert set(body) <= set(PROFILE_FIELDS)
    assert (set(body) <= matching.MATCH_PROFILE_FIELDS) is refreshed


def test_failed_skill_requests_do_not_refresh(me, posting, api, calls):
    assert api(me, "post", SKILLS, {"skill_slug": "test-docker", "level": 1}).status_code == 201
    calls.clear()

    # 중복 추가 409, 없는 기술 · 잘못된 숙련도 400, 내 기술이 아닌 것 404, 없는 직군 400
    assert api(me, "post", SKILLS, {"skill_slug": "test-docker", "level": 1}).status_code == 409
    assert api(me, "post", SKILLS, {"skill_slug": "no-such", "level": 1}).status_code == 400
    assert api(me, "patch", f"{SKILLS}test-docker/", {"level": 9}).status_code == 400
    assert api(me, "patch", f"{SKILLS}test-aws/", {"level": 1}).status_code == 404
    assert api(me, "delete", f"{SKILLS}test-aws/").status_code == 404
    assert api(me, "patch", PROFILE, {"desired_roles": ["no-such-role"]}).status_code == 400
    assert calls == []


def test_skill_limit_does_not_refresh(me, api, calls):
    for index in range(MAX_SKILLS):
        give(me, f"limit-{index}", 1)

    response = api(me, "post", SKILLS, {"skill_slug": "test-docker", "level": 1})

    assert response.status_code == 400
    assert calls == []


def test_user_without_class_still_refreshes(posting, api):
    root = make_user("관리자", role=User.Role.ROOT)

    response = api(root, "post", SKILLS, {"skill_slug": "test-docker", "level": 2})

    assert response.status_code == 201
    assert match(root, posting).score == 80


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("post", SKILLS, {"skill_slug": "test-docker", "level": 1}, 201),
        ("patch", f"{SKILLS}test-old/", {"level": 2}, 200),
        ("delete", f"{SKILLS}test-old/", None, 200),
        ("patch", PROFILE, {"desired_roles": ["test-devops"]}, 200),
    ],
)
def test_refresh_failure_keeps_profile_change(
    me, posting, api, monkeypatch, caplog, method, path, body, status
):
    give(me, "test-old", 1)
    JobRole.objects.get_or_create(slug="test-devops", defaults={"name": "테스트 데브옵스"})

    def broken(*args):
        raise RuntimeError("boom")

    # 점수 계산 자체가 실패해도 프로필 변경은 성공하고, 재시도용 로그가 남는다
    monkeypatch.setattr(matching, "score_posting", broken)

    response = api(me, method, path, body)

    assert response.status_code == status
    failed = [r for r in caplog.records if r.getMessage() == f"MATCH_REFRESH_FAILED user={me.pk}"]
    assert len(failed) == 1 and failed[0].exc_info is not None


def test_closed_posting_keeps_last_score_but_is_not_recommended(me, posting, api):
    # 마감된 공고의 점수는 지우지 않고(명령과 같은 정책) 추천 · 목록에서만 빠진다
    matching.refresh_user_matches(me)
    posting.deadline_at = timezone.now() - timedelta(days=1)
    posting.save(update_fields=["deadline_at"])

    api(me, "post", SKILLS, {"skill_slug": "test-docker", "level": 2})

    assert match(me, posting).score == 0
    recommended = client_for(me).get("/api/v1/jobs/recommended/").json()["data"]["results"]
    assert recommended == []


def test_refresh_saves_in_batches(me, monkeypatch):
    now = timezone.now()
    JobPosting.objects.bulk_create(
        JobPosting(
            source_id=f"many-{index}",
            url="https://example.com/job",
            company_name_raw="가상기업",
            title=f"공고 {index}",
            career_type="new",
            posted_at=now,
            deadline_at=now + timedelta(days=30),
        )
        for index in range(1001)
    )
    sizes = []
    save = matching._save
    monkeypatch.setattr(matching, "_save", lambda batch: (sizes.append(len(batch)), save(batch)))

    assert matching.refresh_user_matches(me) == 1001

    assert sizes == [500, 500, 1]
    assert JobMatchScore.objects.filter(user=me).count() == 1001


def test_prep_plan_current_score_matches_stored_score(me, posting, monkeypatch):
    # 준비 플랜의 '현재 매칭률'과 저장된 점수가 같아야 화면이 어긋나지 않는다
    from apps.jobs import prep_plan

    give(me, "test-docker", 1)
    matching.refresh_user_matches(me)

    skills = prep_plan.posting_skills(posting)
    current = prep_plan.current_match(
        posting, skills, prep_plan.skill_levels(me), prep_plan.desired_roles(me)
    )
    assert current["score"] == match(me, posting).score == 40


# ---- 동시 요청 ----


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_two_skills_added_at_once_both_count(classroom):  # noqa: F811
    user = make_user("동시", classroom)
    posting = make_posting("both", [("test-docker", True), ("test-aws", True)])
    barrier = Barrier(2)

    def call(slug):
        try:
            barrier.wait(timeout=10)
            return client_for(user).post(SKILLS, {"skill_slug": slug, "level": 2}).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(call, ["test-docker", "test-aws"]))

    # 어느 쪽이 나중에 끝나도 마지막 계산은 두 기술을 모두 본다
    assert statuses == [201, 201]
    found = match(user, posting)
    assert (found.score, found.missing_skill_slugs) == (80, [])


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_same_user_refreshed_at_once_without_deadlock(classroom):  # noqa: F811
    user = make_user("동시계산", classroom)
    posting = make_posting("parallel", [("test-docker", True)])
    give(user, "test-docker", 2)
    barrier = Barrier(3)

    def call(_):
        try:
            barrier.wait(timeout=10)
            return matching.refresh_user_matches(User.objects.get(pk=user.pk))
        finally:
            connection.close()

    # 사용자 행 잠금으로 하나씩 돌아, 교착 · 시간 초과 없이 모두 끝나고 행은 하나만 남는다
    with ThreadPoolExecutor(3) as pool:
        assert list(pool.map(call, range(3), timeout=30)) == [1, 1, 1]
    assert JobMatchScore.objects.filter(user=user).count() == 1
    assert match(user, posting).score == 80


def test_refresh_reads_latest_profile_not_passed_instance(me, posting):
    # 넘겨받은 인스턴스에 예전 기술 목록이 캐시돼 있어도, 잠근 뒤 새로 읽은 값으로 계산한다
    stale = User.objects.prefetch_related("user_skills", "desired_roles").get(pk=me.pk)
    assert list(stale.user_skills.all()) == []
    give(me, "test-docker", 2)

    matching.refresh_user_matches(stale)

    assert match(me, posting).score == 80
