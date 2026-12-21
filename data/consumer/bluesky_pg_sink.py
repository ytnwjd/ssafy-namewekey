"""Bluesky 윈도우 집계 결과를 PostgreSQL에 저장한다."""

from datetime import datetime

from consumer.bluesky_es_document import build_document


def persist_window_pg(row):
    from storage import db

    skill_id, size, start_ms, count, _ = row
    _, _, document = build_document(skill_id, size, start_ms, count)
    start = datetime.fromisoformat(
        document["window_start"].replace("Z", "+00:00")
    )

    with db.transaction(db.get_connection()) as cur:
        cur.execute(
            """
            INSERT INTO bluesky_skill_mention
                (skill_id, window_size, window_start, mention_count)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (skill_id, window_size, window_start)
            DO UPDATE SET
                mention_count = EXCLUDED.mention_count,
                updated_at = now()
            WHERE EXCLUDED.mention_count >
                  bluesky_skill_mention.mention_count
            """,
            (skill_id, size, start, count),
        )



class PostgresWindowWriter:
    def __call__(self, row):
        persist_window_pg(row)
        return f"pg-written:{row[0]}:{row[1]}:{row[2]}"
