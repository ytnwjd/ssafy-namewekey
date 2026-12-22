"""기술 후보와 정책 검토 경계 및 원문 보존을 검증한다."""

import unittest

from data.common.job_skills import extract_job_skills, extract_keyword_skills


class JobSkillsTests(unittest.TestCase):
    def test_extract_keyword_skills_from_wanted_csv_string(self):
        self.assertEqual(
            extract_keyword_skills("Java, Spring Boot, NoSQL, Git"),
            ["java", "spring", "spring-boot", "git"],
        )

    def test_extract_keyword_skills_accepts_array(self):
        self.assertEqual(
            extract_keyword_skills(["Python", " AWS ", "AI"]),
            ["python", "aws"],
        )

    def test_normal_required_and_preferred(self):
        result = extract_job_skills(
            "자격요건\nPython, Kafka\n우대사항\nRedis"
        )
        self.assertEqual(
            result["required_skill_candidates"], ["python", "kafka"]
        )
        self.assertEqual(
            result["preferred_skill_candidates"], ["redis"]
        )
        self.assertFalse(result["review_required"])
        self.assertFalse(result["service_import_approved"])

    def test_required_wins_without_erasing_detection_evidence(self):
        result = extract_job_skills(
            "자격요건\nPython\n우대사항\nPython, Redis"
        )
        self.assertEqual(
            result["detected_preferred_skills"], ["python", "redis"]
        )
        self.assertEqual(
            result["preferred_skill_candidates"], ["redis"]
        )

    def test_non_requirement_sections_are_excluded(self):
        result = extract_job_skills(
            "주요업무\nJava\n자격요건\nPython\n"
            "혜택 및 복지\nDocker 교육"
        )
        self.assertEqual(
            result["required_skill_candidates"], ["python"]
        )

    def test_negation_holds_candidates_and_preserves_evidence(self):
        for text in (
            "Python 경험 없어도 지원 가능합니다.",
            "Python 필수 아님",
            "Python 경험 무관",
        ):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertTrue(result["review_required"])
                self.assertIn(
                    "NEGATED_SKILL_REVIEW_REQUIRED",
                    result["review_reasons"],
                )
                self.assertEqual(result["required_skill_candidates"], [])
                self.assertIn(
                    "python", result["detected_required_skills"]
                )
                self.assertEqual(
                    result["review_evidence"][0]["text"], text
                )

    def test_alternatives_are_not_all_mandatory(self):
        for text in (
            "Python 또는 Java",
            "Python OR Java",
            "Python 혹은 Java",
            "Python, Java 중 하나",
        ):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertIn(
                    "ALTERNATIVE_SKILL_POLICY_PENDING",
                    result["review_reasons"],
                )
                self.assertEqual(result["required_skill_candidates"], [])

    def test_alternative_with_unregistered_name_is_held(self):
        result = extract_job_skills("자격요건\nPython 또는 Ansible")
        self.assertTrue(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])

    def test_education_alternative_separated_from_skills(self):
        result = extract_job_skills(
            "자격요건\n학사 또는 동등한 실무 경험 / Python"
        )
        self.assertFalse(result["review_required"])
        self.assertEqual(
            result["required_skill_candidates"], ["python"]
        )

    def test_overlapping_extractor_output_is_preserved(self):
        result = extract_job_skills("자격요건\nReact Native")
        self.assertEqual(
            result["required_skill_candidates"],
            ["react", "react-native"],
        )

    def test_unsupported_spellings_are_not_inferred(self):
        result = extract_job_skills("자격요건\nTS, JS, pandas")
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["required_text"], "TS, JS, pandas")
        self.assertFalse(result["semantic_validation_complete"])

    def test_unregistered_text_is_preserved(self):
        text = "자격요건\nAnsible, Helm"
        result = extract_job_skills(text)
        self.assertEqual(result["raw_text"], text)
        self.assertEqual(result["required_text"], "Ansible, Helm")
        self.assertEqual(result["required_skill_candidates"], [])

    def test_missing_heading_has_no_fallback(self):
        result = extract_job_skills("Python 개발자를 채용합니다.")
        self.assertIn(
            "REQUIRED_SECTION_MISSING", result["review_reasons"]
        )
        self.assertEqual(result["required_skill_candidates"], [])

    def test_unknown_heading_requires_review(self):
        result = extract_job_skills(
            "자격요건\nPython\n## 기타 안내\nRedis"
        )
        self.assertIn(
            "UNKNOWN_SECTION_HEADING", result["review_reasons"]
        )
        self.assertEqual(result["required_skill_candidates"], [])

    def test_preferred_negation_also_blocks_automatic_candidates(self):
        result = extract_job_skills(
            "자격요건\nPython\n우대사항\nJava 경험 없어도 됩니다."
        )
        self.assertTrue(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["preferred_skill_candidates"], [])


if __name__ == "__main__":
    unittest.main()
