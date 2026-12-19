import unittest
from unittest.mock import MagicMock

from recommendation.setup_schema import (
    EXPECTED_COLUMNS,
    EXPECTED_CONSTRAINTS,
    _check_schema,
    schema_problems,
)


def columns(table, **changes):
    """기대값과 같은 (이름, 자료형, NOT NULL) 목록. changes로 한 컬럼만 바꾸거나 None이면 뺀다."""
    rows = []

    for name, type_name in EXPECTED_COLUMNS[table].items():
        row = changes.get(name, (type_name, True))

        if row is not None:
            rows.append((name, *row))

    return rows


class SchemaProblemsTests(unittest.TestCase):
    def test_expected_schema_has_no_problems(self):
        for table in EXPECTED_COLUMNS:
            with self.subTest(table=table):
                problems = schema_problems(table, columns(table), EXPECTED_CONSTRAINTS[table])

                self.assertEqual(problems, [])

    def test_extra_column_is_allowed(self):
        rows = [*columns("related_news_run"), ("note", "text", False)]

        self.assertEqual(schema_problems("related_news_run", rows, ()), [])

    def test_missing_column_type_and_null_are_reported(self):
        rows = columns(
            "related_news",
            score_title=None,
            score=("numeric(6,4)", True),
            rank=("smallint", False),
        )

        problems = schema_problems("related_news", rows, EXPECTED_CONSTRAINTS["related_news"])

        self.assertEqual(
            problems,
            [
                "related_news.rank allows null",
                "related_news.score is numeric(6,4), expected numeric(5,4)",
                "related_news.score_title missing",
            ],
        )

    def test_missing_score_check_is_reported(self):
        constraints = [
            name
            for name in EXPECTED_CONSTRAINTS["related_news"]
            if name != "ck_related_news_item_scores"
        ]

        problems = schema_problems("related_news", columns("related_news"), constraints)

        self.assertEqual(problems, ["related_news constraint ck_related_news_item_scores missing"])


class CheckSchemaTests(unittest.TestCase):
    def test_missing_table_raises_inside_transaction(self):
        cur = MagicMock()
        cur.fetchone.return_value = (None,)

        with self.assertRaisesRegex(RuntimeError, "related_news_run not created"):
            _check_schema(cur)


if __name__ == "__main__":
    unittest.main()
