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


    def test_wanted_nested_candidate_heading(self):
        result = split_job_sections(
            "자격요건\n[이런 분과 함께하고 싶어요]\nPython\n"
            "우대사항\n[이런 분을 찾고 있어요]\nRedis"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "Redis")
        self.assertEqual(result["unknown_headings"], [])

    def test_wanted_technology_stack_is_not_a_requirement(self):
        result = split_job_sections(
            "자격요건\n[이런 기술 스택을 사용해요]\nJava, Kotlin\n"
            "현재 스택에 맞지 않아도 괜찮아요.\n"
            "[이런 분을 찾고 있어요]\nPython"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["unknown_headings"], [])

    def test_wanted_stack_does_not_promote_preferred(self):
        result = split_job_sections(
            "자격요건\nJava\n우대사항\n"
            "[이런 기술 스택을 사용해요]\nKotlin\n"
            "[이런 분과 함께하고 싶어요]\nPython"
        )
        self.assertEqual(result["required_text"], "Java")
        self.assertEqual(result["preferred_text"], "Python")

    def test_wanted_unknown_nested_heading_still_stops_collection(self):
        result = split_job_sections(
            "자격요건\n[이런 분을 찾고 있어요]\nPython\n"
            "[기타 내용]\nRedis"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(len(result["unknown_headings"]), 1)

    def test_wanted_informal_heading_without_context_is_reviewed(self):
        result = split_job_sections("[이런 분을 찾고 있어요]\nPython")
        self.assertEqual(result["required_text"], "")
        self.assertEqual(len(result["unknown_headings"]), 1)

    def test_wanted_heading_aliases(self):
        result = split_job_sections(
            "필수 자격요건\nPython\n[이런 분이면 더 좋아요]\nRedis\n"
            "[이런 일을 해요]\nJava"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "Redis")
        self.assertEqual(result["unknown_headings"], [])

    def test_wanted_observed_benefits_and_team_headings(self):
        for heading in (
            "이런 지원을 받아요", "합류하면 함께할 업무예요",
            "합류하게 될 팀에 대해 알려드려요", "이렇게 일해요",
            "이력서는 이렇게 작성하시는 걸 추천해요", "직무 소개",
            "Healthy to be Wealthy", "Connection & Trust", "Growth as a Team",
            "Life Comes First", "Support for Focus & Energy", "지원 서류",
            "Culture 조직 문화", "Growth 개인의 성장 지원", "Health 잘 먹고 건강하게",
        ):
            with self.subTest(heading=heading):
                result = split_job_sections(
                    f"자격요건\nPython\n[ {heading} ]\nRedis"
                )
                self.assertEqual(result["required_text"], "Python")
                self.assertEqual(result["unknown_headings"], [])

    def test_wanted_generic_stack_outside_requirements(self):
        for heading in ("기술 스택", "기술스택", "개발 환경"):
            with self.subTest(heading=heading):
                result = split_job_sections(
                    f"회사 소개\n[{heading}]\nJava\n자격요건\nPython"
                )
                self.assertEqual(result["required_text"], "Python")
                self.assertEqual(result["unknown_headings"], [])

    def test_wanted_generic_stack_inside_requirements_stays_ambiguous(self):
        result = split_job_sections("자격요건\nPython\n[기술 스택]\nJava")
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(len(result["unknown_headings"]), 1)

    def test_wanted_vague_notice_is_not_guessed(self):
        for heading in ("안내 사항", "참고사항"):
            with self.subTest(heading=heading):
                result = split_job_sections(f"자격요건\nPython\n[{heading}]\nJava")
                self.assertEqual(len(result["unknown_headings"]), 1)


    def test_wanted_unknown_subtitle_in_explicit_other_scope(self):
        result = split_job_sections(
            "포지션 상세\n[설립 이야기]\nJava\n"
            "주요업무\n[제품 구축]\nRedis\n"
            "자격요건\nPython\n혜택 및 복지\n[휴가]\nDocker"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "")
        self.assertEqual(len(result["unknown_headings"]), 3)
        self.assertEqual(len(result["nonqualification_unknown_headings"]), 3)
        self.assertEqual(result["blocking_unknown_headings"], [])

    def test_wanted_unknown_with_no_explicit_outer_scope_is_blocking(self):
        result = split_job_sections("[설립 이야기]\nJava\n자격요건\nPython")
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(len(result["blocking_unknown_headings"]), 1)

    def test_wanted_candidate_like_heading_in_other_is_blocking(self):
        result = split_job_sections(
            "포지션 상세\n[이런 분과 잘 맞아요]\nJava\n자격요건\nPython"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(len(result["blocking_unknown_headings"]), 1)

    def test_wanted_unknown_in_qualification_preserves_parent_but_blocks(self):
        result = split_job_sections(
            "자격요건\nPython\n[기타 내용]\nRedis\n"
            "[이런 분을 찾고 있어요!]\nKafka"
        )
        self.assertEqual(result["required_text"], "Python\nKafka")
        self.assertEqual(len(result["blocking_unknown_headings"]), 1)

    def test_wanted_nested_other_does_not_clear_qualification_scope(self):
        result = split_job_sections(
            "자격요건\nPython\n[지원 서류]\nJava\n[기술 스택]\nRedis"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(len(result["blocking_unknown_headings"]), 1)

    def test_wanted_new_preferred_alias_retains_role(self):
        result = split_job_sections(
            "자격요건\nPython\n[이런 경험을 가진 분이라면 더 좋아요!]\nRedis"
        )
        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "Redis")

    def test_wanted_vague_notice_inside_other_is_still_blocking(self):
        result = split_job_sections(
            "혜택 및 복지\n[참고사항]\nJava\n자격요건\nPython"
        )
        self.assertEqual(len(result["blocking_unknown_headings"]), 1)




class ObservedHeadingRegressionTests(unittest.TestCase):

    def test_required_capability_heading(self):
        from data.common.job_sections import split_job_sections

        result = split_job_sections(
            chr(10).join(["[ 주요 역량 ]", "Python 개발 경험"])
        )

        self.assertEqual(result["required_heading_count"], 1)
        self.assertEqual(result["required_text"], "Python 개발 경험")

    def test_explicit_preferred_heading(self):
        from data.common.job_sections import split_job_sections

        result = split_job_sections(chr(10).join([
            "자격요건", "Python",
            "[우리는 이런 부분을 더 중요하게 봅니다]",
            "Docker",
        ]))

        self.assertEqual(result["required_text"], "Python")
        self.assertEqual(result["preferred_text"], "Docker")

    def test_application_documents_are_not_skills(self):
        from data.common.job_sections import split_job_sections

        result = split_job_sections(chr(10).join([
            "자격요건", "Python",
            "[필수 제출서류]", "Java 프로젝트 포트폴리오",
        ]))

        self.assertEqual(result["required_text"], "Python")
        self.assertFalse(result["blocking_unknown_headings"])

    def test_generic_stack_inside_requirements_is_reviewed(self):
        from data.common.job_sections import split_job_sections

        for heading in ("[사용기술]", "[ Tech stack ]"):
            with self.subTest(heading=heading):
                result = split_job_sections(chr(10).join([
                    "자격요건", "Python", heading, "Java",
                ]))

                self.assertEqual(result["required_text"], "Python")
                self.assertTrue(result["blocking_unknown_headings"])

    def test_current_stack_is_not_required(self):
        from data.common.job_sections import split_job_sections

        result = split_job_sections(chr(10).join([
            "자격요건", "Python",
            "[지금 우리가 쓰는 기술]", "Java",
        ]))

        self.assertEqual(result["required_text"], "Python")
        self.assertFalse(result["blocking_unknown_headings"])


if __name__ == "__main__":
    unittest.main()
