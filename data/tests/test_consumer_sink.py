import hashlib
import json

import pytest

from common.message import make_article_id
from consumer.sink import VECTOR_DIM, _UPSERT_ENRICHED_SQL, prepare_result


def result(**overrides):
    url = "https://example.com/b04-article"
    title, summary = "B-04 article", "A summary"
    content_hash = hashlib.sha256(
        json.dumps([title, summary], ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    value = {
        "change_type": "created",
        "save_required": True,
        "article_id": make_article_id(url),
        "url": url,
        "content_hash": content_hash,
        "source": "naver_news",
        "title": title,
        "summary": summary,
        "publisher": None,
        "published_at": "2026-11-13T00:00:00Z",
        "collected_at": "2026-11-13T00:05:00Z",
        "companies": ["삼성전자"],
        "added_companies": ["삼성전자"],
        "removed_companies": [],
        "category": "신사업·기술",
        "keywords": ["삼성전자", "AI"],
        "embedding": [0.125] * VECTOR_DIM,
        "embedding_model": "text-embedding-3-small",
        "embedding_status": "done",
        "embedding_action": "replace",
        "embedding_error": None,
    }
    value.update(overrides)
    return value


def test_successful_result_validates_dimension_and_normalizes_vector_and_timestamps():
    prepared = prepare_result(result())

    assert prepared["embedding_status_value"] == "done"
    assert prepared["embedding_model_value"] == "text-embedding-3-small"
    assert prepared["embedding_literal"].startswith("[0.125,0.125")
    assert len(prepared["embedding_literal"].strip("[]").split(",")) == VECTOR_DIM
    assert prepared["published_at_value"].utcoffset().total_seconds() == 0


def test_preserve_result_does_not_provide_vector_or_overwrite_existing_values():
    prepared = prepare_result(
        result(
            change_type="companies_added",
            embedding=None,
            embedding_model=None,
            embedding_status="not_run",
            embedding_action="preserve",
        )
    )

    assert prepared["embedding_literal"] is None
    assert prepared["embedding_model_value"] is None
    assert prepared["embedding_status_value"] == "pending"
    assert "WHEN %(embedding_action)s = 'preserve' THEN news_article.embedding" in _UPSERT_ENRICHED_SQL
    assert "WHEN %(embedding_action)s = 'preserve' THEN news_article.embedding_model" in _UPSERT_ENRICHED_SQL


def test_failed_changed_content_has_failed_state_and_sql_clears_old_vector():
    prepared = prepare_result(
        result(
            change_type="content_updated",
            embedding=None,
            embedding_model=None,
            embedding_status="failed",
            embedding_action="replace",
            embedding_error="GMS unavailable",
        )
    )

    assert prepared["embedding_status_value"] == "failed"
    assert prepared["embedding_literal"] is None
    assert "ELSE NULL" in _UPSERT_ENRICHED_SQL
    assert "news_article.content_hash = EXCLUDED.content_hash" in _UPSERT_ENRICHED_SQL
    assert "news_article.embedding_status = 'done'" in _UPSERT_ENRICHED_SQL


def test_same_content_embedding_failure_keeps_existing_valid_vector_in_conflict_sql():
    sql = _UPSERT_ENRICHED_SQL
    assert sql.count("AND news_article.content_hash = EXCLUDED.content_hash") == 3
    assert sql.count("AND news_article.embedding IS NOT NULL") == 3
    assert sql.count("AND news_article.embedding_status = 'done'") == 3


@pytest.mark.parametrize(
    "bad_vector",
    [None, [0.1], [float("nan")] * VECTOR_DIM, [float("inf")] * VECTOR_DIM, [True] * VECTOR_DIM],
)
def test_invalid_success_vectors_are_rejected(bad_vector):
    with pytest.raises(ValueError, match="embedding"):
        prepare_result(result(embedding=bad_vector))


def test_configured_dimension_must_match_database_schema():
    with pytest.raises(ValueError, match="EMBEDDING_DIM=4"):
        prepare_result(result(), expected_dim=4)


def test_non_save_result_is_filtered_before_database_access():
    assert prepare_result(result(save_required=False)) is None


def test_hash_and_article_id_are_verified_before_database_access():
    with pytest.raises(ValueError, match="content_hash"):
        prepare_result(result(content_hash="wrong"))
    with pytest.raises(ValueError, match="article_id"):
        prepare_result(result(article_id="0" * 64))
