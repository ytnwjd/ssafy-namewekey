"""공통 기술 추출 모듈의 계약 및 기존 정책 호환성 검증."""

import ast
import unittest
import unicodedata

from pathlib import Path

from data.common.extract_skills import extract_skills
from data.common.skill_dictionary import (
    DEFAULT_PATH,
    load_dictionary,
)


SPARK_TEST_PATH = (
    Path(__file__).resolve().parent
    / "batch"
    / "verify_skill_dictionary_spark.py"
)


def load_spark_match_cases():
    """Spark 테스트 파일에서 MATCH_CASES 리터럴만 읽는다."""

    source = SPARK_TEST_PATH.read_text(encoding="utf-8")

    tree = ast.parse(source)

    for node in tree.body:

        if not isinstance(node, ast.Assign):
            continue

        for target in node.targets:

            if (
                isinstance(target, ast.Name)
                and target.id == "MATCH_CASES"
            ):
                return ast.literal_eval(node.value)

    raise RuntimeError("MATCH_CASES not found")


class ExtractSkillsTests(unittest.TestCase):

    def test_empty_text(self):
        self.assertEqual(extract_skills(""), [])
        self.assertEqual(extract_skills("   "), [])

    def test_invalid_input(self):
        for value in (None, 123, [], {}):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):
                    extract_skills(value)

    def test_return_type(self):
        result = extract_skills("Python")

        self.assertIsInstance(result, list)

        self.assertTrue(
            all(isinstance(value, str) for value in result)
        )

    def test_first_appearance_order(self):
        self.assertEqual(
            extract_skills("Kafka, Python, Java, Kafka"),
            ["kafka", "python", "java"],
        )

    def test_reverse_order(self):
        self.assertEqual(
            extract_skills("Java, Python, Kafka"),
            ["java", "python", "kafka"],
        )

    def test_duplicate_aliases(self):
        self.assertEqual(
            extract_skills("Python, 파이썬, PYTHON3"),
            ["python"],
        )

    def test_same_position_order(self):
        cases = {
            "React Native": [
                "react",
                "react-native",
            ],
            "Spring Data JPA": [
                "spring",
                "spring-data-jpa",
                "jpa",
            ],
            "GitHub Actions": [
                "github",
                "github-actions",
            ],
            "Docker Compose": [
                "docker",
                "docker-compose",
            ],
        }

        for text, expected in cases.items():

            with self.subTest(text=text):

                self.assertEqual(
                    extract_skills(text),
                    expected,
                )

    def test_result_mutation_isolation(self):
        result = extract_skills("Python")

        result.append("invalid")

        self.assertEqual(
            extract_skills("Python"),
            ["python"],
        )

    def test_repeated_execution(self):
        text = "Kafka, Spark, Python, Kafka"

        expected = extract_skills(text)

        for _ in range(10):
            self.assertEqual(
                extract_skills(text),
                expected,
            )

    def test_existing_spark_match_cases(self):
        groups = load_spark_match_cases()

        self.assertTrue(groups)

        case_count = 0

        for group, cases in groups.items():

            for text, expected in cases.items():

                case_count += 1

                with self.subTest(group=group, text=text):

                    actual = extract_skills(text)

                    self.assertSetEqual(
                        set(actual),
                        set(expected),
                    )

                    self.assertEqual(
                        len(actual),
                        len(set(actual)),
                    )

        print(
            f"\nSPARK_REFERENCE_CASE_COUNT: {case_count}"
        )




class UnicodeNormalizationTests(unittest.TestCase):
    """NFC/NFD 입력에 대한 기술 추출 결과를 검증한다."""

    def test_nfc_korean_alias(self):
        self.assertEqual(
            extract_skills("파이썬"),
            ["python"],
        )

    def test_nfd_korean_alias(self):
        text = unicodedata.normalize("NFD", "파이썬")

        self.assertEqual(
            extract_skills(text),
            ["python"],
        )

    def test_mixed_unicode_forms(self):
        text = (
            "파이썬, "
            + unicodedata.normalize("NFD", "카프카")
        )

        self.assertEqual(
            extract_skills(text),
            ["python", "kafka"],
        )

    def test_nfd_korean_particles(self):
        cases = {
            "Python을": ["python"],
            "Kafka에서": ["kafka"],
            "파이썬을": ["python"],
            "카프카와": ["kafka"],
        }

        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(
                    extract_skills(
                        unicodedata.normalize("NFD", text)
                    ),
                    expected,
                )

    def test_english_only_regression(self):
        self.assertEqual(
            extract_skills("Kafka, Python"),
            ["kafka", "python"],
        )

    def test_mixed_skill_order(self):
        text = unicodedata.normalize(
            "NFD",
            "Kafka, 파이썬, Java",
        )

        self.assertEqual(
            extract_skills(text),
            ["kafka", "python", "java"],
        )

    def test_duplicate_unicode_aliases(self):
        text = (
            "파이썬, Python, "
            + unicodedata.normalize("NFD", "파이썬")
        )

        self.assertEqual(
            extract_skills(text),
            ["python"],
        )

    def test_invalid_word_boundaries(self):
        for text in (
            "초급파이썬",
            "파이썬개발",
            "Python개발",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    extract_skills(
                        unicodedata.normalize("NFD", text)
                    ),
                    [],
                )

    def test_all_korean_dictionary_aliases(self):
        skills = load_dictionary(DEFAULT_PATH)

        alias_count = 0

        for skill in skills:
            slug = skill["slug"]

            for alias in skill["aliases"]:
                if not any(
                    0xAC00 <= ord(char) <= 0xD7A3
                    or 0x1100 <= ord(char) <= 0x11FF
                    or 0xA960 <= ord(char) <= 0xA97F
                    or 0xD7B0 <= ord(char) <= 0xD7FF
                    for char in alias
                ):
                    continue

                alias_count += 1

                with self.subTest(slug=slug, alias=alias):
                    nfc = unicodedata.normalize(
                        "NFC", alias
                    )

                    nfd = unicodedata.normalize(
                        "NFD", alias
                    )

                    expected = extract_skills(nfc)
                    actual = extract_skills(nfd)

                    self.assertIn(slug, expected)

                    self.assertEqual(actual, expected)

        self.assertGreater(alias_count, 0)

        print(
            f"\nKOREAN_ALIAS_UNICODE_CASE_COUNT: {alias_count}"
        )

    def test_nfd_spark_reference_cases(self):
        groups = load_spark_match_cases()

        case_count = 0

        for group, cases in groups.items():
            for text, expected in cases.items():
                case_count += 1

                with self.subTest(group=group, text=text):
                    actual = extract_skills(
                        unicodedata.normalize("NFD", text)
                    )

                    self.assertSetEqual(
                        set(actual),
                        set(expected),
                    )

                    self.assertEqual(
                        len(actual),
                        len(set(actual)),
                    )

        self.assertGreater(case_count, 0)

        print(
            f"\nNFD_SPARK_REFERENCE_CASE_COUNT: {case_count}"
        )


if __name__ == "__main__":
    unittest.main()
