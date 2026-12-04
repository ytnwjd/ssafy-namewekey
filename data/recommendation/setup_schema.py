"""관련 뉴스 추천 테이블을 기존 뉴스 DB에 만든다.

migrations/004_related_news.sql을 한 트랜잭션으로 실행한다.
IF NOT EXISTS라 여러 번 실행해도 안전하다.
새 DB는 postgres/init.sql이 같은 테이블을 만들므로 실행하지 않아도 된다.

CLI:
  python -m recommendation.setup_schema
"""

import logging
from pathlib import Path

from common.config import load_settings
from common.logging_setup import setup_logging
from storage import db

logger = logging.getLogger(__name__)

SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "postgres" / "migrations" / "004_related_news.sql"
)
TABLES = ("related_news_run", "related_news")


def setup_schema(conn=None, path=SCHEMA_PATH):
    """DDL을 적용하고 두 테이블이 있는지 확인한다. 커넥션은 끝나면 닫힌다."""
    sql = Path(path).read_text(encoding="utf-8")
    conn = conn or db.get_connection()

    with db.transaction(conn) as cur:
        cur.execute(sql)
        cur.execute("SELECT to_regclass(%s), to_regclass(%s)", TABLES)
        found = cur.fetchone()

    missing = [name for name, regclass in zip(TABLES, found, strict=True) if regclass is None]

    if missing:
        raise RuntimeError(f"tables not created: {', '.join(missing)}")

    logger.info("related news schema ready: %s", ", ".join(TABLES))


def _main():
    """명령줄 진입점."""
    setup_logging(load_settings().log_level)
    setup_schema()


if __name__ == "__main__":
    _main()
