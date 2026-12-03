"""Spark와 Django 실행 환경 없이 WeKey 스킬 사전을 검증한다."""

import argparse
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import yaml
from yaml.constructor import ConstructorError

FIELDS = {"slug", "name", "category", "roles", "parent", "aliases", "is_strict"}
# Django를 불러오지 않는 검증기이므로 Backend Skill 모델과 직군 시드,
# 사전 YAML 및 관련 테스트의 분류·직군 값이 함께 일치하도록 관리한다.
CATEGORIES = {
    "language", "backend", "frontend", "mobile", "database", "messaging",
    "data", "ai", "infra", "devops", "tool", "concept",
}
ROLES = {"backend", "frontend", "mobile", "data", "ai", "devops"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SEARCH_SEPARATORS = re.compile(r"[\s-]+")
DEFAULT_PATH = Path(__file__).resolve().parents[1] / "config" / "skills.yaml"


class DictionaryError(ValueError):
    """사전을 읽을 수 없거나 스키마 계약을 위반했다."""


class UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        if not isinstance(node, yaml.MappingNode):
            return super().construct_mapping(node, deep=deep)
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in mapping
            except TypeError as exc:
                raise ConstructorError(
                    "while reading a mapping", node.start_mark,
                    "unhashable mapping key", key_node.start_mark,
                ) from exc
            if duplicate:
                raise ConstructorError(
                    "while reading a mapping", node.start_mark,
                    f"duplicate YAML key {key!r}", key_node.start_mark,
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def alias_key(alias):
    return unicodedata.normalize("NFC", alias.strip()).casefold()


def search_collisions(skills):
    """공백과 하이픈을 무시할 때 기술 간 별칭 충돌을 보고한다."""
    index = defaultdict(set)
    for skill in skills:
        for alias in skill["aliases"]:
            key = SEARCH_SEPARATORS.sub("", alias_key(alias))
            index[key].add(skill["slug"])
    return {
        key: tuple(sorted(slugs)) for key, slugs in sorted(index.items()) if len(slugs) > 1
    }


def validate(document):
    """검증된 목록을 반환한다. 출시 목록 계약은 테스트에서 검사한다."""
    if not isinstance(document, dict) or set(document) != {"skills"}:
        raise DictionaryError("root: expected exactly the 'skills' key")
    skills = document["skills"]
    if not isinstance(skills, list):
        raise DictionaryError("skills: expected a list")

    by_slug = {}
    alias_locations = {}
    for index, skill in enumerate(skills):
        location = f"skills[{index}]"
        if not isinstance(skill, dict):
            raise DictionaryError(f"{location}: expected a mapping")
        if isinstance(skill.get("slug"), str):
            location += f" ({skill['slug']})"
        missing, unknown = FIELDS - skill.keys(), skill.keys() - FIELDS
        if missing or unknown:
            raise DictionaryError(
                f"{location}: missing fields {sorted(missing)}; "
                f"unknown fields {sorted(map(repr, unknown))}"
            )
        slug = skill["slug"]
        if not isinstance(slug, str) or len(slug) > 50 or not SLUG.fullmatch(slug):
            raise DictionaryError(
                f"{location}.slug: expected a lowercase ASCII slug of 1–50 characters"
            )
        if slug in by_slug:
            raise DictionaryError(
                f"{location}.slug: duplicate slug; first used at {by_slug[slug][1]}"
            )
        by_slug[slug] = (skill, location)

        name, category, roles = skill["name"], skill["category"], skill["roles"]
        if not isinstance(name, str) or not name.strip() or len(name) > 50:
            raise DictionaryError(
                f"{location}.name: expected a nonblank string of at most 50 characters"
            )
        if not isinstance(category, str) or category not in CATEGORIES:
            raise DictionaryError(f"{location}.category: invalid category {category!r}")
        if not isinstance(roles, list):
            raise DictionaryError(f"{location}.roles: expected a list")
        seen_roles = set()
        for role_index, role in enumerate(roles):
            if not isinstance(role, str) or role not in ROLES:
                raise DictionaryError(f"{location}.roles[{role_index}]: invalid role {role!r}")
            if role in seen_roles:
                raise DictionaryError(f"{location}.roles[{role_index}]: duplicate role {role!r}")
            seen_roles.add(role)
        if skill["parent"] is not None and not isinstance(skill["parent"], str):
            raise DictionaryError(f"{location}.parent: expected a slug or null")
        if type(skill["is_strict"]) is not bool:
            raise DictionaryError(f"{location}.is_strict: expected a boolean")

        aliases = skill["aliases"]
        if not isinstance(aliases, list) or not aliases:
            raise DictionaryError(f"{location}.aliases: expected a nonempty list")
        for alias_index, alias in enumerate(aliases):
            field = f"{location}.aliases[{alias_index}]"
            if not isinstance(alias, str) or not alias.strip():
                raise DictionaryError(f"{field}: expected a nonblank string")
            key = alias_key(alias)
            if key in alias_locations:
                raise DictionaryError(
                    f"{field}: duplicate alias {alias!r}; first used at {alias_locations[key]}"
                )
            alias_locations[key] = field

    for slug, (skill, location) in by_slug.items():
        parent = skill["parent"]
        if parent == slug:
            raise DictionaryError(f"{location}.parent: self-reference")
        if parent is not None and parent not in by_slug:
            raise DictionaryError(f"{location}.parent: unknown slug {parent!r}")

    checked = set()
    for slug in by_slug:
        chain = {}
        current = slug
        while current is not None and current not in checked:
            skill, location = by_slug[current]
            if current in chain:
                cycle = [*chain][chain[current]:] + [current]
                raise DictionaryError(f"{location}.parent: cycle {' -> '.join(cycle)}")
            chain[current] = len(chain)
            current = skill["parent"]
        checked.update(chain)
    return skills


def load_dictionary(path):
    path = Path(path)
    try:
        document = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)
        return validate(document)
    except (OSError, UnicodeError, yaml.YAMLError, DictionaryError, RecursionError) as exc:
        raise DictionaryError(f"{path}: {exc}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args(argv)
    try:
        skills = load_dictionary(args.path)
    except DictionaryError as exc:
        print(exc, file=sys.stderr)
        return 1
    collisions = search_collisions(skills)
    for key, slugs in collisions.items():
        print(f"Search normalization warning for {key!r}: {', '.join(slugs)}", file=sys.stderr)
    print(f"Validated {len(skills)} skills ({len(collisions)} potential search collisions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
