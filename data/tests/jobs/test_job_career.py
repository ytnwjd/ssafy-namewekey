"""경력 표현, 숫자 범위, 미지원 조건 처리를 검증한다."""

import unittest

from data.common.job_career import (
    CareerPolicyPending,
    JobCareerError,
    normalize_job_career,
)


class JobCareerTests(unittest.TestCase):
    def evaluate(self, text, minimum, maximum):
        return normalize_job_career({
            "experience": text,
            "career_min": minimum,
            "career_max": maximum,
        })

    def test_supported_expressions(self):
        cases = [
            ("신입", "0", "0", "new", True),
            ("경력 무관", "0", "", "any", True),
            ("신입 이상", "0", "", "any", True),
            ("신입 가능(인턴 경험 인정)", "0", "", "new", True),
            ("신입 및 경력 지원 가능", "0", "", "any", True),
            ("신입~경력 3년", "0", "3", "any", True),
            ("경력 1년 이하", "0", "1", "any", True),
            ("경력 3년 이하", "0", "3", "any", True),
        ]

        for years in (1, 2, 3, 5, 7, 10):
            cases.append((
                f"경력 {years}년 이상",
                str(years), "", "experienced", False,
            ))

        for lower, upper in ((1, 3), (2, 5), (3, 7), (5, 10)):
            cases.append((
                f"경력 {lower}~{upper}년",
                str(lower), str(upper), "experienced", False,
            ))

        cases.append((
            "경력 1 - 3년", "1", "3", "experienced", False,
        ))

        for text, minimum, maximum, career_type, eligible in cases:
            with self.subTest(text=text):
                result = self.evaluate(text, minimum, maximum)
                self.assertEqual(result["experience_raw"], text)
                self.assertEqual(result["career_type"], career_type)
                self.assertEqual(result["career_min"], int(minimum))
                self.assertEqual(
                    result["career_max"],
                    int(maximum) if maximum else None,
                )
                self.assertEqual(
                    result["new_graduate_eligible"], eligible
                )

    def test_range_spelling_normalization(self):
        result = self.evaluate("경력 1 - 3년", "1", "3")
        self.assertEqual(
            result["experience_normalized"], "경력 1~3년"
        )

    def test_unknown_upper_bound_is_not_zero(self):
        result = self.evaluate("경력 무관", "0", "")
        self.assertIsNone(result["career_max"])

    def test_original_condition_is_preserved(self):
        result = self.evaluate("  신입  ", "0", "0")
        self.assertEqual(result["experience_raw"], "  신입  ")
        self.assertEqual(result["experience_normalized"], "신입")

    def test_text_numeric_conflict(self):
        with self.assertRaisesRegex(
            JobCareerError, "^CAREER_TEXT_NUMERIC_MISMATCH$"
        ):
            self.evaluate("경력 3년 이상", "0", "")

    def test_reversed_numeric_range(self):
        with self.assertRaisesRegex(
            JobCareerError, "^CAREER_MIN_EXCEEDS_MAX$"
        ):
            self.evaluate("경력 5~3년", "5", "3")

    def test_fractional_career_is_not_rounded(self):
        for text, minimum in (
            ("경력 1.5년 이상", "1.5"),
            ("경력 1년 이상", "1.5"),
        ):
            with self.subTest(text=text):
                with self.assertRaises(CareerPolicyPending):
                    self.evaluate(text, minimum, "")

    def test_complex_condition_is_not_guessed(self):
        with self.assertRaisesRegex(
            CareerPolicyPending, "^UNSUPPORTED_CAREER_CONDITION$"
        ):
            self.evaluate("개발 3년 및 리딩 1년", "", "")

    def test_invalid_numeric_values(self):
        for value in ("-1", "nan", "1년", "1e2"):
            with self.subTest(value=value):
                with self.assertRaises(JobCareerError):
                    self.evaluate("경력 1년 이상", value, "")

    def test_missing_minimum_is_not_zero(self):
        with self.assertRaisesRegex(
            JobCareerError, "^CAREER_TEXT_NUMERIC_MISMATCH$"
        ):
            self.evaluate("경력 무관", "", "")


if __name__ == "__main__":
    unittest.main()
