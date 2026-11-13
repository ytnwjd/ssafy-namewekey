"""consumer/embedding.py 테스트. API를 호출하지 않고 가짜 세션으로 확인한다."""

import pytest
import requests

from consumer import embedding
from consumer.embedding import BATCH_SIZE, EmbeddingClient, EmbeddingError, embedding_text

DIM = 4  # 테스트에서는 작은 차원으로 확인한다


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or str(payload)

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def ok(batch, dim=DIM, shuffle=False):
    data = [{"index": i, "embedding": [float(i)] * dim} for i in range(len(batch))]
    if shuffle:
        data.reverse()
    return FakeResponse(200, {"data": data, "model": "text-embedding-3-small"})


class FakeSession:
    """post()가 호출될 때마다 responses에서 하나씩 꺼낸다. 함수면 요청 본문을 넘겨 호출한다."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response(json["input"]) if callable(response) else response


@pytest.fixture
def sleeps():
    return []


def client(session, sleeps, api_key="test-key"):
    return EmbeddingClient(
        api_key=api_key,
        base_url="https://gms.example/v1/",
        model="text-embedding-3-small",
        dim=DIM,
        session=session,
        sleep=sleeps.append,
    )


# ── embedding_text ─────────────────────────────────────────


def test_embedding_text_joins_title_and_summary():
    assert embedding_text(" 제목 ", " 요약 ") == "제목\n요약"


@pytest.mark.parametrize("summary", [None, "", "   "])
def test_embedding_text_uses_title_only_without_summary(summary):
    assert embedding_text("제목", summary) == "제목"


# ── 성공 ───────────────────────────────────────────────────


def test_embed_sends_openai_compatible_request(sleeps):
    session = FakeSession(ok)
    vectors = client(session, sleeps).embed(["a", "b"])

    assert vectors == [[0.0] * DIM, [1.0] * DIM]
    call = session.calls[0]
    assert call["url"] == "https://gms.example/v1/embeddings"
    assert call["headers"]["Authorization"] == "Bearer test-key"
    assert call["json"] == {"model": "text-embedding-3-small", "input": ["a", "b"]}
    assert call["timeout"] > 0


def test_vectors_follow_input_order_even_if_response_is_shuffled(sleeps):
    session = FakeSession(lambda batch: ok(batch, shuffle=True))
    vectors = client(session, sleeps).embed(["a", "b", "c"])
    assert [v[0] for v in vectors] == [0.0, 1.0, 2.0]


def test_large_input_is_split_into_batches(sleeps):
    texts = [f"t{i}" for i in range(BATCH_SIZE + 3)]
    session = FakeSession(ok, ok)

    vectors = client(session, sleeps).embed(texts)

    assert len(vectors) == len(texts)
    assert [len(c["json"]["input"]) for c in session.calls] == [BATCH_SIZE, 3]


def test_empty_list_makes_no_request(sleeps):
    session = FakeSession()
    assert client(session, sleeps).embed([]) == []
    assert session.calls == []


def test_overlong_text_is_truncated(sleeps):
    session = FakeSession(ok)
    client(session, sleeps).embed(["가" * (embedding.MAX_INPUT_CHARS + 100)])
    assert len(session.calls[0]["json"]["input"][0]) == embedding.MAX_INPUT_CHARS


# ── 재시도 ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "first_failure",
    [
        requests.Timeout("read timed out"),
        requests.ConnectionError("connection reset"),
        FakeResponse(429, text="rate limited"),
        FakeResponse(503, text="unavailable"),
    ],
)
def test_temporary_failure_is_retried(sleeps, first_failure):
    session = FakeSession(first_failure, ok)
    vectors = client(session, sleeps).embed(["a"])
    assert len(vectors) == 1
    assert len(session.calls) == 2
    assert sleeps == [1]


def test_gives_up_after_three_attempts(sleeps):
    session = FakeSession(FakeResponse(500), FakeResponse(502), FakeResponse(503))
    with pytest.raises(EmbeddingError, match="after 3 attempts"):
        client(session, sleeps).embed(["a"])
    assert len(session.calls) == 3
    assert sleeps == [1, 2]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_request_error_is_not_retried(sleeps, status):
    session = FakeSession(FakeResponse(status, text="bad request"))
    with pytest.raises(EmbeddingError, match=f"HTTP {status}"):
        client(session, sleeps).embed(["a"])
    assert len(session.calls) == 1
    assert sleeps == []


# ── 가짜 벡터 금지: 잘못된 응답은 모두 실패 ─────────────────


def test_wrong_dimension_fails(sleeps):
    session = FakeSession(lambda batch: ok(batch, dim=DIM + 1))
    with pytest.raises(EmbeddingError, match="dim"):
        client(session, sleeps).embed(["a"])


def test_missing_vector_fails(sleeps):
    session = FakeSession(lambda batch: ok(batch[:-1]))
    with pytest.raises(EmbeddingError, match="expected 2 vectors"):
        client(session, sleeps).embed(["a", "b"])


@pytest.mark.parametrize("payload", [None, {"error": "x"}, {"data": [{"embedding": [1.0]}]}])
def test_unexpected_response_format_fails(sleeps, payload):
    session = FakeSession(FakeResponse(200, payload, text="weird"))
    with pytest.raises(EmbeddingError):
        client(session, sleeps).embed(["a"])


def test_one_failed_batch_fails_whole_call(sleeps):
    texts = [f"t{i}" for i in range(BATCH_SIZE + 1)]
    session = FakeSession(ok, FakeResponse(401, text="unauthorized"))
    with pytest.raises(EmbeddingError):
        client(session, sleeps).embed(texts)


# ── 입력·설정 오류 ─────────────────────────────────────────


def test_missing_api_key_fails_without_request(sleeps):
    session = FakeSession()
    with pytest.raises(EmbeddingError, match="GMS_API_KEY"):
        client(session, sleeps, api_key=None).embed(["a"])
    assert session.calls == []


@pytest.mark.parametrize("bad", ["", "   ", None])
def test_empty_text_fails_without_request(sleeps, bad):
    session = FakeSession()
    with pytest.raises(EmbeddingError, match="empty"):
        client(session, sleeps).embed(["ok", bad])
    assert session.calls == []


def test_default_client_reads_settings(monkeypatch):
    monkeypatch.setattr(embedding, "_default_client", None)
    monkeypatch.setenv("GMS_API_KEY", "from-env")
    monkeypatch.setenv("EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("EMBEDDING_DIM", "1536")
    monkeypatch.delenv("GMS_BASE_URL", raising=False)

    c = embedding.default_client()

    assert (c.api_key, c.model, c.dim) == ("from-env", "text-embedding-3-small", 1536)
    assert c.base_url == "https://gms.ssafy.io/gmsapi/api.openai.com/v1"
    assert embedding.model_name() == "text-embedding-3-small"
