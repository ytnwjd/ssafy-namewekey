"""PostgreSQL connection and transaction helpers."""

import psycopg

from common.config import load_settings


def get_connection():
    """Open a connection using the existing PostgreSQL environment settings."""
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

    return psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=settings.postgres_db,
        user=settings.postgres_user,
        password=settings.postgres_password,
        connect_timeout=5,
    )


class transaction:
    """Commit on success, roll back on error, and close the connection."""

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
