"""日付境界・欠損・時差・矛盾を検証する。"""

import unittest

from datetime import date

from data.common.job_dates import (
    JobDateError,
    normalize_job_dates,
    normalize_timestamp,
    parse_date,
)


class JobDatesTests(unittest.TestCase):
    def evaluate(self, **changes):
        payload = {
            "posting_start_date": "2026-12-18",
            "posting_end_date": "2026-12-24",
            "is_always_open": "false",
            "collected_at": "2026-12-18T10:00:00+09:00",
        }
        payload.update(changes)

        return normalize_job_dates(
            payload,
            reference_date=date(2026, 12, 24),
        )

    def test_deadline_boundaries(self):
        cases = (
            ("2026-12-23", "expired", False),
            ("2026-12-24", "due_today", True),
            ("2026-12-25", "active_regular", True),
            ("2026-12-26", "due_d2", True),
            ("2026-12-27", "due_d3", True),
        )

        for deadline, status, active in cases:
            with self.subTest(deadline=deadline):
                result = self.evaluate(posting_end_date=deadline)
                self.assertEqual(result["date_status"], status)
                self.assertEqual(result["is_active"], active)

    def test_future_posting_is_hidden(self):
        result = self.evaluate(
            posting_start_date="2026-12-25",
            posting_end_date="2027-01-01",
        )
        self.assertEqual(result["date_status"], "scheduled")
        self.assertFalse(result["is_active"])
        self.assertFalse(result["general_listing_allowed"])

    def test_unknown_posted_date_is_not_filled(self):
        result = self.evaluate(posting_start_date="")
        self.assertIsNone(result["posted_at"])
        self.assertTrue(result["is_active"])

    def test_unknown_deadline_is_not_always_open(self):
        result = self.evaluate(posting_end_date="")
        self.assertEqual(result["date_status"], "unknown_deadline")
        self.assertFalse(result["is_always_open"])
        self.assertFalse(result["is_active"])
        self.assertTrue(result["general_listing_allowed"])

    def test_explicit_always_open(self):
        result = self.evaluate(
            posting_end_date="",
            is_always_open=" TRUE ",
        )
        self.assertTrue(result["is_always_open"])
        self.assertTrue(result["is_active"])

    def test_always_open_with_deadline_is_error(self):
        with self.assertRaisesRegex(
            JobDateError, "^ALWAYS_OPEN_WITH_DEADLINE$"
        ):
            self.evaluate(is_always_open="true")

    def test_posted_after_deadline_is_error(self):
        with self.assertRaisesRegex(
            JobDateError, "^POSTED_AFTER_DEADLINE$"
        ):
            self.evaluate(posting_start_date="2026-12-25")

    def test_supported_normalization(self):
        result = self.evaluate(
            posting_start_date=" 2026/12/09 ",
            is_always_open="FALSE",
        )
        self.assertEqual(result["posted_at"], "2026-12-09")
        self.assertFalse(result["is_always_open"])

    def test_same_instant_has_same_utc_value(self):
        self.assertEqual(
            normalize_timestamp("2026-12-18T10:00:00+09:00"),
            normalize_timestamp("2026-12-18T01:00:00Z"),
        )

    def test_timestamp_requires_timezone(self):
        with self.assertRaisesRegex(
            JobDateError, "^COLLECTION_TIMEZONE_REQUIRED$"
        ):
            normalize_timestamp("2026-12-18T10:00:00")

    def test_invalid_calendar_dates(self):
        for value in ("2026-02-29", "2026-13-01"):
            with self.subTest(value=value):
                with self.assertRaises(JobDateError):
                    parse_date(value)

    def test_invalid_boolean_is_not_guessed(self):
        for value in ("", "yes", "1", "null"):
            with self.subTest(value=value):
                with self.assertRaises(JobDateError):
                    self.evaluate(is_always_open=value)


if __name__ == "__main__":
    unittest.main()
