"""요건 구역의 시작·종료와 본문 보존을 검증한다."""

import unittest

from data.common.job_sections import split_job_sections


class JobSectionsTests(unittest.TestCase):
    def test_standard_sections_exclude_other_content(self):
        result = split_job_sections(
            "포지션 상세\nJava 회사\n"
            "주요업무\nGo 개발\n"
            "자격요건\nPython\n"
            "우대사항\nRedis\n"
            "혜택 및 복지\nDocker 교육\n"
            "채용 전형\n기술 면접\n"
            "근무 조건\n서울"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "Redis")

    def test_inline_colon_content(self):
        result = split_job_sections(
            "자격요건 : Python, Spark\n"
            "우대사항：Kafka\n"
            "지원 안내 : GitHub 링크 제출"
        )
        self.assertEqual(result["required_text"], "Python, Spark")
        self.assertEqual(result["preferred_text"], "Kafka")

    def test_spaced_headings(self):
        result = split_job_sections(
            "자격 요건\nPython\n우대 사항\nRedis\n주요 업무\nJava"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "Redis")

    def test_decorated_headings(self):
        for heading in (
            "## 자격요건",
            "[자격요건]",
            "1. 자격요건",
            "1) 자격요건",
            "• 자격요건",
        ):
            with self.subTest(heading=heading):
                result = split_job_sections(
                    f"{heading}\nPython\n우대사항\nRedis"
                )
                self.assertEqual(result["required_text"], "Python")

    def test_english_boundaries(self):
        result = split_job_sections(
            "Requirements\nPython\n"
            "Preferred Qualifications\nRedis\n"
            "Responsibilities\nJava"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "Redis")

    def test_repeated_sections_keep_order(self):
        result = split_job_sections(
            "자격요건\nPython\n우대사항\nRedis\n"
            "자격요건\nSpark\n지원 안내\n지원서 제출"
        )
        self.assertEqual(result["required_text"], "Python\nSpark")
        self.assertEqual(result["required_heading_count"], 2)

    def test_missing_heading_has_no_body_fallback(self):
        result = split_job_sections("Python 개발자를 채용합니다.")
        self.assertEqual(result["required_text"], "")
        self.assertEqual(result["preferred_text"], "")
        self.assertEqual(result["required_heading_count"], 0)

    def test_preferred_section_is_optional(self):
        result = split_job_sections(
            "자격요건\nPython\n혜택 및 복지\nRedis 교육"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "")
        self.assertEqual(result["preferred_heading_count"], 0)

    def test_keyword_inside_sentence_is_not_heading(self):
        result = split_job_sections(
            "자격요건\n"
            "우대사항을 확인하고 지원해 주세요.\n"
            "Python 경험\n"
            "근무 조건\n서울"
        )
        self.assertEqual(
            result["required_text"],
            "우대사항을 확인하고 지원해 주세요.\nPython 경험",
        )

    def test_unknown_explicit_heading_stops_collection(self):
        result = split_job_sections(
            "자격요건\nPython\n## 추가 정보\nRedis"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(len(result["unknown_headings"]), 1)

    def test_content_bullets_are_preserved(self):
        result = split_job_sections(
            "자격요건\n- Python\n• Spark\n우대사항\n- Redis"
        )
        self.assertEqual(result["required_text"], "- Python\n• Spark")
        self.assertEqual(result["preferred_text"], "- Redis")

    def test_invalid_input(self):
        with self.assertRaises(TypeError):
            split_job_sections(None)


if __name__ == "__main__":
    unittest.main()
