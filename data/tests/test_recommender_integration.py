"""추천 DDL과 스킬 추출 코드가 준비된 임시 pgvector DB에서 검증한다."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from recommendation import recommender, refresh_related_news

from tests.test_recommendation_features import AS_OF, FIXTURE
from tests.test_recommender import row

DATA = Path(__file__).resolve().parents[1]
DSN = os.environ.get("RECOMMENDATION_TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="requires disposable pgvector test database")


@pytest.fixture
def db(monkeypatch):
    schema = f"recommendation_fixture_{uuid4().hex}"
    if conninfo_to_dict(DSN).get("dbname") != "recommendation_test":
        pytest.fail("RECOMMENDATION_TEST_DSN must identify the disposable recommendation_test DB")
    ddl = DATA / "postgres" / "migrations" / "004_related_news.sql"

    def connect():
        return psycopg.connect(DSN, options=f"-c search_path={schema},public")

    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            with connect() as conn:
                conn.execute((DATA / "postgres" / "init.sql").read_text(encoding="utf-8"))
                conn.execute(ddl.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO news_source (id, name, type) VALUES (1, 'fixture', 'rss')"
                )
                conn.execute("INSERT INTO company (id, name) VALUES (11, 'Kakao'), (22, 'Naver')")
                for article, vector in FIXTURE.values():
                    insert_article(conn, row(article), vector)
                # Only the missing-embedding condition for article 7 is specified.
                conn.execute("""
                    INSERT INTO news_article (
                        id, url, source_id, title, published_at, collected_at, content_hash
                    ) VALUES (7, 'fixture:7', 1, 'synthetic missing embedding', %s, %s, '7')
                """, (AS_OF, AS_OF))
            monkeypatch.setattr(recommender, "get_connection", connect)
            yield connect
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def insert_article(conn, values, vector):
    article_id, title, summary, category, keywords, published, collected, companies = values[:8]
    embedding = "[" + ",".join(map(str, [*vector, *([0] * 1533)])) + "]"
    conn.execute("""
        INSERT INTO news_article (
            id, url, source_id, title, summary, category, keywords, published_at, collected_at,
            content_hash, embedding, embedding_status
        ) VALUES (%s, %s, 1, %s, %s, %s, %s, %s, %s, %s, %s::vector, 'done')
    """, (article_id, f"fixture:{article_id}", title, summary, category, keywords, published,
          collected, str(article_id), embedding))
    for company_id in companies:
        conn.execute("INSERT INTO article_company VALUES (%s, %s)", (article_id, company_id))


def snapshot(db):
    with db() as conn:
        return (
            conn.execute(
                "SELECT * FROM related_news_run ORDER BY base_article_id, evaluated_at"
            ).fetchall(),
            conn.execute(
                "SELECT * FROM related_news ORDER BY base_article_id, evaluated_at, rank"
            ).fetchall(),
        )


def test_fixture_and_dry_run(db):
    result = recommender.recommend(1, AS_OF, dry_run=True)
    assert (result.status, result.candidate_count, result.excluded_counts) == (
        "ok", 6, {"same_title": 1, "low_similarity": 1},
    )
    assert [(r.related_article_id, r.score.total) for r in result.recommendations] == [
        (2, 0.8762), (3, 0.6302), (4, 0.4638), (9, 0.4181),
    ]
    assert snapshot(db) == ([], [])
    assert recommender.recommend(8, AS_OF).status == "empty"
    assert recommender.recommend(7, AS_OF).error_message == "embedding_missing"
    assert recommender.recommend(999, AS_OF).error_message == "article_not_found"
    assert recommender.recommend(6, AS_OF).error_message == "future_article"
    assert recommender.recommend(10, AS_OF).error_message == "future_article"
    assert len(snapshot(db)[0]) == 5


def test_replacement_preservation_and_rollback(db):
    earlier = AS_OF - timedelta(minutes=30)
    recommender.recommend(1, earlier)
    recommender.recommend(1, AS_OF)
    initial = snapshot(db)
    recommender.recommend(1, AS_OF)
    repeated = snapshot(db)
    assert [[row[:-1] for row in table] for table in repeated] == [
        [row[:-1] for row in table] for table in initial
    ]
    result = recommender.recommend(1, AS_OF, 1)
    runs, results = snapshot(db)
    assert runs[0] == initial[0][0]
    assert [row for row in results if row[1] == earlier] == [
        row for row in initial[1] if row[1] == earlier
    ]
    assert [(r[2], r[3], r[-1]) for r in results if r[1] == AS_OF] == [
        (1, 2, result.computed_at),
    ]
    assert runs[1][-1] == result.computed_at

    with db() as conn:
        conn.execute("ALTER TABLE related_news ADD CHECK (rank < 2) NOT VALID")
    before_failure = snapshot(db)
    with pytest.raises(psycopg.errors.CheckViolation):
        recommender.recommend(1, AS_OF)
    assert snapshot(db) == before_failure

    with db() as conn:
        conn.execute("UPDATE news_article SET embedding = NULL WHERE id = 1")
    assert recommender.recommend(1, AS_OF).error_message == "embedding_missing"
    assert snapshot(db) == before_failure


def test_zero_vector_candidate_and_base(db):
    with db() as conn:
        conn.execute(
            "UPDATE news_article SET embedding = array_fill(0, ARRAY[1536])::vector WHERE id = 2"
        )
    result = recommender.recommend(1, AS_OF)
    assert result.candidate_count == 6
    assert result.excluded_counts == {"same_title": 1, "low_similarity": 2}
    assert recommender.recommend(2, AS_OF).error_message == "embedding_missing"


def test_concurrent_replacement(db):
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(recommender.recommend, 1, AS_OF, top_n) for top_n in (1, 4)]
        assert [job.result(timeout=15).result_count for job in jobs] == [1, 4]

    runs, results = snapshot(db)
    assert len(runs) == 1
    assert len(results) == runs[0][4]
    assert [r[2] for r in results] == list(range(1, len(results) + 1))
    assert {r[-1] for r in results} == {runs[0][-1]}


def test_pool_limits_tie_breaks_and_hnsw_plan(db):
    with db() as conn:
        conn.execute("DELETE FROM news_article WHERE id <> 1")
        for start, end, age, vector in ((100, 151, 30, (1, 0, 0)), (200, 401, 1, (0, 1, 0))):
            template = row(FIXTURE[1][0])
            timestamp = AS_OF - timedelta(days=age)
            for article_id in range(start, end + 1):
                insert_article(conn, (article_id, *template[1:5], timestamp, timestamp, []), vector)

        params = {"article_id": 1, "as_of": AS_OF}
        rows = conn.execute(recommender._READ_SQL, params).fetchall()
        assert {article[0] for article in rows} == {1, *range(100, 150), *range(200, 400)}

        conn.execute("SET LOCAL enable_seqscan = off")
        explain = "EXPLAIN (COSTS OFF) "
        exact_plan = conn.execute(explain + recommender._READ_SQL, params).fetchall()
        distance_only_plan = conn.execute(explain + """
            SELECT id FROM news_article
            ORDER BY embedding <=> (SELECT embedding FROM news_article WHERE id = 1)
            LIMIT 50
        """).fetchall()
        index_name = "idx_news_article_embedding_hnsw"
        assert all(index_name not in line for (line,) in exact_plan)
        assert any(index_name in line for (line,) in distance_only_plan)


def test_refresh_collection_window(db, monkeypatch):
    with db() as conn:
        template = row(FIXTURE[1][0])
        for article_id, collected in [(20, AS_OF - timedelta(days=7)), (21, AS_OF)]:
            insert_article(conn, (article_id, *template[1:6], collected, []), (1, 0, 0))

    monkeypatch.setattr(refresh_related_news, "get_connection", db)
    counts = refresh_related_news.refresh(AS_OF)
    assert counts["ok"] + counts["empty"] == 7
    runs, _ = snapshot(db)
    assert {run[0] for run in runs} == {1, 2, 3, 4, 5, 8, 21}
