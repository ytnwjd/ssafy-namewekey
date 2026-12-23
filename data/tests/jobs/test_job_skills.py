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
            "Python 또는 Java", "Python OR Java", "Python 혹은 Java",
            "Python, Java 중 하나", "Python 또는 Java 개발 경험",
        ):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertFalse(result["review_required"])
                self.assertEqual(result["required_skill_candidates"], [])
                self.assertEqual(result["alternative_skill_groups"], [
                    {"skills": ["java", "python"], "is_required": True},
                ])

    def test_mixed_and_or_is_not_guessed(self):
        for text in (
            "Python, Java 또는 Kotlin", "Python 또는 Java / Kotlin",
            "Python 또는 Java와 Docker", "Python 또는 Java\nJava 또는 Kotlin",
            "Python 또는 Java\nPython",
        ):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertTrue(result["review_required"])
                self.assertEqual(result["alternative_skill_groups"], [])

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


    def test_wanted_nested_sections_keep_only_requirement_skills(self):
        text = (
            "자격요건\n[이런 기술 스택을 사용해요]\nJava, Kotlin\n"
            "현재 스택에 맞지 않아도 괜찮아요.\n"
            "[이런 분을 찾고 있어요]\nPython\n"
            "[이런 분이면 더 좋아요]\nRedis"
        )
        result = extract_job_skills(text)
        self.assertEqual(result["required_skill_candidates"], ["python"])
        self.assertEqual(result["preferred_skill_candidates"], ["redis"])
        self.assertFalse(result["review_required"])
        self.assertFalse(result["semantic_validation_complete"])
        self.assertFalse(result["service_import_approved"])
        self.assertEqual(result["raw_text"], text)

    def test_wanted_nested_sections_support_explicit_alternative(self):
        result = extract_job_skills(
            "자격요건\n[이런 분과 함께하고 싶어요]\nPython 또는 Java"
        )
        self.assertFalse(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["alternative_skill_groups"], [
            {"skills": ["java", "python"], "is_required": True},
        ])

    def test_wanted_nested_sections_preserve_negation_policy(self):
        result = extract_job_skills(
            "자격요건\n[이런 분을 찾고 있어요]\nPython 경험 없어도 됩니다."
        )
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertIn("NEGATED_SKILL_REVIEW_REQUIRED", result["review_reasons"])

    def test_wanted_benefits_do_not_block_confirmed_skills(self):
        result = extract_job_skills(
            "자격요건\nPython\n우대사항\nRedis\n[이런 지원을 받아요]\nJava 교육"
        )
        self.assertEqual(result["required_skill_candidates"], ["python"])
        self.assertEqual(result["preferred_skill_candidates"], ["redis"])
        self.assertFalse(result["review_required"])

    def test_wanted_ambiguous_stack_does_not_invent_requirements(self):
        result = extract_job_skills("자격요건\nPython\n[기술 스택]\nJava")
        self.assertTrue(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["preferred_skill_candidates"], [])


    def test_wanted_outer_scope_unknown_does_not_block(self):
        result = extract_job_skills(
            "포지션 상세\n[설립 이야기]\nJava\n"
            "자격요건\nPython\n혜택 및 복지\n[휴가]\nDocker"
        )
        self.assertEqual(result["required_skill_candidates"], ["python"])
        self.assertFalse(result["review_required"])
        self.assertFalse(result["service_import_approved"])
        self.assertEqual(len(result["nonqualification_unknown_headings"]), 2)

    def test_wanted_review_only_candidates_are_not_automatic(self):
        result = extract_job_skills(
            "자격요건\nPython\nJava 또는 Kotlin 중 프로젝트 경험\n우대사항\nRedis"
        )
        self.assertTrue(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["preferred_skill_candidates"], [])
        self.assertEqual(result["review_only_required_candidates"], ["python"])
        self.assertEqual(result["review_only_preferred_candidates"], ["redis"])
        self.assertEqual(result["ambiguous_skill_slugs"], ["java", "kotlin"])
        self.assertFalse(result["semantic_validation_complete"])
        self.assertFalse(result["service_import_approved"])

    def test_wanted_ambiguous_slug_excluded_across_sections(self):
        result = extract_job_skills(
            "자격요건\nPython, Java\n우대사항\nJava 또는 Kotlin\nRedis"
        )
        self.assertEqual(result["review_only_required_candidates"], ["python"])
        self.assertEqual(result["review_only_preferred_candidates"], ["redis"])

    def test_preferred_group_with_required_singleton(self):
        result = extract_job_skills("자격요건\nPython\n우대사항\nRedis 또는 Kafka")
        self.assertFalse(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], ["python"])
        self.assertEqual(result["preferred_skill_candidates"], [])
        self.assertEqual(result["alternative_skill_groups"], [
            {"skills": ["kafka", "redis"], "is_required": False},
        ])

    def test_group_with_unknown_heading_is_held(self):
        result = extract_job_skills("자격요건\nPython 또는 Java\n[기타 조건]\nKotlin")
        self.assertTrue(result["review_required"])
        self.assertEqual(result["alternative_skill_groups"], [])

    def test_wanted_unknown_qualifier_never_auto_exports_partial(self):
        result = extract_job_skills("자격요건\nPython\n[기타 조건]\nJava")
        self.assertTrue(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["review_only_required_candidates"], ["python"])

    def test_spring_boot_does_not_require_parent_spring(self):
        result = extract_job_skills("자격요건\nSpring Boot")
        self.assertEqual(result["detected_required_skills"], ["spring", "spring-boot"])
        self.assertEqual(result["required_skill_candidates"], ["spring-boot"])

    def test_spring_framework_spring_boot_parent_is_not_double_scored(self):
        result = extract_job_skills("자격요건\nSpring Framework(Spring Boot)")
        self.assertEqual(result["detected_required_skills"], ["spring", "spring-boot"])
        self.assertEqual(result["required_skill_candidates"], ["spring-boot"])

    def test_independent_spring_and_spring_boot_requirements_are_preserved(self):
        result = extract_job_skills("자격요건\nSpring과 Spring Boot")
        self.assertEqual(result["required_skill_candidates"], ["spring", "spring-boot"])

    def test_spring_data_jpa_remains_a_distinct_requirement(self):
        result = extract_job_skills("자격요건\nSpring Data JPA")
        self.assertEqual(
            result["required_skill_candidates"],
            ["spring", "spring-data-jpa", "jpa"],
        )

    def test_open_ended_language_list_is_held_for_review(self):
        result = extract_job_skills(
            "자격요건\nPython, TypeScript 등 하나 이상의 프로그래밍 언어"
        )
        self.assertTrue(result["review_required"])
        self.assertIn("AMBIGUOUS_SKILL_LIST_REVIEW_REQUIRED", result["review_reasons"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["alternative_skill_groups"], [])
        self.assertTrue(any(
            evidence["text"].startswith("Python, TypeScript")
            and "AMBIGUOUS_SKILL_LIST_REVIEW_REQUIRED" in evidence["reason_codes"]
            for evidence in result["review_evidence"]
        ))

    def test_open_ended_queue_and_cloud_lists_are_not_closed_or_groups(self):
        for text, skills in (
            ("Kafka, SQS, RabbitMQ 등 메시지 큐", ["kafka", "rabbitmq"]),
            ("AWS, GCP 등 클라우드 환경", ["aws", "gcp"]),
        ):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertTrue(result["review_required"])
                self.assertIn("AMBIGUOUS_SKILL_LIST_REVIEW_REQUIRED", result["review_reasons"])
                self.assertEqual(result["required_skill_candidates"], [])
                self.assertEqual(result["alternative_skill_groups"], [])
                self.assertEqual(result["detected_required_skills"], skills)

    def test_html_css_conventional_pair_is_conjunctive(self):
        for text in ("HTML/CSS 기반 개발 경험", "TypeScript, HTML/CSS 기반으로 개발"):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertFalse(result["review_required"])
                self.assertEqual(set(result["required_skill_candidates"]),
                                 set(result["detected_required_skills"]))
                self.assertTrue({"html", "css"} <= set(result["required_skill_candidates"]))
                self.assertEqual(result["alternative_skill_groups"], [])

    def test_html_css_does_not_bypass_other_ambiguity(self):
        for text in ("HTML/CSS, Java/Kotlin", "HTML/CSS 등 웹 기술", "HTML/CSS 경험 없어도 지원 가능"):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertTrue(result["review_required"])
                self.assertEqual(result["required_skill_candidates"], [])

    def test_slash_list_is_held_without_creating_an_or_group(self):
        result = extract_job_skills("자격요건\nJavaScript / TypeScript")
        self.assertTrue(result["review_required"])
        self.assertIn("AMBIGUOUS_SKILL_LIST_REVIEW_REQUIRED", result["review_reasons"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["alternative_skill_groups"], [])

    def test_database_terms_are_not_treated_as_open_ended_lists(self):
        for text, expected in (
            ("MySQL 등 RDBMS", ["mysql"]),
            ("PostgreSQL 등 관계형 데이터베이스", ["postgresql"]),
        ):
            with self.subTest(text=text):
                result = extract_job_skills(f"자격요건\n{text}")
                self.assertFalse(result["review_required"])
                self.assertEqual(result["required_skill_candidates"], expected)

    def test_confirmed_and_requirement_survives_an_unresolved_required_list(self):
        result = extract_job_skills(
            "자격요건\nJava\nPython, TypeScript 등 하나 이상의 프로그래밍 언어"
        )
        self.assertTrue(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["review_only_required_candidates"], ["java"])
        self.assertIn(
            "python",
            result["ambiguous_skill_slugs"],
        )

    def test_confirmed_or_group_is_preserved_as_review_only_with_open_list(self):
        result = extract_job_skills(
            "자격요건\nJava 또는 Kotlin\n우대사항\nAWS, GCP 등 클라우드 환경"
        )
        self.assertTrue(result["review_required"])
        self.assertEqual(result["alternative_skill_groups"], [])
        self.assertEqual(result["review_only_alternative_groups"], [
            {"skills": ["java", "kotlin"], "is_required": True},
        ])

    def test_unresolved_required_list_never_exports_a_partial_required_candidate(self):
        result = extract_job_skills(
            "자격요건\nJava, Kotlin 등 하나 이상의 프로그래밍 언어"
        )
        self.assertTrue(result["review_required"])
        self.assertEqual(result["required_skill_candidates"], [])
        self.assertEqual(result["review_only_required_candidates"], [])




class SharedExperienceAlternativeTests(unittest.TestCase):

    def test_shared_experience_suffix(self):
        cases = [
            ("Python 또는 Java",
             ["java", "python"]),
            ("Python 또는 Java 개발 경험",
             ["java", "python"]),
            ("Java 또는 Kotlin 기반 개발 경험",
             ["java", "kotlin"]),
            ("AWS 또는 GCP 기반 경험",
             ["aws", "gcp"]),
            ("Python 또는 Kotlin 개발 실무 경험",
             ["kotlin", "python"]),
            ("Java 혹은 Python 기반 실무 경험",
             ["java", "python"]),
        ]

        for text, expected in cases:
            with self.subTest(text=text):
                result = extract_job_skills(
                    "자격요건" + chr(10) + text
                )

                self.assertFalse(
                    result["review_required"],
                    result["review_reasons"],
                )

                self.assertEqual(
                    result["required_skill_candidates"],
                    [],
                )

                self.assertEqual(
                    result["alternative_skill_groups"],
                    [{
                        "skills": expected,
                        "is_required": True,
                    }],
                )

    def test_preferred_shared_experience_suffix(self):
        result = extract_job_skills(
            chr(10).join([
                "자격요건",
                "Java 개발 경험",
                "우대사항",
                "AWS 또는 GCP 기반 경험",
            ])
        )

        self.assertFalse(
            result["review_required"],
            result["review_reasons"],
        )

        self.assertEqual(
            result["required_skill_candidates"],
            ["java"],
        )

        self.assertEqual(
            result["alternative_skill_groups"],
            [{
                "skills": ["aws", "gcp"],
                "is_required": False,
            }],
        )

    def test_ambiguous_conditions_remain_held(self):
        cases = [
            "Java 또는 UnregisteredTechnologyXYZ 기반 개발 경험",
            "Java 또는 Kotlin / Python 기반 개발 경험",
            "Java 또는 Kotlin 기반 개발 경험 없어도 됩니다",
            "Java 또는 Kotlin과 Python 기반 개발 경험",
            "Java 또는 Kotlin 기반 개발 경험" + chr(10) + "Java",
        ]

        for text in cases:
            with self.subTest(text=text):
                result = extract_job_skills(
                    "자격요건" + chr(10) + text
                )

                self.assertTrue(
                    result["review_required"]
                )

                self.assertEqual(
                    result["alternative_skill_groups"],
                    [],
                )

                self.assertEqual(
                    result["required_skill_candidates"],
                    [],
                )




class ObservedAlternativeRegressionTests(unittest.TestCase):

    def test_observed_alternative_expressions(self):
        from data.common.job_skills import explicit_alternative

        cases = [
            (
                "Java 또는 Kotlin 기반 서버 애플리케이션 개발 경험",
                {"java", "kotlin"},
            ),
            (
                "AWS 또는 GCP 환경에서 인프라를 구축하거나 운영한 경험이 있는 분",
                {"aws", "gcp"},
            ),
            (
                "React 또는 Angular를 능숙하게 활용해 서비스를 개발해보신 분",
                {"react", "angular"},
            ),
            (
                "Java, JavaScript, Python 중 하나 이상을 활용한 백엔드 개발 경험이 있으신 분",
                {"java", "javascript", "python"},
            ),
            (
                "Vue.js (또는 React)에 대한 깊은 이해와 실무 경험이 있으신 분",
                {"vue", "react"},
            ),
            (
                "Java, Kotlin, Golang 중 하나의 언어로 프로젝트를 완성해 본 경험",
                {"java", "kotlin", "go"},
            ),
            (
                "Kotlin 또는 TypeScript 기반 개발 경험",
                {"kotlin", "typescript"},
            ),
            (
                "AWS 또는 GCP 클라우드 인프라 운영 경험이 있으신 분",
                {"aws", "gcp"},
            ),
        ]

        for expression, expected in cases:
            with self.subTest(expression=expression):
                self.assertEqual(
                    set(explicit_alternative(expression) or []),
                    expected,
                )

    def test_ambiguous_expressions_are_not_guessed(self):
        from data.common.job_skills import explicit_alternative

        cases = [
            "Kotlin/Java + Spring Boot 또는 Node.js",
            "SQL 또는 NoSQL DB 설계 및 쿼리 튜닝 경험",
            "Java 또는 Kotlin과 Spring Boot",
            "TypeScript(Node.js) 또는 Java",
            "Python 또는 Ansible 개발 경험",
            "Java 또는 Kotlin 경험이 없어도",
            "React 또는 유사 프레임워크(Vue, Svelte 등)",
            "Kubernetes 학습 또는 사용 경험",
        ]

        for expression in cases:
            with self.subTest(expression=expression):
                self.assertIsNone(explicit_alternative(expression))

    def test_actual_group_extraction(self):
        from data.common.job_skills import extract_job_skills

        result = extract_job_skills(chr(10).join([
            "자격요건",
            "Java 또는 Kotlin 기반 서버 애플리케이션 개발 경험",
            "Docker",
            "우대사항",
            "AWS 또는 GCP 클라우드 인프라 운영 경험이 있으신 분",
        ]))

        self.assertFalse(result["review_required"])

        self.assertEqual(
            set(result["required_skill_candidates"]),
            {"docker"},
        )

        groups = {
            (frozenset(group["skills"]), group["is_required"])
            for group in result["alternative_skill_groups"]
        }

        self.assertEqual(groups, {
            (frozenset({"java", "kotlin"}), True),
            (frozenset({"aws", "gcp"}), False),
        })



if __name__ == "__main__":
    unittest.main()
