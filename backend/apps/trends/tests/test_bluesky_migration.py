"""Bluesky aggregate table must not block Django transaction-test flush."""

from datetime import UTC, datetime
from importlib import import_module

import pytest
from django.db import connection

from apps.profiles.models import Skill

pytestmark = pytest.mark.django_db


def skill_fk_count(cursor):
    cursor.execute(
        """
        SELECT count(*)
          FROM pg_constraint
         WHERE contype = 'f'
           AND conrelid = 'bluesky_skill_mention'::regclass
           AND confrelid = 'skill'::regclass
        """
    )
    return cursor.fetchone()[0]


def test_aggregate_table_has_no_skill_fk():
    with connection.cursor() as cur:
        assert skill_fk_count(cur) == 0


def test_drop_legacy_fk_preserves_aggregate_and_is_idempotent():
    skill = Skill.objects.create(
        slug="review-bluesky-fk", name="Review Bluesky FK", category=Skill.Category.DEVOPS
    )
    bucket = datetime(2026, 12, 22, tzinfo=UTC)
    migration = import_module("apps.trends.migrations.0002_drop_bluesky_skill_fk")

    with connection.cursor() as cur:
        cur.execute(
            """
            ALTER TABLE bluesky_skill_mention
              ADD CONSTRAINT mr126_legacy_skill_fk
              FOREIGN KEY (skill_id) REFERENCES skill(id) NOT VALID
            """
        )
        cur.execute(
            """
            INSERT INTO bluesky_skill_mention
                (skill_id, window_size, window_start, mention_count)
            VALUES (%s, '1m', %s, 7)
            """,
            [skill.pk, bucket],
        )
        assert skill_fk_count(cur) == 1

        # Flush deferred constraint triggers before running DDL.
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")

        cur.execute(migration.SQL)
        cur.execute(migration.SQL)
        assert skill_fk_count(cur) == 0

        cur.execute(
            """
            SELECT mention_count
              FROM bluesky_skill_mention
             WHERE skill_id = %s AND window_size = '1m' AND window_start = %s
            """,
            [skill.pk, bucket],
        )
        assert cur.fetchone() == (7,)
        cur.execute(
            """
            SELECT count(*) FROM pg_constraint
             WHERE conrelid = 'bluesky_skill_mention'::regclass AND contype = 'p'
            """
        )
        assert cur.fetchone() == (1,)
