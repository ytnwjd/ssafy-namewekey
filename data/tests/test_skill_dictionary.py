import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from common.skill_dictionary import (
    DEFAULT_PATH,
    DictionaryError,
    alias_key,
    load_dictionary,
    main,
    search_collisions,
    validate,
)


def skill(default_slug="sample", **changes):
    entry = dict(
        slug=default_slug, name=default_slug, category="backend", roles=["backend"],
        parent=None, aliases=[default_slug], is_strict=False,
    )
    entry.update(changes)
    return entry


class SkillDictionaryTests(unittest.TestCase):
    def test_rejects_invalid_root(self):
        for document in [None, [], {}, {"skills": [], "extra": 1}]:
            with self.subTest(document=document):
                with self.assertRaisesRegex(DictionaryError, "root"):
                    validate(document)

    def test_skills_must_be_a_list(self):
        for value in [None, "java", {}]:
            with self.subTest(value=value):
                with self.assertRaisesRegex(DictionaryError, "skills: expected a list"):
                    validate({"skills": value})

    def test_each_field_is_required(self):
        for field in skill():
            with self.subTest(field=field):
                entry = skill()
                del entry[field]
                with self.assertRaisesRegex(DictionaryError, f"missing fields.*{field}"):
                    validate({"skills": [entry]})

    def test_rejects_invalid_fields(self):
        cases = [
            ({"unexpected": 1}, "unknown fields.*unexpected"),
            ({"slug": 1}, r"\.slug:"),
            ({"slug": "Java"}, r"\.slug:"),
            ({"slug": "강"}, r"\.slug:"),
            ({"slug": "a--b"}, r"\.slug:"),
            ({"slug": "-a"}, r"\.slug:"),
            ({"slug": "a-"}, r"\.slug:"),
            ({"slug": "a" * 51}, r"\.slug:"),
            ({"name": 1}, r"\.name:"),
            ({"name": " "}, r"\.name:"),
            ({"name": "가" * 51}, r"\.name:"),
            ({"category": "misc"}, r"\.category:"),
            ({"category": []}, r"\.category:"),
            ({"roles": "backend"}, r"\.roles:"),
            ({"roles": ["unknown"]}, r"\.roles\[0\]: invalid"),
            ({"roles": [1]}, r"\.roles\[0\]: invalid"),
            ({"roles": ["backend", "backend"]}, r"\.roles\[1\]: duplicate"),
            ({"parent": False}, r"\.parent:"),
            ({"aliases": "alias"}, r"\.aliases:"),
            ({"aliases": []}, r"\.aliases:"),
            ({"aliases": ["\u3000"]}, r"\.aliases\[0\]:"),
            ({"aliases": [10]}, r"\.aliases\[0\]:"),
            ({"is_strict": 1}, r"\.is_strict:"),
            ({"is_strict": "true"}, r"\.is_strict:"),
        ]
        for fields, error in cases:
            with self.subTest(case=(fields, error)):
                with self.assertRaisesRegex(DictionaryError, error):
                    validate({"skills": [skill("sample", **fields)]})

    def test_rejects_non_mapping_entry(self):
        with self.assertRaisesRegex(DictionaryError, r"skills\[0\]: expected a mapping"):
            validate({"skills": [False]})

    def test_duplicate_slug_reports_both_locations(self):
        with self.assertRaisesRegex(DictionaryError, r"skills\[1\].*duplicate slug.*skills\[0\]"):
            validate({"skills": [skill(), skill(aliases=["different"])]})

    def test_rejects_normalized_alias_duplicates(self):
        cases = [
            [skill(aliases=[" Café ", "cafe\u0301"])],
            [skill("first", aliases=["Straße"]), skill("second", aliases=["STRASSE"])],
        ]
        for entries in cases:
            with self.subTest(case=entries):
                with self.assertRaisesRegex(DictionaryError, r"skills\[.*\.aliases\[.*duplicate alias.*first used at skills\["):
                    validate({"skills": entries})

    def test_search_collisions_are_reported_separately(self):
        entries = [
            skill("first", aliases=["C++", "ABC-DEF", "Other Name", "OtherName"]),
            skill("second", aliases=["C#", "ABC   DEF"]),
        ]
        self.assertEqual(search_collisions(validate({"skills": entries})), {"abcdef": ("first", "second")})

    def test_rejects_invalid_parent_graphs(self):
        cases = [
            ([skill(parent="missing")], "unknown slug"),
            ([skill(parent="sample")], "self-reference"),
            ([skill("a", parent="b"), skill("b", parent="c"), skill("c", parent="a")],
             "cycle a -> b -> c -> a"),
        ]
        for entries, error in cases:
            with self.subTest(case=(entries, error)):
                with self.assertRaisesRegex(DictionaryError, error):
                    validate({"skills": entries})

    def test_parent_resolution_is_order_independent(self):
        parent = skill("parent", name="한" * 50)
        child = skill("a" * 49 + "1", parent="parent", roles=[])
        for entries in ([child, parent], [parent, child]):
            self.assertEqual(validate({"skills": entries}), entries)
        self.assertEqual(validate({"skills": []}), [])

    def test_invalid_file_and_cli_failure(self):
        cases = [
            (b"skills: []\nskills: []", "duplicate YAML key 'skills'"),
            (b"skills:\n  - slug: one\n    slug: two", "duplicate YAML key 'slug'"),
            (b"skills:\n  - extra: {key: 1, key: 2}", "duplicate YAML key 'key'"),
            (b"skills: [{? [a, b]: value}]", "unhashable mapping key"),
            (b"skills: !!python/object:builtins.object {}", "could not determine a constructor"),
            (b"skills: [", "expected"),
            (b"skills: \xff", "utf-8"),
        ]
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / "skills.yaml"
            for source, error in cases:
                with self.subTest(source=source), redirect_stderr(StringIO()) as stderr:
                    path.write_bytes(source)
                    self.assertEqual(main([str(path)]), 1)
                    self.assertIn(str(path), stderr.getvalue())
                    self.assertIn(error, stderr.getvalue())

    def test_cli_success(self):
        with redirect_stdout(StringIO()) as stdout:
            self.assertEqual(main([]), 0)
        self.assertIn("Validated 130 skills (0 potential search collisions)", stdout.getvalue())

    def test_explicit_alias_policy(self):
        skills = {entry["slug"]: entry for entry in load_dictionary(DEFAULT_PATH)}
        excluded = {
            "JS", "TS", "RN", "ES", "노드", "뷰", "비트", "쿼리 작성", "레스트",
        }
        owners = {
            alias_key(alias): slug
            for slug, entry in skills.items()
            for alias in entry["aliases"]
        }
        for alias in sorted(excluded):
            with self.subTest(excluded_alias=alias):
                self.assertNotIn(alias_key(alias), owners, f"Excluded alias {alias!r} is registered")
        for slug in ("go", "c", "swift", "spring", "express", "spark", "git"):
            self.assertIs(skills[slug]["is_strict"], True, slug)
        for slug, alias in {
            "cpp": "C++", "csharp": "C#", "dotnet": ".NET", "nodejs": "Node.js", "socket-io": "Socket.IO",
        }.items():
            self.assertIn(alias, skills[slug]["aliases"])

    def test_review_aliases(self):
        skills = {entry["slug"]: entry for entry in load_dictionary(DEFAULT_PATH)}
        required = {
            "hadoop": {"Hadoop", "하둡"}, "flink": {"Flink", "플링크", "PyFlink"},
            "docker": {"Docker"}, "linux": {"Linux"}, "redux": {"Redux"},
            "pinia": {"Pinia"}, "vite": {"Vite.js"}, "swagger": {"Swagger UI", "Swagger API"},
            "querydsl": {"쿼리DSL"}, "fastapi": {"패스트API"}, "nestjs": {"네스트JS"},
            "tanstack-query": {"리액트 쿼리"}, "ios": {"아이오에스"}, "mysql": {"마이에스큐엘"},
            "postgresql": {"포스트그레스", "Postgres"}, "mariadb": {"마리아DB"},
            "dynamodb": {"다이나모DB"}, "airflow": {"에어플로우"}, "kibana": {"키바나"},
            "opencv": {"오픈CV"}, "azure": {"애저"}, "tomcat": {"톰캣"}, "argocd": {"아르고CD"},
            "junit": {"제이유닛", "JUnit5", "JUnit 5"}, "pytest": {"파이테스트"},
            "jest": {"제스트"}, "cypress": {"사이프레스"}, "cpp": {"씨쁠쁠"},
            "tailwind": {"테일윈드"}, "gcp": {"Google Cloud", "구글 클라우드"},
            "angular": {"앵귤러"}, "pandas": {"판다스"},
            "html": {"HTML5"}, "css": {"CSS3"}, "vue": {"Vue2", "Vue3", "Vue 2", "Vue 3"},
            "mssql": {"MS SQL"}, "sass": {"SCSS"}, "python": {"Python3", "Python 3"},
        }
        for slug, aliases in required.items():
            with self.subTest(slug=slug):
                self.assertLessEqual(aliases, set(skills[slug]["aliases"]))

    def test_review_strict_metadata(self):
        skills = {entry["slug"]: entry for entry in load_dictionary(DEFAULT_PATH)}
        for value, slugs in {
            True: ("hibernate", "airflow", "azure", "vue", "rag", "llm", "docker", "redux",
                   "swagger", "stomp", "gpt", "transformers"),
            False: ("cpp", "csharp", "dotnet", "aspnet", "linux", "pinia", "openapi"),
        }.items():
            for slug in slugs:
                with self.subTest(slug=slug):
                    self.assertIs(skills[slug]["is_strict"], value)

    def test_strict_official_names(self):
        entries = load_dictionary(DEFAULT_PATH)
        strict = [entry for entry in entries if entry["is_strict"]]
        self.assertEqual(len(strict), 37)
        self.assertEqual(len(entries) - len(strict), 93)
        for entry in strict:
            with self.subTest(slug=entry["slug"]):
                self.assertIn(entry["name"], entry["aliases"])

    def test_release_inventory(self):
        role_codes = dict(B="backend", F="frontend", M="mobile", D="data", A="ai", O="devops")
        expected = {}
        new_slugs = set()
        inventory = Path(__file__).with_name("skill_dictionary_inventory.txt")
        for line in inventory.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                continue
            if line.startswith("@"):
                category = line[1:]
                continue
            fields, name = line.split(" | ")
            slug, codes, parent, new_flag = fields.split()
            self.assertNotIn(slug, expected)
            expected[slug] = (
                name, category, [role_codes[code] for code in codes], None if parent == "-" else parent,
            )
            if new_flag == "+":
                new_slugs.add(slug)

        entries = load_dictionary(DEFAULT_PATH)
        actual = {
            entry["slug"]: (entry["name"], entry["category"], entry["roles"], entry["parent"])
            for entry in entries
        }
        self.assertEqual(len(actual), 130)
        self.assertEqual(sum(len(entry["aliases"]) for entry in entries), 361)
        self.assertEqual(len(new_slugs), 22)
        self.assertEqual(len(actual.keys() - new_slugs), 108)
        self.assertEqual(actual, expected)
        concepts = {entry["slug"] for entry in entries if entry["category"] == "concept"}
        self.assertEqual(concepts, {"rest-api"})
        for slug in new_slugs | {"swiftui", "dynamodb", "bigquery", "github"}:
            self.assertIsNone(actual[slug][3], slug)
        self.assertEqual(search_collisions(entries), {})
