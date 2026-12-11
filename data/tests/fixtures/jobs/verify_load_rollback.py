
"""실제 채용 공고 적재 함수의 트랜잭션 원자성을 검증한다."""

import os

from datetime import date
from types import SimpleNamespace

from jobs_daily_db import save_jobs
from storage.db import get_connection, transaction


class FixtureRows:

    def __init__(self, rows):
        self.rows = rows

    def toLocalIterator(self):
        return iter(self.rows)


def get_database_snapshot():

    conn = get_connection()

    with transaction(conn) as cur:

        cur.execute("SELECT current_database()")

        if cur.fetchone()[0] != "wekey_verify":
            raise RuntimeError("Verification database required")

        cur.execute("""
            SELECT
                COUNT(*),
                MD5(
                    COALESCE(
                        STRING_AGG(
                            TO_JSONB(jp)::text,
                            ',' ORDER BY jp.id
                        ),
                        ''
                    )
                )
            FROM job_posting jp
            WHERE jp.source = 'work24'
              AND jp.source_id LIKE 'FIXTURE%'
        """)

        postings = cur.fetchone()

        cur.execute("""
            SELECT
                COUNT(*),
                MD5(
                    COALESCE(
                        STRING_AGG(
                            TO_JSONB(jps)::text,
                            ',' ORDER BY jps.id
                        ),
                        ''
                    )
                )
            FROM job_posting_skill jps
            JOIN job_posting jp
              ON jp.id = jps.job_posting_id
            WHERE jp.source = 'work24'
              AND jp.source_id LIKE 'FIXTURE%'
        """)

        relations = cur.fetchone()

    return postings, relations


def build_fixture_rows():

    valid_row = SimpleNamespace(
        is_fixture=True,
        source="work24",
        source_id="FIXTURE001",
        url="https://example.com/jobs/1",
        company_name="ROLLBACK_TEST_COMPANY",
        title="ROLLBACK_TEST Python 데이터 엔지니어",
        posted_date=date(2026, 12, 10),
        deadline=date(2026, 12, 31),
        career="신입",
        region="서울",
        salary="3500",
        required_skills=["python"],
    )

    invalid_row = SimpleNamespace(
        **{
            **vars(valid_row),
            "source_id": "FIXTURE002",
            "required_skills": [
                "intentional-unknown-rollback-skill"
            ],
        }
    )

    return FixtureRows([valid_row, invalid_row])


def main():

    if os.environ.get("POSTGRES_HOST") != (
        "wekey-sprint-service-pg"
    ):
        raise RuntimeError("Isolated host required")

    # 1. 변경 이전 DB 상태 조회
    before = get_database_snapshot()

    print("BEFORE:", before, flush=True)

    if before[0][0] != 5 or before[1][0] != 13:
        raise RuntimeError("Unexpected fixture baseline")

    # 2. 정상 공고 저장 이후 오류 발생 유도
    try:

        save_jobs(build_fixture_rows())

    except ValueError as exc:

        print("EXPECTED_ERROR:", exc, flush=True)

        if "intentional-unknown-rollback-skill" not in str(exc):
            raise

    else:

        raise AssertionError(
            "Expected validation failure did not occur"
        )

    # 3. 롤백 이후 DB 상태 조회
    after = get_database_snapshot()

    print("AFTER:", after, flush=True)

    # 4. 변경 전후 데이터 비교
    if before != after:
        raise AssertionError("Database rollback failed")

    print("POSTING_ROLLBACK_PASS", flush=True)
    print("SKILL_RELATION_ROLLBACK_PASS", flush=True)
    print("JOBS_LOAD_ROLLBACK_SUCCESS", flush=True)


if __name__ == "__main__":
    main()