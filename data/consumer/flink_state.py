"""URL-keyed content/change detection and article enrichment for Flink.

The producer contract says Article.url is already normalized. This module uses
that URL as the Flink key and hashes title + summary, matching storage's
content-hash inputs. Companies are tracked separately from content.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Callable

from consumer import embedding
from consumer.enrich import EnrichResult, enrich

logger = logging.getLogger(__name__)


def content_hash(title: str, summary: str | None) -> str:
    """Match storage.repository._content_hash, including None versus empty text."""
    content = json.dumps([title, summary], ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def url_key(article: dict) -> str:
    """Return the producer-normalized URL used to key the Flink managed state."""
    return article["url"]


def process_article(
    article: dict,
    previous: dict | None,
    *,
    enrich_fn: Callable[[str, str | None, list[str]], EnrichResult] = enrich,
    embedding_text_fn: Callable[[str, str | None], str] = embedding.embedding_text,
    embed_fn: Callable[[list[str]], list[list[float]]] = embedding.embed,
    model_name_fn: Callable[[], str] = embedding.model_name,
) -> tuple[dict, dict]:
    """Make one downstream result and next per-URL state value.

    Results with save_required=False are observability records only. The
    PostgreSQL sink should persist only save_required=True results.
    """
    current_hash = content_hash(article["title"], article.get("summary"))
    current_companies = list(dict.fromkeys(article.get("companies") or []))
    previous_companies = list(previous.get("companies", [])) if previous else []
    previous_set, current_set = set(previous_companies), set(current_companies)
    added = sorted(current_set - previous_set)
    removed = sorted(previous_set - current_set)

    if previous is None:
        change_type = "created"
    elif current_hash != previous.get("content_hash"):
        change_type = "content_updated"
    elif not added and not removed:
        change_type = "unchanged"
    elif added and not removed:
        change_type = "companies_added"
    else:
        change_type = "companies_changed"

    is_new_or_updated_content = change_type in {"created", "content_updated"}
    is_company_change = change_type in {"companies_added", "companies_changed"}

    if is_new_or_updated_content or is_company_change:
        enriched = enrich_fn(article["title"], article.get("summary"), current_companies)
    elif previous:
        enriched = EnrichResult(
            category=previous["category"], keywords=list(previous["keywords"])
        )
    else:  # defensive; the initial branch always enriches
        enriched = EnrichResult()

    # enrich() scores category using only title/summary. A company-only update
    # changes its keyword output, so keep the previous category and replace keywords.
    category = previous["category"] if is_company_change and previous else enriched.category
    keywords = enriched.keywords

    vector: list[float] | None = None
    embedding_model: str | None = None
    embedding_status = "not_run"
    embedding_action = "preserve"
    embedding_error: str | None = None

    if is_new_or_updated_content:
        embedding_action = "replace"
        try:
            vectors = embed_fn([embedding_text_fn(article["title"], article.get("summary"))])
            if len(vectors) != 1:
                raise embedding.EmbeddingError(f"expected 1 vector, got {len(vectors)}")
            vector = vectors[0]
            embedding_model = model_name_fn()
            embedding_status = "done"
        except embedding.EmbeddingError as exc:
            embedding_status = "failed"
            embedding_error = str(exc)
            logger.warning("embedding failed for article_id=%s: %s", article["article_id"], exc)

    result = {
        "change_type": change_type,
        "save_required": change_type != "unchanged",
        "article_id": article["article_id"],
        "url": article["url"],
        "content_hash": current_hash,
        "source": article["source"],
        "title": article["title"],
        "summary": article.get("summary"),
        "publisher": article.get("publisher"),
        "published_at": article["published_at"],
        "collected_at": article["collected_at"],
        "companies": current_companies,
        "added_companies": added,
        "removed_companies": removed,
        "category": category,
        "keywords": keywords,
        "embedding": vector,
        "embedding_model": embedding_model,
        "embedding_status": embedding_status,
        "embedding_action": embedding_action,
        "embedding_error": embedding_error,
    }

    next_state = {
        "content_hash": current_hash,
        "companies": current_companies,
        "category": category,
        "keywords": keywords,
    }
    if change_type == "unchanged" and previous is not None:
        next_state = previous
    return result, next_state


def create_url_state_function():
    """Create a PyFlink KeyedProcessFunction with Flink-managed ValueState."""
    from pyflink.common.typeinfo import Types
    from pyflink.datastream.functions import KeyedProcessFunction, RuntimeContext
    from pyflink.datastream.state import ValueStateDescriptor

    class URLStateFunction(KeyedProcessFunction):
        def open(self, runtime_context: RuntimeContext):
            descriptor = ValueStateDescriptor("article_state_v1", Types.STRING())
            self.article_state = runtime_context.get_state(descriptor)

        def process_element(self, value: str, ctx):
            article = json.loads(value)
            stored = self.article_state.value()
            previous = json.loads(stored) if stored else None
            result, next_state = process_article(article, previous)
            if result["change_type"] != "unchanged":
                self.article_state.update(
                    json.dumps(next_state, ensure_ascii=False, separators=(",", ":"))
                )
            yield json.dumps(result, ensure_ascii=False, separators=(",", ":"))

    return URLStateFunction()
