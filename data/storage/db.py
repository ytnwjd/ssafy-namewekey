"""PostgreSQL 연결 관리.

- get_connection(): 일시적 오류(연결 실패 등)만 지수 백오프(1·2초)로 최대 3회 시도한다.
- transaction(conn): 성공 시 commit, 예외 시 rollback, 마지막에 커넥션을 닫는다.
- is_transient_error(exc): 재시도해도 되는 오류인지 SQLSTATE 기준으로 판별한다.
"""

import logging
import time

import psycopg

from common.config import load_settings

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
_CONNECT_TIMEOUT = 5

# 재시도 대상 SQLSTATE
# 08xxx: 연결 예외, 40001: 직렬화 실패, 40P01: 데드락,
# 53xxx: 자원 부족(too many connections 등), 57P0x: 서버 종료/재시작 중
_TRANSIENT_SQLSTATES = {"40001", "40P01"}
_TRANSIENT_SQLSTATE_PREFIXES = ("08", "53", "57P")


def is_transient_error(exc: BaseException) -> bool:
    """잠시 후 다시 시도하면 성공할 수 있는 DB 오류이면 True.

    제약 위반(23xxx), 문법 오류, 사용자 정의 예외(P0001) 같은 영구 오류는 False.
    SQLSTATE가 없는 OperationalError(서버에 닿지 못한 연결 실패)는 일시적 오류로 본다.
    """
    if not isinstance(exc, psycopg.Error):
        return False
    sqlstate = exc.sqlstate
    if sqlstate is None:
        return isinstance(exc, psycopg.OperationalError)
    return sqlstate in _TRANSIENT_SQLSTATES or sqlstate.startswith(_TRANSIENT_SQLSTATE_PREFIXES)


def backoff_sleep(attempt: int) -> None:
    """attempt(0부터)번째 실패 후 대기: 1초, 2초, ..."""
    time.sleep(2**attempt)


def get_connection() -> psycopg.Connection:
    """설정값으로 커넥션을 연다. 일시적 오류는 최대 3회까지 시도한다."""
    settings = load_settings()
    missing = [
        name
        for name, value in (
            ("POSTGRES_DB", settings.postgres_db),
            ("POSTGRES_USER", settings.postgres_user),
            ("POSTGRES_PASSWORD", settings.postgres_password),
        )
        if not value
    ]
    if missing:
        raise ValueError(f"Missing PostgreSQL settings: {', '.join(missing)}")

    for attempt in range(MAX_ATTEMPTS):
        try:
            return psycopg.connect(
                host=settings.postgres_host,
                port=settings.postgres_port,
                dbname=settings.postgres_db,
                user=settings.postgres_user,
                password=settings.postgres_password,
                connect_timeout=_CONNECT_TIMEOUT,
            )
        except psycopg.Error as exc:
            if not is_transient_error(exc) or attempt == MAX_ATTEMPTS - 1:
                raise
            logger.warning(
                "DB connection failed (attempt %d/%d), retrying: %s", attempt + 1, MAX_ATTEMPTS, exc
            )
            backoff_sleep(attempt)

    raise AssertionError("unreachable")


class transaction:
    """with transaction(conn) as cur: ...

    성공 시 commit, 예외 시 rollback 후 예외를 다시 던지고, 마지막에 커넥션을 닫는다.
    """

    def __init__(self, conn):
        self.conn = conn
        self.cur = None

    def __enter__(self):
        self.cur = self.conn.cursor()
        return self.cur

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                try:
                    self.conn.commit()
                except Exception:
                    self.conn.rollback()
                    raise
            else:
                self.conn.rollback()
        finally:
            if self.cur is not None:
                self.cur.close()
            self.conn.close()
        return False
