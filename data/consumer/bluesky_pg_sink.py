"""Bluesky 윈도우 집계 결과를 서비스 PostgreSQL에 저장한다."""

from datetime import datetime

from consumer.bluesky_es_document import build_document


SQL = """
INSERT INTO bluesky_skill_mention
    (skill_id, window_size, window_start, mention_count)
VALUES (%s, %s, %s, %s)
ON CONFLICT (skill_id, window_size, window_start)
DO UPDATE SET
    mention_count = EXCLUDED.mention_count,
    updated_at = now()
WHERE EXCLUDED.mention_count >
      bluesky_skill_mention.mention_count
"""


def persist_window_pg(row, connection=None):
    from storage import db

    skill_id, size, start_ms, count, _ = row
    _, _, document = build_document(skill_id, size, start_ms, count)
    start = datetime.fromisoformat(
        document["window_start"].replace("Z", "+00:00")
    )

    if connection is None:
        with db.transaction(db.get_connection()) as cur:
            cur.execute(SQL, (skill_id, size, start, count))
    else:
        with connection.transaction():
            with connection.cursor() as cur:
                cur.execute(SQL, (skill_id, size, start, count))


class PostgresWindowWriter:
    """Python 연산자 인스턴스에서 DB 연결을 지연 생성하고 재사용한다."""

    def __init__(self):
        self.connection = None

    def __getstate__(self):
        return {"connection": None}

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def __call__(self, row):
        from storage import db

        if self.connection is None or self.connection.closed:
            self.connection = db.get_connection()

        try:
            persist_window_pg(row, self.connection)
        except Exception:
            self.close()
            raise

        return f"pg-written:{row[0]}:{row[1]}:{row[2]}"
