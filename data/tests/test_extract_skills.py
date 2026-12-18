"""공통 기술 추출 모듈의 계약 및 기존 정책 호환성 검증."""

import ast
import unittest

from pathlib import Path

from data.common.extract_skills import extract_skills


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


if __name__ == "__main__":
    unittest.main()
