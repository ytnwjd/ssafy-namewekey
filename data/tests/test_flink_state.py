import hashlib
import json
from datetime import datetime, timezone

from common import message
from common.models import Article
from consumer import embedding
from consumer.enrich import enrich
from consumer.flink_state import content_hash, process_article, url_key


class FakeEmbedder:
    def __init__(self):
        self.calls: list[list[str]] = []
        self.fail = False

    def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        if self.fail:
            raise embedding.EmbeddingError("fake GMS unavailable")
        return [[float(len(self.calls)), 0.25]]


def article_dict(
    *,
    title="삼성전자 AI 기술 공개",
    summary=None,
    companies=None,
    collected_at="2026-11-13T00:00:00Z",
):
    published_at = datetime(2026, 11, 12, tzinfo=timezone.utc)
    article = Article(
        url="https://example.com/news/normalized-url",
        source="naver_news",
        title=title,
        summary=summary,
        publisher=None,
        published_at=published_at,
        collected_at=datetime.fromisoformat(collected_at.replace("Z", "+00:00")),
        companies=companies or ["삼성전자"],
    )
    return message.parse_message(message.dumps(message.to_message(article)))


def run(article, previous, embedder):
    return process_article(
        article,
        previous,
        enrich_fn=enrich,
        embedding_text_fn=embedding.embedding_text,
        embed_fn=embedder,
        model_name_fn=lambda: "test-embedding-model",
    )


def test_url_key_uses_producer_normalized_url_and_hash_matches_storage_contract():
    article = article_dict()
    assert url_key(article) == article["url"]
    repository_compatible_hash = hashlib.sha256(
        json.dumps([article["title"], article["summary"]], ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    assert content_hash(article["title"], article["summary"]) == repository_compatible_hash


def test_initial_repeat_collection_time_content_and_company_change_embedding_counts():
    embedder = FakeEmbedder()
    article = article_dict()

    first, state = run(article, None, embedder)
    assert first["change_type"] == "created"
    assert first["save_required"] is True
    assert first["embedding_status"] == "done"
    assert embedder.calls == [["삼성전자 AI 기술 공개"]]  # null summary falls back to title

    repeated, unchanged_state = run(article, state, embedder)
    assert repeated["change_type"] == "unchanged"
    assert repeated["save_required"] is False
    assert len(embedder.calls) == 1
    assert unchanged_state == state

    collected_later = article_dict(collected_at="2026-11-13T01:00:00Z")
    later, state = run(collected_later, state, embedder)
    assert later["change_type"] == "unchanged"
    assert later["save_required"] is False
    assert len(embedder.calls) == 1

    revised = article_dict(
        title="삼성전자 AI 기술 공개와 매출 확대",
        summary="매출과 기술 투자",
        collected_at="2026-11-13T02:00:00Z",
    )
    updated, state = run(revised, state, embedder)
    assert updated["change_type"] == "content_updated"
    assert updated["embedding_status"] == "done"
    assert len(embedder.calls) == 2
    assert embedder.calls[-1] == ["삼성전자 AI 기술 공개와 매출 확대\n매출과 기술 투자"]

    linked_company = article_dict(
        title=revised["title"],
        summary=revised["summary"],
        companies=["삼성전자", "카카오"],
        collected_at="2026-11-13T03:00:00Z",
    )
    company_result, state = run(linked_company, state, embedder)
    assert company_result["change_type"] == "companies_added"
    assert company_result["save_required"] is True
    assert company_result["added_companies"] == ["카카오"]
    assert company_result["embedding_action"] == "preserve"
    assert company_result["embedding_status"] == "not_run"
    assert company_result["category"] == updated["category"]
    assert "카카오" in company_result["keywords"]
    assert len(embedder.calls) == 2


def test_embedding_error_is_returned_as_failed_result_and_does_not_escape():
    embedder = FakeEmbedder()
    initial, state = run(article_dict(), None, embedder)
    assert initial["embedding_status"] == "done"

    embedder.fail = True
    revised = article_dict(title="삼성전자 신규 AI 사업 공개", summary="새 기술 투자")
    result, next_state = run(revised, state, embedder)

    assert result["change_type"] == "content_updated"
    assert result["save_required"] is True
    assert result["embedding_status"] == "failed"
    assert result["embedding"] is None
    assert result["embedding_error"] == "fake GMS unavailable"
    assert next_state["content_hash"] == result["content_hash"]
    assert len(embedder.calls) == 2


def test_enrich_company_input_changes_keywords_but_not_category():
    title, summary = "삼성전자 AI 기술 공개", None

    original = enrich(title, summary, ["삼성전자"])
    with_new_company = enrich(title, summary, ["삼성전자", "카카오"])

    assert with_new_company.category == original.category
    assert "카카오" in with_new_company.keywords
