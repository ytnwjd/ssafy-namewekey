"""관련 뉴스 추천 테이블을 기존 뉴스 DB에 만들고 스키마를 확인한다.

migrations/004_related_news.sql(테이블)과 005_related_news_score_checks.sql(항목 점수 제약)을
한 트랜잭션으로 실행한 뒤, 컬럼 · 제약이 계약과 같은지 확인한다. 다르면 롤백하고 실패한다.
IF NOT EXISTS라 여러 번 실행해도 안전하지만, 이미 있던 테이블의 모양이 다르면 고치지는 않으므로
확인 단계에서 알려 준다.
새 DB는 postgres/init.sql이 같은 테이블을 만들므로 실행하지 않아도 된다 (확인용으로 실행해도 된다).

CLI:
  python -m recommendation.setup_schema
"""

import logging
from pathlib import Path

from common.config import load_settings
from common.logging_setup import setup_logging
from storage import db

logger = logging.getLogger(__name__)

MIGRATIONS = Path(__file__).resolve().parents[1] / "postgres" / "migrations"
SCHEMA_PATHS = (
    MIGRATIONS / "004_related_news.sql",
    MIGRATIONS / "005_related_news_score_checks.sql",
)
TABLES = ("related_news_run", "related_news")

TIMESTAMP = "timestamp with time zone"
SCORE = "numeric(5,4)"

# 테이블별 컬럼과 자료형 (format_type 결과). 모든 컬럼이 NOT NULL이다
EXPECTED_COLUMNS = {
    "related_news_run": {
        "base_article_id": "integer",
        "evaluated_at": TIMESTAMP,
        "status": "text",
        "candidate_count": "integer",
        "result_count": "integer",
        "excluded_counts": "jsonb",
        "error_message": "text",
        "computed_at": TIMESTAMP,
    },
    "related_news": {
        "base_article_id": "integer",
        "evaluated_at": TIMESTAMP,
        "rank": "smallint",
        "related_article_id": "integer",
        "score": SCORE,
        "score_semantic": SCORE,
        "score_company": SCORE,
        "score_skill": SCORE,
        "score_keyword": SCORE,
        "score_title": SCORE,
        "score_category": SCORE,
        "score_recency": SCORE,
        "score_time_gap": SCORE,
        "computed_at": TIMESTAMP,
    },
}

# 이름을 붙인 제약. PK와 컬럼에 바로 단 CHECK는 이름이 자동이라 확인하지 않는다
EXPECTED_CONSTRAINTS = {
    "related_news_run": (),
    "related_news": (
        "uq_related_news_related",
        "fk_related_news_run",
        "ck_related_news_not_self",
        "ck_related_news_item_scores",
    ),
}

COLUMNS_SQL = """
SELECT attname, format_type(atttypid, atttypmod), attnotnull
FROM pg_attribute
WHERE attrelid = to_regclass(%s) AND attnum > 0 AND NOT attisdropped
"""
CONSTRAINTS_SQL = "SELECT conname FROM pg_constraint WHERE conrelid = to_regclass(%s)"


def schema_problems(table, columns, constraints):
    """한 테이블의 실제 컬럼 · 제약을 기대값과 비교해 다른 점을 문장 목록으로 돌려준다.

    columns는 (이름, 자료형, NOT NULL 여부) 목록, constraints는 제약 이름 목록이다.
    계약에 없는 컬럼이 더 있는 것은 문제로 보지 않는다.
    """
    expected = EXPECTED_COLUMNS[table]
    actual = {name: (type_name, not_null) for name, type_name, not_null in columns}
    problems = []

    for name, type_name in expected.items():
        if name not in actual:
            problems.append(f"{table}.{name} missing")
            continue

        actual_type, not_null = actual[name]

        if actual_type != type_name:
            problems.append(f"{table}.{name} is {actual_type}, expected {type_name}")

        if not not_null:
            problems.append(f"{table}.{name} allows null")

    problems += [
        f"{table} constraint {name} missing"
        for name in EXPECTED_CONSTRAINTS[table]
        if name not in set(constraints)
    ]

    return problems


def _check_schema(cur):
    """트랜잭션 안에서 두 테이블의 모양을 확인한다. 다르면 RuntimeError로 롤백시킨다."""
    problems = []

    for table in TABLES:
        cur.execute("SELECT to_regclass(%s)", (table,))

        if cur.fetchone()[0] is None:
            problems.append(f"{table} not created")
            continue

        cur.execute(COLUMNS_SQL, (table,))
        columns = cur.fetchall()
        cur.execute(CONSTRAINTS_SQL, (table,))
        constraints = [row[0] for row in cur.fetchall()]
        problems += schema_problems(table, columns, constraints)

    if problems:
        raise RuntimeError("related news schema mismatch: " + "; ".join(problems))


def setup_schema(conn=None, paths=SCHEMA_PATHS):
    """DDL을 적용하고 스키마를 확인한다. 하나라도 실패하면 전부 롤백된다. 커넥션은 끝나면 닫힌다."""
    sqls = [Path(path).read_text(encoding="utf-8") for path in paths]
    conn = conn or db.get_connection()

    with db.transaction(conn) as cur:
        for sql in sqls:
            cur.execute(sql)

        _check_schema(cur)

    logger.info("related news schema ready: %s", ", ".join(TABLES))


def _main():
    """명령줄 진입점."""
    setup_logging(load_settings().log_level)
    setup_schema()


if __name__ == "__main__":
    _main()
