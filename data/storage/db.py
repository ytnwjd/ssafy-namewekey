"""PostgreSQL 연결 관리.

TODO: psycopg(3)로 커넥션을 열고, 연결 실패 시 지수 백오프로 최대 3회 재시도.
TODO: 트랜잭션 헬퍼(컨텍스트 매니저) — 성공 시 commit, 예외 시 rollback.

설정값(POSTGRES_HOST/PORT/DB/USER/PASSWORD)은 common.config를 통해 읽는다.
"""


def get_connection():
    """TODO: 재시도 포함 커넥션 생성."""
    raise NotImplementedError


class transaction:
    """TODO: with transaction(conn) as cur: ... 형태의 컨텍스트 매니저."""

    def __enter__(self):
        raise NotImplementedError

    def __exit__(self, exc_type, exc, tb):
        raise NotImplementedError
