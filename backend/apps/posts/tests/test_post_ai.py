"""자료 공유 AI 초안 · 태그 추천 API 테스트 (GMS는 가짜로 바꾼다)."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Classroom, User
from apps.llm import client as llm_client
from apps.llm.models import LlmUsageLog
from apps.posts.ai import parse_draft, parse_tags
from apps.posts.ai_views import DRAFT_DAILY_LIMIT, TAGS_DAILY_LIMIT
from apps.posts.models import Post
from apps.posts.tests.test_posts_api import client_for, make_user

pytestmark = pytest.mark.django_db

DRAFT = "/api/v1/posts/ai/draft/"
TAGS = "/api/v1/posts/ai/tags/"
USAGE = "/api/v1/posts/ai/usage/"

MEMO = "백준 1260 DFS와 BFS. 인접 리스트 정렬 안 해서 틀림. 방문 순서가 작은 번호부터라 정렬 필요."
DRAFT_REPLY = {
    "title": "  백준 1260 DFS와 BFS   풀이  ",
    "body": "## 문제 요약\n그래프 탐색\n\n## 풀이 접근\n인접 리스트를 정렬한다.",
    "tags": ["#BFS", "DFS", "bfs", "그래프 탐색", "x" * 31, 3, "백준", "정렬", "구현"],
}


@pytest.fixture
def users():
    """같은 반 작성자 · 친구, 다른 반 사용자, 반 없는 루트."""
    mine, other = (
        Classroom.objects.create(
            name=f"테스트 99기 서울 {n}반", cohort=99, region="서울", class_number=n
        )
        for n in (1, 2)
    )
    return {
        "author": make_user("author", mine),
        "friend": make_user("friend", mine),
        "stranger": make_user("stranger", other),
        "root": make_user("root", role=User.Role.ROOT),
    }


def fake_llm(monkeypatch, content=None, error=None, calls=None):
    def chat_json(messages, *, max_tokens):
        if calls is not None:
            calls.append({"messages": messages, "max_tokens": max_tokens})
        if error is not None:
            raise error
        return llm_client.ChatResult(
            content=content if content is not None else DRAFT_REPLY,
            model="test-model",
            prompt_tokens=100,
            completion_tokens=50,
            latency_ms=900,
        )

    monkeypatch.setattr(llm_client, "chat_json", chat_json)


def logs(feature):
    return list(LlmUsageLog.objects.filter(feature=feature).values_list("status", flat=True))


def test_parse_tags_cleans_model_output():
    # 앞의 # 제거, 대소문자 중복 · 공백 든 태그 · 30자 넘는 태그 · 문자열 아닌 값은 빼고 5개까지
    assert parse_tags(DRAFT_REPLY["tags"]) == ["BFS", "DFS", "백준", "정렬", "구현"]
    assert parse_tags("BFS") == []


@pytest.mark.parametrize(
    "content",
    [{}, {"title": "제목"}, {"title": "", "body": "본문"}, {"title": "제목", "body": "  "}],
)
def test_parse_draft_needs_title_and_body(content):
    assert parse_draft(content, 100) is None


def test_draft_fills_title_body_tags_without_saving(monkeypatch, users):
    calls = []
    fake_llm(monkeypatch, calls=calls)
    Post.objects.create(
        classroom=users["author"].classroom,
        author=users["friend"],
        category=Post.Category.CODING_TEST,
        title="이전 글",
        tags=["그래프", "BFS"],
    )

    response = client_for(users["author"]).post(
        DRAFT, {"category": "coding_test", "memo": MEMO}, format="json"
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["title"] == "백준 1260 DFS와 BFS 풀이"
    assert data["body"].startswith("## 문제 요약")
    assert data["tags"] == ["BFS", "DFS", "백준", "정렬", "구현"]
    assert data["usage"] == {"used": 1, "limit": DRAFT_DAILY_LIMIT}
    # 저장은 하지 않는다 (미리 있던 글 하나뿐)
    assert Post.objects.count() == 1
    assert logs(LlmUsageLog.Feature.POST_DRAFT) == [LlmUsageLog.Status.SUCCESS]
    # 종류별 틀 · 메모 · 반에서 쓰는 태그를 보낸다
    prompt = calls[0]["messages"][1]["content"]
    assert "문제 요약 / 풀이 접근" in prompt
    assert MEMO in prompt
    assert "그래프" in prompt and "BFS" in prompt


def test_draft_does_not_send_other_class_tags(monkeypatch, users):
    calls = []
    fake_llm(monkeypatch, calls=calls)
    Post.objects.create(
        classroom=users["stranger"].classroom,
        author=users["stranger"],
        category=Post.Category.TECH,
        title="다른 반",
        tags=["다른반태그"],
    )

    client_for(users["author"]).post(DRAFT, {"category": "tech", "memo": MEMO}, format="json")

    assert "다른반태그" not in calls[0]["messages"][1]["content"]


@pytest.mark.parametrize(
    "body",
    [
        {"category": "coding_test", "memo": "짧음"},
        {"category": "coding_test", "memo": "가" * 8001},
        {"category": "unknown", "memo": MEMO},
        {"memo": MEMO},
    ],
)
def test_draft_validates_input_without_calling_llm(monkeypatch, users, body):
    calls = []
    fake_llm(monkeypatch, calls=calls)

    response = client_for(users["author"]).post(DRAFT, body, format="json")

    assert response.status_code == 400
    assert calls == []
    assert logs(LlmUsageLog.Feature.POST_DRAFT) == []


def test_llm_error_is_502_and_not_counted(monkeypatch, users):
    fake_llm(monkeypatch, error=llm_client.LlmError("LLM_TIMEOUT", status="timeout"))
    client = client_for(users["author"])

    response = client.post(DRAFT, {"category": "tech", "memo": MEMO}, format="json")

    assert response.status_code == 502
    assert response.json()["code"] == "LLM_UNAVAILABLE"
    assert logs(LlmUsageLog.Feature.POST_DRAFT) == [LlmUsageLog.Status.TIMEOUT]
    assert client.get(USAGE).json()["data"]["draft"]["used"] == 0


def test_bad_llm_response_is_502_and_not_counted(monkeypatch, users):
    fake_llm(monkeypatch, content={"title": "제목만"})

    response = client_for(users["author"]).post(
        DRAFT, {"category": "tech", "memo": MEMO}, format="json"
    )

    assert response.status_code == 502
    log = LlmUsageLog.objects.get(feature=LlmUsageLog.Feature.POST_DRAFT)
    assert (log.status, log.error_code, log.prompt_tokens) == ("failed", "LLM_BAD_RESPONSE", 100)


def test_draft_daily_limit(monkeypatch, users):
    fake_llm(monkeypatch)
    user = users["author"]
    LlmUsageLog.objects.bulk_create(
        LlmUsageLog(
            user=user,
            feature=LlmUsageLog.Feature.POST_DRAFT,
            model="test-model",
            status=LlmUsageLog.Status.SUCCESS,
        )
        for _ in range(DRAFT_DAILY_LIMIT)
    )

    response = client_for(user).post(DRAFT, {"category": "tech", "memo": MEMO}, format="json")

    assert response.status_code == 429
    assert response.json()["code"] == "POST_AI_LIMIT"
    # 태그 추천 한도는 따로 센다
    tags = client_for(user).post(TAGS, {"title": "BFS 정리", "body": MEMO}, format="json")
    assert tags.status_code == 200


def test_tags_suggests_cleaned_tags(monkeypatch, users):
    calls = []
    fake_llm(monkeypatch, content={"tags": ["#그래프", "BFS", "그래프"]}, calls=calls)

    response = client_for(users["author"]).post(
        TAGS, {"title": "BFS 정리", "body": MEMO}, format="json"
    )

    assert response.status_code == 200
    assert response.json()["data"] == {
        "tags": ["그래프", "BFS"],
        "usage": {"used": 1, "limit": TAGS_DAILY_LIMIT},
    }
    assert "BFS 정리" in calls[0]["messages"][1]["content"]


def test_tags_without_usable_tags_is_502(monkeypatch, users):
    fake_llm(monkeypatch, content={"tags": ["공백 있는 태그"]})

    response = client_for(users["author"]).post(
        TAGS, {"title": "BFS 정리", "body": MEMO}, format="json"
    )

    assert response.status_code == 502
    assert logs(LlmUsageLog.Feature.POST_TAGS) == [LlmUsageLog.Status.FAILED]


def test_tags_needs_some_text(monkeypatch, users):
    fake_llm(monkeypatch)

    response = client_for(users["author"]).post(TAGS, {"title": "짧", "body": ""}, format="json")

    assert response.status_code == 400


def test_usage_counts_each_feature(monkeypatch, users):
    fake_llm(monkeypatch)
    client = client_for(users["author"])
    client.post(DRAFT, {"category": "tech", "memo": MEMO}, format="json")

    data = client.get(USAGE).json()["data"]

    assert data == {
        "draft": {"used": 1, "limit": DRAFT_DAILY_LIMIT},
        "tags": {"used": 0, "limit": TAGS_DAILY_LIMIT},
    }


def test_root_without_class_cannot_use(monkeypatch, users):
    calls = []
    fake_llm(monkeypatch, calls=calls)

    response = client_for(users["root"]).post(
        DRAFT, {"category": "tech", "memo": MEMO}, format="json"
    )

    assert response.status_code == 403
    assert calls == []


@pytest.mark.parametrize("url", [DRAFT, TAGS, USAGE])
def test_login_required(url):
    response = APIClient().get(url) if url == USAGE else APIClient().post(url, {}, format="json")

    assert response.status_code == 401
