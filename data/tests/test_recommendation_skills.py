import tempfile
import unittest
from pathlib import Path

from common.skill_dictionary import load_dictionary
from recommendation.features import DEFAULT_SKILLS_PATH, extract_skills, load_skill_patterns
from tests.test_recommendation_features import FIXTURE


# regex는 필수 의존성이다 (data/requirements.txt). 없으면 건너뛰지 않고 setUpClass에서 실패한다
class SkillExtractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patterns = load_skill_patterns()

    def skills(self, text):
        """기본 스킬 사전으로 찾은 slug 집합."""
        return extract_skills(text, self.patterns)

    def test_patterns_cover_dictionary(self):
        slugs = {skill["slug"] for skill in load_dictionary(DEFAULT_SKILLS_PATH)}

        self.assertEqual(set(self.patterns), slugs)

    def test_fixture_skill_slugs_match_titles(self):
        for article, _ in FIXTURE.values():
            with self.subTest(article=article.id):
                text = f"{article.title} {article.summary}"

                self.assertEqual(self.skills(text), article.skill_slugs)

    def test_alias_with_korean_particle(self):
        self.assertEqual(self.skills("카프카를 도입하고 Flink로 처리"), {"kafka", "flink"})

    def test_alias_inside_longer_word_is_not_matched(self):
        self.assertEqual(self.skills("JavaScript 프레임워크"), {"javascript"})

    def test_special_character_aliases(self):
        self.assertEqual(
            self.skills("C++와 C# 그리고 .NET, Node.js 서버"),
            {"cpp", "csharp", "dotnet", "nodejs"},
        )
        self.assertEqual(self.skills("C#을 쓰는 게임 서버"), {"csharp"})

    def test_special_character_alias_does_not_match_shorter_skill(self):
        self.assertEqual(self.skills("C++ 개발자"), {"cpp"})
        self.assertEqual(self.skills("ASP.NET Core 전환"), {"aspnet"})
        self.assertEqual(self.skills("C 언어로 짠 커널"), {"c"})

    def test_repeated_mentions_count_once(self):
        result = self.skills("Kafka 도입 뒤 Kafka 운영, 카프카 장애 회고")

        self.assertEqual(result, {"kafka"})
        self.assertIsInstance(result, frozenset)

    def test_case_policy(self):
        self.assertIn("kafka", self.skills("kafka 운영"))
        self.assertNotIn("go", self.skills("let's go"))
        self.assertIn("go", self.skills("Go 서버"))

    def test_empty_text(self):
        self.assertEqual(self.skills(None), frozenset())
        self.assertEqual(self.skills(""), frozenset())

    def test_custom_dictionary(self):
        content = (
            "skills:\n"
            "  - slug: kafka\n"
            "    name: Kafka\n"
            "    category: data\n"
            "    roles: [data]\n"
            "    parent: null\n"
            '    aliases: ["Kafka"]\n'
            "    is_strict: false\n"
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "skills.yaml"
            path.write_text(content, encoding="utf-8")
            patterns = load_skill_patterns(path)

        self.assertEqual(extract_skills("Kafka와 Flink", patterns), {"kafka"})
