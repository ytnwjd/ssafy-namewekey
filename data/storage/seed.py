"""수집원·관심 기업 사전 데이터를 DB에 반영한다.

save()는 news_source / company에 이미 등록된 이름만 저장할 수 있으므로,
수집 전에 이 모듈로 사전 데이터를 맞춰 둔다. 여러 번 실행해도 결과가 같다.

- news_source: common.sources.source_definitions() 기준 (naver_news + config/rss_feeds.yaml).
  없으면 추가, type·base_url이 바뀌었으면 갱신
- company: config/companies.yaml 기준. 없으면 추가, aliases가 바뀌었으면 갱신
- yaml에 없는 기업은 삭제하지 않는다 (article_company 연결이 함께 지워지므로).
  서비스에서 사용자가 추가한 기업도 여기에 해당해서, 경고가 아니라 info 로그로 남긴다.

CLI:
  python -m storage.seed
"""

import logging
from dataclasses import dataclass
from pathlib import Path

import yaml

from common.config import load_settings
from common.logging_setup import setup_logging
from common.sources import source_definitions
from storage import db

logger = logging.getLogger(__name__)


@dataclass
class SeedResult:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0


def load_companies_yaml(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data.get("companies") or []


def validate_companies(companies: list[dict]) -> list[dict]:
    """companies.yaml 항목을 검사하고 {name, aliases} 형태로 정리해 반환한다.

    name이 비었거나 중복이면 ValueError. aliases는 문자열 리스트여야 한다.
    """
    cleaned: list[dict] = []
    seen: set[str] = set()
    for index, company in enumerate(companies):
        name = (company.get("name") or "").strip() if isinstance(company, dict) else ""
        if not name:
            raise ValueError(f"companies[{index}]: name is required")
        if name in seen:
            raise ValueError(f"companies[{index}]: duplicate name {name!r}")
        seen.add(name)

        aliases = company.get("aliases") or []
        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise ValueError(f"companies[{index}] ({name}): aliases must be a list of strings")
        cleaned.append({"name": name, "aliases": [a.strip() for a in aliases if a.strip()]})
    return cleaned


def seed_sources(cur, sources: list[dict]) -> SeedResult:
    result = SeedResult()
    for source in sources:
        cur.execute(
            """
            INSERT INTO news_source (name, type, base_url) VALUES (%s, %s, %s)
            ON CONFLICT (name) DO UPDATE SET type = EXCLUDED.type, base_url = EXCLUDED.base_url
            WHERE (news_source.type, news_source.base_url)
                  IS DISTINCT FROM (EXCLUDED.type, EXCLUDED.base_url)
            RETURNING (xmax = 0)
            """,
            (source["name"], source["type"], source.get("base_url")),
        )
        _count(result, cur.fetchone())
    return result


def seed_companies(cur, companies: list[dict]) -> SeedResult:
    result = SeedResult()
    for company in companies:
        cur.execute(
            """
            INSERT INTO company (name, aliases) VALUES (%s, %s::text[])
            ON CONFLICT (name) DO UPDATE SET aliases = EXCLUDED.aliases
            WHERE company.aliases IS DISTINCT FROM EXCLUDED.aliases
            RETURNING (xmax = 0)
            """,
            (company["name"], company["aliases"]),
        )
        _count(result, cur.fetchone())

    cur.execute("SELECT name FROM company WHERE NOT (name = ANY(%s::text[]))", ([c["name"] for c in companies],))
    for (name,) in cur.fetchall():
        # 서비스에서 사용자가 추가한 기업(backend sync_company_news가 넣음)도 여기에 걸린다
        logger.info("company %r is in DB but not in companies.yaml (kept)", name)
    return result


def _count(result: SeedResult, row) -> None:
    if row is None:
        result.unchanged += 1
    elif row[0]:
        result.inserted += 1
    else:
        result.updated += 1


def seed(companies_path: str = "config/companies.yaml") -> tuple[SeedResult, SeedResult]:
    """수집원·기업 사전 데이터를 한 트랜잭션으로 반영한다. (sources 결과, companies 결과)"""
    companies = validate_companies(load_companies_yaml(companies_path))
    conn = db.get_connection()
    with db.transaction(conn) as cur:
        sources_result = seed_sources(cur, source_definitions())
        companies_result = seed_companies(cur, companies)

    for label, r in (("news_source", sources_result), ("company", companies_result)):
        logger.info(
            "seed %s: inserted=%d updated=%d unchanged=%d", label, r.inserted, r.updated, r.unchanged
        )
    return sources_result, companies_result


def _main() -> None:
    setup_logging(load_settings().log_level)
    seed()


if __name__ == "__main__":
    _main()
