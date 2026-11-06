"""Atomic initial persistence for cleaned news articles and company links."""

import hashlib
import logging

from common.models import Article, CollectStats, SaveResult
from storage import db

logger = logging.getLogger(__name__)


def save(articles: list[Article], stats: CollectStats) -> SaveResult:
    """Insert one article batch and its company links in one transaction."""
    del stats  # Execution logging is added in the storage error-handling card.
    inserted = 0
    conn = db.get_connection()
    try:
        with db.transaction(conn) as cur:
            for article in articles:
                cur.execute("SELECT id FROM news_source WHERE name = %s", (article.source,))
                source_row = cur.fetchone()
                if source_row is None:
                    raise ValueError(f"Unknown news source: {article.source!r}")

                cur.execute(
                    """
                    INSERT INTO news_article (
                        url, source_id, title, summary, publisher,
                        published_at, collected_at, content_hash
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        article.url,
                        source_row[0],
                        article.title,
                        article.summary,
                        article.publisher,
                        article.published_at,
                        article.collected_at,
                        _content_hash(article.title, article.summary),
                    ),
                )
                article_id = cur.fetchone()[0]
                inserted += 1

                for company_name in dict.fromkeys(article.companies):
                    cur.execute("SELECT id FROM company WHERE name = %s", (company_name,))
                    company_row = cur.fetchone()
                    if company_row is None:
                        logger.warning("unknown company skipped: %r", company_name)
                        continue
                    cur.execute(
                        """
                        INSERT INTO article_company (article_id, company_id)
                        VALUES (%s, %s)
                        ON CONFLICT (article_id, company_id) DO NOTHING
                        """,
                        (article_id, company_row[0]),
                    )
    except Exception as exc:
        logger.exception("Initial article batch save failed")
        return SaveResult(0, 0, 0, len(articles), [str(exc)])

    return SaveResult(inserted, 0, 0, 0)


def _content_hash(title: str, summary: str | None) -> str:
    content = f"{title}\0{summary or ''}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
