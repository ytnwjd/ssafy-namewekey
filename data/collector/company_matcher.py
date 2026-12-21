"""기사-기업 매칭.

config/companies.yaml(또는 뉴스 DB company 테이블)에서 {name, aliases} 목록을 준비하고,
title + summary 텍스트에 기업명 또는 별칭이 포함되면 companies 리스트에 추가한다.

뉴스 DB company 테이블에는 yaml 기업(storage.seed)과 서비스에서 사용자가 추가한 기업
(backend sync_company_news가 넣음)이 같이 있다. 어느 쪽을 쓸지는 collector.collect가 정한다.

매칭 기준:
- 대소문자 구분 없음.
- 부분 문자열 포함 매칭이라 "카카오"가 "카카오톡", "카카오페이" 기사에도 걸리는 등
  과매칭 가능성이 있다. 이번 범위에서는 완전한 개체명 인식 대신 단순 포함 매칭으로 두고,
  오탐이 많으면 다음 단계에서 불용어 제외 등을 추가한다.
- 한 기사에 여러 기업이 매칭되면 전부 포함한다(중복 없이, 등장 순서 유지).
"""

from pathlib import Path

import yaml


def load_companies(path: str = "config/companies.yaml") -> list[dict]:
    """companies.yaml을 로드해 [{"name": ..., "aliases": [...]}, ...] 형태로 반환한다."""
    with Path(path).open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("companies", []) if data else []


def load_companies_from_db() -> list[dict]:
    """뉴스 DB company 테이블을 [{"name": ..., "aliases": [...]}, ...] 형태로 반환한다 (id 순)."""
    # 수집만 하는 CLI(yaml)에서는 DB 모듈을 불러오지 않게 여기서 import
    from storage import db

    conn = db.get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name, aliases FROM company ORDER BY id")
            return [{"name": name, "aliases": list(aliases or [])} for name, aliases in cur.fetchall()]
    finally:
        conn.close()


def match_companies(title: str, summary: str | None, companies: list[dict]) -> list[str]:
    """title + summary에 기업명 또는 별칭이 포함되면 해당 기업명을 리스트로 반환한다."""
    haystack = f"{title or ''} {summary or ''}".lower()

    matched: list[str] = []
    for company in companies:
        name = company.get("name", "")
        aliases = company.get("aliases", [])
        needles = [name, *aliases]
        if any(needle and needle.lower() in haystack for needle in needles):
            matched.append(name)

    return matched
