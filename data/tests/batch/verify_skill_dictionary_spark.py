"""배치 Spark 의존성으로 스킬 매칭을 검증한다. JDBC와 외부 서비스는 호출하지 않는다."""

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from pyspark.sql import SparkSession, functions as F

from news_daily import aggregate, load_skills
from skill_matcher import PARTICLES

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "skills.yaml"

# Complete slug sets from the current independent patterns, including known overlaps.
MATCH_CASES = {
    "nested": {
        "Spring Data JPA": ("jpa", "spring", "spring-data-jpa"),
        "Hugging Face Transformers": ("huggingface", "transformers"),
        "AWS EC2": ("aws", "ec2"),
        "AWS S3": ("aws", "s3"),
        "GitHub Actions": ("github", "github-actions"),
        "SQL Server": ("mssql", "sql"),
        "Docker Compose": ("docker", "docker-compose"),
        "도커 컴포즈": ("docker", "docker-compose"),
        "React Native": ("react", "react-native"),
        "리액트 네이티브": ("react", "react-native"),
        "Django REST Framework": ("django", "drf"),
        "Redux Toolkit": ("redux", "redux-toolkit"),
    },
    "separate_mentions": {
        "React.js, React Native": ("react", "react-native"),
        "Docker, Docker Compose": ("docker", "docker-compose"),
        "JPA, Spring Data JPA": ("jpa", "spring", "spring-data-jpa"),
        "AWS, Amazon EC2": ("aws", "ec2"),
        "GitHub, GitHub Actions": ("github", "github-actions"),
    },
    "official_and_korean": {
        "Hadoop": ("hadoop",), "하둡": ("hadoop",),
        "Flink": ("flink",), "플링크": ("flink",), "PyFlink": ("flink",),
        "Docker": ("docker",), "Linux": ("linux",), "Redux": ("redux",),
        "Pinia": ("pinia",), "Vite.js": ("vite",), "Swagger UI": ("swagger",),
        "Swagger API": ("swagger",), "쿼리DSL": ("querydsl",), "패스트API": ("fastapi",),
        "네스트JS": ("nestjs",), "리액트 쿼리": ("react", "tanstack-query"),
        "아이오에스": ("ios",), "마이에스큐엘": ("mysql",), "포스트그레스": ("postgresql",),
        "마리아DB": ("mariadb",), "다이나모DB": ("dynamodb",), "에어플로우": ("airflow",),
        "키바나": ("kibana",), "오픈CV": ("opencv",), "애저": ("azure",), "톰캣": ("tomcat",),
        "아르고CD": ("argocd",), "제이유닛": ("junit",), "파이테스트": ("pytest",),
        "제스트": ("jest",), "사이프레스": ("cypress",), "씨쁠쁠": ("cpp",),
        "테일윈드": ("tailwind",), "Google Cloud": ("gcp",), "구글 클라우드": ("gcp",),
        "앵귤러": ("angular",), "판다스": ("pandas",), "Postgres": ("postgresql",),
    },
    "versions": {
        "HTML5": ("html",), "CSS3": ("css",), "Vue2": ("vue",), "Vue3": ("vue",),
        "Vue 2": ("vue",), "Vue 3": ("vue",), "JUnit5": ("junit",), "JUnit 5": ("junit",),
        "MS SQL": ("mssql", "sql"), "SCSS": ("sass",), "PYTHON3": ("python",),
        "Python 3": ("python",), "ES6": (), "Java17": (),
    },
    "punctuation_and_case": {
        "(C++)": ("cpp",), "xC++": (), "(C#)": ("csharp",), "xC#": (),
        ".NET": ("dotnet",), "ASP.NET": ("aspnet",), "ASP.NET / .NET": ("aspnet", "dotnet"),
        "Node.js": ("nodejs",), "Socket.IO": ("socket-io",), "SocketXIO": (),
        "pYtHoN": ("python",), "pythonista": (), "JAVA": ("java",),
        "JavaScript": ("javascript",), "fLiNk": ("flink",),
    },
    "particles_and_ambiguous_terms": {
        "파이썬 개발": ("python",), "파이썬은": ("python",), "스프링부트 사용": ("spring-boot",),
        "스프링 부트에서": ("spring-boot",), "하둡을": ("hadoop",), "에어플로우에서": ("airflow",),
        "go with the flow": (), "a spring in the garden": (), "a spark from the wire": (),
        "the git was rude": (), "he walked with swagger": (), "wipe it with a rag": (),
        "RAG": ("rag",), "Retrieval-Augmented Generation": ("rag",),
        "airflow in the room": (), "Apache Airflow": ("airflow",),
        "azure skies": (), "Microsoft Azure": ("azure",), "bears hibernate": (),
        "Hibernate ORM": ("hibernate",), "they stomp their feet": (),
        "STOMP protocol": ("stomp",), "the docker unloaded cargo": (),
        "a story redux": (), "LLM in international law": ("llm",),
        "Cisco IOS": (), "JS TS RN ES 노드 뷰 비트 쿼리 작성 레스트": (),
    },
    "strict_aliases": {
        "Spring Framework": ("spring",), "spring framework": (),
        "Docker Engine": ("docker",), "DOCKER ENGINE": (),
        "PostgreSQL": ("postgresql",), "pOsTgReS": ("postgresql",),
        "Git": ("git",), "GitHub": ("github",), "GitHub Actions": ("github", "github-actions"),
        "Go": ("go",), "go": (), "C": ("c",), "c": (),
    },
    "particle_sentences": {
        "파이썬은 인기 있는 언어입니다": ("python",),
        "파이썬으로 개발합니다": ("python",),
        "리액트를 사용합니다": ("react",),
        "리액트와 뷰": ("react",),  # 단독 '뷰'는 사전에 없다.
        "자바로 개발합니다": ("java",),
        "스프링에서 지원합니다": (),  # 단독 '스프링'은 사전에 없다.
        "도커를 사용합니다": ("docker",),
        "쿠버네티스에 배포합니다": ("kubernetes",),
        "깃으로 버전을 관리합니다": (),  # 단독 '깃'은 사전에 없다.
        "C언어를 공부합니다": ("c",),
        "C 언어로 개발합니다": ("c",),
        "C++로 개발합니다": ("cpp",),
        "C#을 사용합니다": ("csharp",),
        "React를 사용합니다": ("react",),
        "오픈CV를 사용합니다": ("opencv",),
        "Spring Data JPA로 개발합니다": ("jpa", "spring", "spring-data-jpa"),
        "C, C++, C#": ("c", "cpp", "csharp"),
    },
    "particle_rejections": {
        "파이썬개발자": (), "파이썬은하수": (), "파이썬으로부터": (),
        "리액트개발": (), "리액트를2": (), "리액트를_사용": (), "초보파이썬": (),
        "ReactNative": ("react-native",), "react를 사용합니다": (),
        "초보Python은": (), "초보쿼리DSL을": (), "쿼리DSL도구": (),
        "Python개발자": (), "Python으로부터": (), "쿼리DSL에서부터": (),
        "_Python은": (), "2파이썬은": (), "_쿼리DSL을": (),
    },
}

PARTICLE_ALIASES = (("python", "Python"), ("python", "파이썬"), ("querydsl", "쿼리DSL"))
EXPECTED_PARTICLES = (
    "은", "는", "이", "가", "을", "를", "의", "에", "에서", "에게", "으로", "로",
    "와", "과", "도", "만", "부터", "까지", "보다", "처럼", "마다", "이나", "나",
    "랑", "이랑", "하고",
)


class SparkSkillDictionaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patterns = load_skills(DEFAULT_PATH)
        cls.spark = (
            SparkSession.builder.master("local[1]")
            .appName("wekey-skill-dictionary-test")
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
        cls.addClassCleanup(cls.spark.stop)

    def test_production_loader(self):
        self.assertEqual(len(self.patterns), 130)

    def test_all_patterns_compile_in_java(self):
        compiler = self.spark.sparkContext._jvm.java.util.regex.Pattern
        for slug, pattern in self.patterns.items():
            with self.subTest(slug=slug):
                compiler.compile(pattern)

    def assert_matches(self, group):
        cases = MATCH_CASES[group]
        # Use Spark SQL literals to keep the fixture in the JVM.
        frame = self.spark.range(1).select(F.explode(F.array(*(F.lit(text) for text in cases))).alias("text"))
        matched = F.array(*(F.when(F.col("text").rlike(pattern), F.lit(slug))
                            for slug, pattern in self.patterns.items()))
        results = frame.select("text", F.filter(matched, lambda slug: slug.isNotNull()).alias("slugs")).collect()
        self.assertCountEqual((row.text for row in results), cases)
        for row in results:
            with self.subTest(group=group, text=row.text):
                self.assertSetEqual(set(row.slugs), set(cases[row.text]))

    def test_punctuation_boundaries(self):
        self.assert_matches("punctuation_and_case")

    def test_explicit_korean_aliases_and_particle_limit(self):
        self.assert_matches("official_and_korean")
        self.assert_matches("particles_and_ambiguous_terms")

    def test_nested_and_separate_mentions(self):
        self.assert_matches("nested")
        self.assert_matches("separate_mentions")

    def test_versions(self):
        self.assert_matches("versions")

    def test_strict_aliases(self):
        self.assert_matches("strict_aliases")

    def test_particle_sentences_and_rejections(self):
        self.assert_matches("particle_sentences")
        self.assert_matches("particle_rejections")

    def test_each_particle_and_unconsumed_match_span(self):
        self.assertCountEqual(PARTICLES, EXPECTED_PARTICLES)
        for slug, alias in PARTICLE_ALIASES:
            pattern = self.patterns[slug]
            checks = [
                F.regexp_extract(F.lit(f"{alias}{particle}!"), pattern, 0)
                for particle in EXPECTED_PARTICLES
            ]
            observed = self.spark.range(1).select(*checks).first()
            for particle, span in zip(EXPECTED_PARTICLES, observed, strict=True):
                with self.subTest(alias=alias, particle=particle):
                    self.assertEqual(span, alias)

    def test_strict_official_names_and_case_variants(self):
        entries = yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))["skills"]
        strict = [entry for entry in entries if entry["is_strict"]]
        self.assertEqual(len(strict), 37)
        expected = []
        checks = []
        for entry in strict:
            slug, name = entry["slug"], entry["name"]
            variant = name.swapcase()
            self.assertNotEqual(variant, name)
            self.assertNotIn(variant, entry["aliases"])
            pattern = self.patterns[slug]
            checks.extend((F.lit(name).rlike(pattern), F.lit(variant).rlike(pattern)))
            expected.extend(((slug, name, True), (slug, variant, False)))
        observed = self.spark.range(1).select(*checks).first()
        for (slug, text, matches), value in zip(expected, observed, strict=True):
            with self.subTest(slug=slug, text=text):
                self.assertEqual(value, matches)

    def test_loader_missing_flag_and_invalid_types(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "skills.yaml"
            path.write_text("skills: [{slug: legacy, aliases: [Sample]}]", encoding="utf-8")
            pattern = load_skills(path)["legacy"]
            self.assertTrue(self.spark.range(1).select(F.lit("sAmPlE").rlike(pattern)).first()[0])
            for scalar in ('"true"', "1", "null", "[]", "{}"):
                with self.subTest(value=scalar):
                    path.write_text(
                        f"skills: [{{slug: invalid, aliases: [Sample], is_strict: {scalar}}}]",
                        encoding="utf-8",
                    )
                    with self.assertRaisesRegex(ValueError, "is_strict must be a boolean"):
                        load_skills(path)

    def aggregate_single_article(self, title, summary):
        articles = self.spark.createDataFrame(
            [(1, datetime(2026, 11, 26), title, summary, "기타", [], [11])],
            "id int, collected_at timestamp, title string, summary string, category string, "
            "keywords array<string>, company_ids array<int>",
        )
        company_terms = self.spark.createDataFrame([], "company_term string")
        return aggregate(articles, self.patterns, ("기타",), company_terms)

    def test_repeated_skill_counts_once_per_article(self):
        results = self.aggregate_single_article("RAG RAG", "RAG")
        for company in (None, 11):
            self.assertEqual(results[company]["top_skills"], [{"slug": "rag", "count": 1}])

    def test_independent_c_family_mentions_count_once_per_article(self):
        results = self.aggregate_single_article("C, C++, C#", "C, C++, C#")
        expected = [{"slug": slug, "count": 1} for slug in ("c", "cpp", "csharp")]
        self.assertEqual(set(results), {None, 11})
        for company in (None, 11):
            with self.subTest(company=company):
                self.assertEqual(results[company]["article_count"], 1)
                self.assertEqual(results[company]["top_skills"], expected)

    def test_symbol_aliases_with_korean_particles(self):
        cases = (("C++로", "cpp"), ("C#을", "csharp"), (".NET으로", "dotnet"))
        for text, slug in cases:
            with self.subTest(text=text):
                value = F.lit(text)
                observed = self.spark.range(1).select(
                    *(value.rlike(pattern).alias(key) for key, pattern in self.patterns.items()),
                    F.regexp_extract(value, self.patterns["dotnet"], 0).alias("dotnet_span"),
                ).first()
                self.assertSetEqual({key for key in self.patterns if observed[key]}, {slug})
                if slug == "dotnet":
                    self.assertEqual(observed["dotnet_span"], ".NET")


if __name__ == "__main__":
    unittest.main()
