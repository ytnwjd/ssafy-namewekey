"""AI 준비 플랜 API 테스트 (GMS는 가짜로 바꾼다)."""

import pytest
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.jobs import prep_plan
from apps.jobs.models import JobPosting, JobPostingSkill
from apps.llm import client as llm_client
from apps.llm.models import LlmUsageLog
from apps.posts.tests.test_posts_api import client_for, make_user
from apps.profiles.models import Skill, UserSkill
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import create_personal_wiki

pytestmark = pytest.mark.django_db

FEATURE = LlmUsageLog.Feature.PREP_PLAN
USAGE = "/api/v1/jobs/prep-plan/usage/"
REPLY = {
    "steps": [
        {"skill": "docker", "tasks": "  Dockerfile 작성 ·   Compose로 띄우기 ", "weeks": 1},
        {"skill": "aws", "tasks": "EC2에 배포해 보기", "weeks": "2"},
    ],
    "comment": "필수 기술부터 채워요.",
}


def plan_url(posting):
    return f"/api/v1/jobs/{posting.id}/prep-plan/"


def wiki_url(posting):
    return f"/api/v1/jobs/{posting.id}/prep-plan/wiki/"


@pytest.fixture
def user():
    classroom = Classroom.objects.create(
        name="테스트 99기 서울 1반", cohort=99, region="서울", class_number=1
    )
    user = make_user("홍길동", classroom)
    create_personal_wiki(user)
    return user


@pytest.fixture
def posting(user):
    """필수 Django(보유) · Docker · AWS, 우대 Kafka인 공고."""
    skills = {
        slug: Skill.objects.create(slug=slug, name=name, category="backend")
        for slug, name in [
            ("django", "Django"),
            ("docker", "Docker"),
            ("aws", "AWS"),
            ("kafka", "Kafka"),
        ]
    }
    UserSkill.objects.create(user=user, skill=skills["django"], level=UserSkill.Level.PROFICIENT)
    company = Company.objects.create(name="핀테크 A사")
    posting = JobPosting.objects.create(
        source_id="prep-1",
        url="https://example.com/job",
        company=company,
        company_name_raw=company.name,
        title="백엔드 개발자 (신입)",
        career_type="new",
        posted_at=timezone.now(),
    )
    for slug, required in [("django", True), ("docker", True), ("aws", True), ("kafka", False)]:
        JobPostingSkill.objects.create(
            job_posting=posting, skill=skills[slug], is_required=required
        )
    return posting


def fake_llm(monkeypatch, content=None, error=None, calls=None):
    def chat_json(messages, *, max_tokens):
        if calls is not None:
            calls.append(messages)
        if error is not None:
            raise error
        return llm_client.ChatResult(
            content=REPLY if content is None else content,
            model="test-model",
            prompt_tokens=100,
            completion_tokens=50,
            latency_ms=900,
        )

    monkeypatch.setattr(llm_client, "chat_json", chat_json)


def statuses():
    return list(LlmUsageLog.objects.filter(feature=FEATURE).values_list("status", flat=True))


def test_parse_plan_keeps_only_missing_skills():
    content = {
        "steps": [
            {"skill": "django", "tasks": "보유 기술", "weeks": 1},
            {"skill": "terraform", "tasks": "공고에 없는 기술", "weeks": 1},
            {"skill": "docker", "tasks": "   ", "weeks": 1},
            {"skill": "docker", "tasks": "x" * 300, "weeks": 99},
            {"skill": "docker", "tasks": "중복", "weeks": 1},
            {"skill": "aws", "tasks": "기간이 이상함", "weeks": True},
            {"skill": "kafka", "tasks": "토픽 만들어 보기", "weeks": "0"},
            "단계가 아님",
        ],
        "comment": 3,
    }

    parsed = prep_plan.parse_plan(content, ["docker", "aws", "kafka"])

    assert parsed == {
        "steps": [
            {"skill": "docker", "tasks": "x" * prep_plan.TASKS_CHARS, "weeks": 8},
            {"skill": "kafka", "tasks": "토픽 만들어 보기", "weeks": 1},
        ],
        "comment": "",
    }


@pytest.mark.parametrize("skill", [["docker"], {"slug": "docker"}, None, 1])
def test_parse_plan_skips_steps_whose_skill_is_not_a_string(skill):
    content = {
        "steps": [
            {"skill": skill, "tasks": "기술이 문자열이 아님", "weeks": 1},
            {"skill": "aws", "tasks": "EC2에 배포해 보기", "weeks": 1},
        ]
    }

    parsed = prep_plan.parse_plan(content, ["docker", "aws"])

    assert [step["skill"] for step in parsed["steps"]] == ["aws"]


@pytest.mark.parametrize(
    "content", [{}, {"steps": "docker"}, {"steps": [{"skill": "terraform", "tasks": "a"}]}]
)
def test_parse_plan_without_usable_steps_is_none(content):
    assert prep_plan.parse_plan(content, ["docker"]) is None


def test_plan_returns_steps_and_expected_score(monkeypatch, user, posting):
    calls = []
    fake_llm(monkeypatch, calls=calls)
    client = client_for(user)

    response = client.post(plan_url(posting))

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["job"] == {
        "id": posting.id,
        "title": "백엔드 개발자 (신입)",
        "company": "핀테크 A사",
    }
    assert data["steps"] == [
        {
            "skill": {"slug": "docker", "name": "Docker", "required": True},
            "tasks": "Dockerfile 작성 · Compose로 띄우기",
            "weeks": 1,
        },
        {
            "skill": {"slug": "aws", "name": "AWS", "required": True},
            "tasks": "EC2에 배포해 보기",
            "weeks": 2,
        },
    ]
    assert data["comment"] == "필수 기술부터 채워요."
    # 가중치 7 중 Django(필수 · 숙련)만 → 23점, Docker · AWS를 '미숙'으로 채우면 46점
    assert data["score"] == {"current": 23, "expected": 46}
    assert data["usage"] == {"used": 1, "limit": prep_plan.DAILY_LIMIT}
    assert statuses() == [LlmUsageLog.Status.SUCCESS]
    # 부족 기술만 고를 수 있게 보내고, 보유 기술은 숙련도와 함께 보낸다
    prompt = calls[0][1]["content"]
    assert '"slug": "kafka", "name": "Kafka", "required": false' in prompt
    assert '"slug": "django"' not in prompt
    assert '{"skill": "Django", "level": "숙련"}' in prompt
    assert client.get(USAGE).json()["data"] == {"used": 1, "limit": prep_plan.DAILY_LIMIT}


def test_plan_without_missing_skills_does_not_call_llm(monkeypatch, user, posting):
    calls = []
    fake_llm(monkeypatch, calls=calls)
    JobPostingSkill.objects.filter(job_posting=posting).exclude(skill__slug="django").delete()

    response = client_for(user).post(plan_url(posting))

    assert response.status_code == 400
    assert response.json()["code"] == "PREP_PLAN_NOTHING_MISSING"
    assert calls == []
    assert statuses() == []


def test_plan_llm_error_is_502_and_not_counted(monkeypatch, user, posting):
    fake_llm(monkeypatch, error=llm_client.LlmError("LLM_TIMEOUT", status="timeout"))
    client = client_for(user)

    response = client.post(plan_url(posting))

    assert response.status_code == 502
    assert response.json()["code"] == "LLM_UNAVAILABLE"
    assert statuses() == [LlmUsageLog.Status.TIMEOUT]
    assert client.get(USAGE).json()["data"]["used"] == 0


def test_plan_with_only_unknown_skills_is_502(monkeypatch, user, posting):
    fake_llm(monkeypatch, content={"steps": [{"skill": "terraform", "tasks": "a", "weeks": 1}]})

    response = client_for(user).post(plan_url(posting))

    assert response.status_code == 502
    log = LlmUsageLog.objects.get(feature=FEATURE)
    assert (log.status, log.error_code) == ("failed", "LLM_BAD_RESPONSE")


@pytest.mark.parametrize(
    "step",
    [
        {"skill": ["docker"], "tasks": "a", "weeks": 1},
        {"skill": {"slug": "docker"}, "tasks": "a", "weeks": 1},
        # json.loads는 Infinity를 float으로 읽는다
        {"skill": "docker", "tasks": "a", "weeks": float("inf")},
    ],
)
def test_plan_with_malformed_step_is_502_and_not_counted(monkeypatch, user, posting, step):
    fake_llm(monkeypatch, content={"steps": [step]})
    client = client_for(user)

    response = client.post(plan_url(posting))

    assert response.status_code == 502
    assert response.json()["code"] == "LLM_UNAVAILABLE"
    log = LlmUsageLog.objects.get(feature=FEATURE)
    assert (log.status, log.error_code) == ("failed", "LLM_BAD_RESPONSE")
    assert client.get(USAGE).json()["data"]["used"] == 0


def test_plan_daily_limit(monkeypatch, user, posting):
    calls = []
    fake_llm(monkeypatch, calls=calls)
    LlmUsageLog.objects.bulk_create(
        LlmUsageLog(user=user, feature=FEATURE, model="m", status=LlmUsageLog.Status.SUCCESS)
        for _ in range(prep_plan.DAILY_LIMIT)
    )

    response = client_for(user).post(plan_url(posting))

    assert response.status_code == 429
    assert response.json()["code"] == "PREP_PLAN_LIMIT"
    assert calls == []


def test_plan_for_unknown_posting_is_404(monkeypatch, user):
    fake_llm(monkeypatch)

    assert client_for(user).post("/api/v1/jobs/999999/prep-plan/").status_code == 404


def test_add_plan_to_my_wiki(user, posting):
    steps = [
        {"skill": "docker", "tasks": "Compose로 띄우기", "weeks": 1},
        {"skill": "aws", "tasks": "EC2 배포", "weeks": 2},
    ]

    response = client_for(user).post(wiki_url(posting), {"steps": steps}, format="json")

    assert response.status_code == 201
    data = response.json()["data"]
    section = WikiSection.objects.get(pk=data["section_id"])
    assert section.document_id == data["document_id"] == WikiDocument.objects.get(owner=user).id
    assert section.parent.template_key == WikiSection.TemplateKey.JOB_STATUS
    assert section.heading == "준비 플랜: 핀테크 A사 · 백엔드 개발자 (신입)"
    assert section.body == (
        "1. **Docker** (1주) — Compose로 띄우기\n"
        "2. **AWS** (2주) — EC2 배포\n"
        "\n"
        "예상 기간 3주 · 플랜을 마치면 예상 매칭률 23% → 46%"
    )
    assert WikiRevision.objects.get(section=section).summary == "AI 준비 플랜 추가"


@pytest.mark.parametrize(
    "steps",
    [
        [{"skill": "terraform", "tasks": "공고에 없는 기술", "weeks": 1}],
        [
            {"skill": "docker", "tasks": "a", "weeks": 1},
            {"skill": "docker", "tasks": "b", "weeks": 1},
        ],
    ],
)
def test_add_plan_rejects_skills_outside_posting(user, posting, steps):
    response = client_for(user).post(wiki_url(posting), {"steps": steps}, format="json")

    assert response.status_code == 400
    assert response.json()["code"] == "PREP_PLAN_INVALID"
    assert not WikiSection.objects.filter(heading__startswith="준비 플랜").exists()


def test_add_plan_without_personal_wiki_is_400(posting):
    root = make_user("root", role=User.Role.ROOT)
    steps = [{"skill": "docker", "tasks": "a", "weeks": 1}]

    response = client_for(root).post(wiki_url(posting), {"steps": steps}, format="json")

    assert response.status_code == 400
    assert response.json()["code"] == "PREP_PLAN_NO_WIKI"
