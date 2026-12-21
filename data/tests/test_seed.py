"""storage/seed.py 테스트.

validate_companies / load_companies_yaml은 DB 없이 실행한다.
DB 테스트는 RUN_DB_TESTS=1일 때만 실행하며, 트랜잭션을 롤백해 흔적을 남기지 않는다.
"""

import logging
import os
from uuid import uuid4

import pytest

from storage.db import get_connection
from storage.seed import load_companies_yaml, seed_companies, seed_sources, validate_companies

needs_db = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="RUN_DB_TESTS=1 과 테스트 DB 접속 정보가 있을 때만 실행",
)


# ── yaml 검증 ──────────────────────────────────────────────


def test_validate_companies_normalizes_aliases():
    cleaned = validate_companies([{"name": " 네이버 ", "aliases": ["NAVER", " ", " 네이버클라우드 "]}])
    assert cleaned == [{"name": "네이버", "aliases": ["NAVER", "네이버클라우드"]}]


def test_validate_companies_allows_missing_aliases():
    assert validate_companies([{"name": "쿠팡"}]) == [{"name": "쿠팡", "aliases": []}]


@pytest.mark.parametrize(
    "companies",
    [
        [{"aliases": ["x"]}],  # name 없음
        [{"name": "  "}],  # name 공백
        [{"name": "A"}, {"name": "A"}],  # 중복
        [{"name": "A", "aliases": "not-a-list"}],
        [{"name": "A", "aliases": [1, 2]}],
        ["just-a-string"],
    ],
)
def test_validate_companies_rejects_invalid_entries(companies):
    with pytest.raises(ValueError):
        validate_companies(companies)


def test_project_companies_yaml_is_valid():
    companies = validate_companies(load_companies_yaml("config/companies.yaml"))
    assert len(companies) > 0


# ── DB 반영 ────────────────────────────────────────────────


@pytest.fixture
def cur():
    """테스트가 끝나면 롤백되는 커서."""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            yield cursor
        conn.rollback()


@needs_db
def test_seed_companies_insert_then_unchanged_then_update(cur):
    name = f"시드테스트_{uuid4().hex[:8]}"

    first = seed_companies(cur, [{"name": name, "aliases": ["A"]}])
    again = seed_companies(cur, [{"name": name, "aliases": ["A"]}])
    changed = seed_companies(cur, [{"name": name, "aliases": ["A", "B"]}])

    assert (first.inserted, first.updated, first.unchanged) == (1, 0, 0)
    assert (again.inserted, again.updated, again.unchanged) == (0, 0, 1)
    assert (changed.inserted, changed.updated, changed.unchanged) == (0, 1, 0)
    cur.execute("SELECT aliases FROM company WHERE name = %s", (name,))
    assert cur.fetchone()[0] == ["A", "B"]


@needs_db
def test_seed_companies_with_empty_aliases(cur):
    name = f"시드테스트_{uuid4().hex[:8]}"
    result = seed_companies(cur, [{"name": name, "aliases": []}])
    assert result.inserted == 1
    cur.execute("SELECT aliases FROM company WHERE name = %s", (name,))
    assert cur.fetchone()[0] == []


@needs_db
def test_seed_companies_keeps_company_missing_from_yaml(cur, caplog):
    caplog.set_level(logging.INFO)  # 사용자가 추가한 기업도 걸려서 info로 남긴다
    kept = f"시드테스트_kept_{uuid4().hex[:8]}"
    seed_companies(cur, [{"name": kept, "aliases": []}])

    seed_companies(cur, [{"name": f"시드테스트_other_{uuid4().hex[:8]}", "aliases": []}])

    cur.execute("SELECT count(*) FROM company WHERE name = %s", (kept,))
    assert cur.fetchone()[0] == 1
    assert kept in caplog.text


@needs_db
def test_seed_sources_insert_then_unchanged_then_update(cur):
    name = f"test_seed_src_{uuid4().hex[:8]}"
    source = {"name": name, "type": "api", "base_url": "https://a.invalid"}

    first = seed_sources(cur, [source])
    again = seed_sources(cur, [source])
    changed = seed_sources(cur, [{**source, "base_url": "https://b.invalid"}])

    assert first.inserted == 1
    assert again.unchanged == 1
    assert changed.updated == 1
    cur.execute("SELECT base_url FROM news_source WHERE name = %s", (name,))
    assert cur.fetchone()[0] == "https://b.invalid"
