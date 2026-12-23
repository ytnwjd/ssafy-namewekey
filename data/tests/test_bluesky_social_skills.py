import unittest

from consumer.bluesky_skills import (
    extract_bluesky_skills,
    make_skill_id_extractor,
)


class BlueskySocialSkillsTests(unittest.TestCase):
    def test_ambiguous_terms(self):
        for text, slug in (
            ("Go home", "go"),
            ("Vitamin C is important", "c"),
            ("Plan C", "c"),
            ("Go to the store", "go"),
        ):
            with self.subTest(text=text):
                self.assertNotIn(
                    slug,
                    extract_bluesky_skills(text),
                )

    def test_explicit_technical_context(self):
        for text, slug in (
            ("Golang developer", "go"),
            ("Go programming", "go"),
            ("Go 1.23", "go"),
            ("Go 언어", "go"),
            ("고랭", "go"),
            ("C programming", "c"),
            ("written in C", "c"),
            ("C 언어", "c"),
            ("C/C++", "c"),
        ):
            with self.subTest(text=text):
                self.assertIn(
                    slug,
                    extract_bluesky_skills(text),
                )

    def test_golang_case_and_boundaries(self):
        for text in ("golang", "GOLANG", "Golang", "#golang"):
            with self.subTest(text=text):
                self.assertIn("go", extract_bluesky_skills(text))

        for text in ("golangish", "mygolang", "https://example.com/golang"):
            with self.subTest(text=text):
                self.assertNotIn("go", extract_bluesky_skills(text))

        self.assertEqual(
            extract_bluesky_skills("Golang golang GOLANG Go programming").count("go"), 1
        )
        self.assertEqual(make_skill_id_extractor({"go": "2"})("golang"), ["2"])

    def test_url_not_counted(self):
        text = "Read https://example.com/python.html"
        slugs = extract_bluesky_skills(text)

        self.assertNotIn("python", slugs)
        self.assertNotIn("html", slugs)

    def test_real_skills_preserved(self):
        slugs = extract_bluesky_skills(
            "Python Kafka Flink React Kubernetes"
        )

        self.assertTrue(
            {
                "python",
                "kafka",
                "flink",
                "react",
                "kubernetes",
            }.issubset(slugs)
        )

    def test_cpp_csharp_not_c(self):
        slugs = extract_bluesky_skills(
            "C++ programming and C# programming"
        )

        self.assertIn("cpp", slugs)
        self.assertIn("csharp", slugs)
        self.assertNotIn("c", slugs)

    def test_id_mapping(self):
        extractor = make_skill_id_extractor({
            "c": "1",
            "go": "2",
            "python": "3",
        })

        self.assertEqual(
            extractor("Go home. Vitamin C. Python Kafka."),
            ["3"],
        )


if __name__ == "__main__":
    unittest.main()
