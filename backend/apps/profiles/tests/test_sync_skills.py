"""PostgreSQL에서 스킬 동기화 명령의 저장 및 출력 계약을 검증한다."""

from io import StringIO

import pytest
import yaml
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.profiles.models import Skill, UserSkill
from data.common.skill_dictionary import DEFAULT_PATH, load_dictionary

pytestmark = pytest.mark.django_db


def entry(slug, **fields):
    return {
        "slug": slug,
        "name": slug,
        "category": "backend",
        "roles": ["backend", "data"],
        "aliases": [slug, f"{slug} alternate"],
        "is_strict": False,
        "parent": None,
        **fields,
    }


@pytest.fixture
def dictionary(tmp_path):
    def write(*entries):
        path = tmp_path / "skills.yaml"
        path.write_text(yaml.safe_dump({"skills": list(entries)}), encoding="utf-8")
        return path

    return write


def sync(django_capture_on_commit_callbacks, **options):
    stdout, stderr = StringIO(), StringIO()
    with django_capture_on_commit_callbacks(execute=True):
        call_command("sync_skills", stdout=stdout, stderr=stderr, **options)
    return stdout.getvalue(), stderr.getvalue()


def snapshot():
    return list(Skill.objects.order_by("pk").values())


def test_release_dictionary_and_idempotency(django_capture_on_commit_callbacks):
    assert connection.vendor == "postgresql"
    assert not Skill.objects.exists()
    output, _ = sync(django_capture_on_commit_callbacks)
    assert "total=130 CREATE=130 UPDATE=0 SKIP=0 MISSING=0 dry-run=false" in output
    before = snapshot()
    assert len(before) == 130
    actual = list(
        Skill.objects.values(
            "slug", "name", "category", "roles", "aliases", "is_strict", "parent__slug"
        )
    )
    for skill in actual:
        skill["parent"] = skill.pop("parent__slug")
    expected = load_dictionary(DEFAULT_PATH)
    assert {row["slug"]: row for row in actual} == {row["slug"]: row for row in expected}
    assert sum(len(skill["aliases"]) for skill in actual) == 361
    assert sum(skill["is_strict"] for skill in actual) == 37
    with CaptureQueriesContext(connection) as queries:
        output, _ = sync(django_capture_on_commit_callbacks)
    assert "total=130 CREATE=0 UPDATE=0 SKIP=130 MISSING=0 dry-run=false" in output
    assert sum(line.startswith("SKIP ") for line in output.splitlines()) == 130
    assert all(not query["sql"].startswith(("INSERT", "UPDATE", "DELETE")) for query in queries)
    assert snapshot() == before


def test_changed_columns_and_existing_references(dictionary, django_capture_on_commit_callbacks):
    path = dictionary(entry("python"), entry("missing"))
    sync(django_capture_on_commit_callbacks, path=path)
    existing = Skill.objects.get(slug="python")
    missing = Skill.objects.filter(slug="missing").values().get()
    user = get_user_model().objects.create_user(
        email="sync@example.com", name="테스트", terms_agreed_at=timezone.now()
    )
    UserSkill.objects.create(user=user, skill=existing, level=UserSkill.Level.PROFICIENT)
    reference = UserSkill.objects.values().get()

    path = dictionary(
        entry("python", name="Python", roles=["data", "backend"], is_strict=True),
        entry("django"),
    )
    with CaptureQueriesContext(connection) as queries:
        output, warnings = sync(django_capture_on_commit_callbacks, path=path)
    updates = [query["sql"] for query in queries if query["sql"].startswith("UPDATE")]
    assert len(updates) == 1
    assignments = updates[0].split(" SET ", 1)[1].split(" WHERE ", 1)[0]
    assert all(
        f'"{field}" =' in assignments for field in ("name", "roles", "is_strict", "updated_at")
    )
    assert all(
        f'"{field}" =' not in assignments for field in ("slug", "category", "aliases", "parent_id")
    )
    updated = Skill.objects.get(slug="python")
    assert updated.pk == existing.pk
    assert updated.name == "Python"
    assert updated.roles == ["data", "backend"]
    assert updated.is_strict
    assert updated.created_at == existing.created_at
    assert updated.updated_at > existing.updated_at
    assert UserSkill.objects.values().get() == reference
    assert Skill.objects.filter(slug="missing").values().get() == missing
    assert warnings == "MISSING missing\n"
    assert output.splitlines()[:2] == ["UPDATE python", "CREATE django"]
    assert "total=2 CREATE=1 UPDATE=1 SKIP=0 MISSING=1 dry-run=false" in output


def test_parent_link_and_clear(dictionary, django_capture_on_commit_callbacks):
    path = dictionary(entry("child", parent="parent"), entry("parent"))
    output, _ = sync(django_capture_on_commit_callbacks, path=path)
    assert output.splitlines()[:2] == ["CREATE child", "CREATE parent"]
    child = Skill.objects.get(slug="child")
    assert child.parent_id == Skill.objects.get(slug="parent").pk

    path = dictionary(entry("child"), entry("parent"))
    output, _ = sync(django_capture_on_commit_callbacks, path=path)
    assert output.splitlines()[:2] == ["UPDATE child", "SKIP parent"]
    assert "total=2 CREATE=0 UPDATE=1 SKIP=1 MISSING=0" in output
    updated = Skill.objects.get(pk=child.pk)
    assert updated.parent_id is None
    assert updated.updated_at > child.updated_at


def test_dry_run_has_same_plan_without_writes(dictionary, django_capture_on_commit_callbacks):
    sync(
        django_capture_on_commit_callbacks,
        path=dictionary(entry("child"), entry("old"), entry("same")),
    )
    before = snapshot()
    path = dictionary(entry("child", parent="new"), entry("new"), entry("same"))
    with CaptureQueriesContext(connection) as queries:
        output, warnings = sync(django_capture_on_commit_callbacks, path=path, dry_run=True)
    assert all(not query["sql"].startswith(("INSERT", "UPDATE", "DELETE")) for query in queries)
    assert snapshot() == before
    assert output.splitlines()[:3] == ["UPDATE child", "CREATE new", "SKIP same"]
    assert "total=3 CREATE=1 UPDATE=1 SKIP=1 MISSING=1 dry-run=true" in output
    actual, actual_warnings = sync(django_capture_on_commit_callbacks, path=path)
    assert (actual, actual_warnings) == (output.replace("dry-run=true", "dry-run=false"), warnings)


def test_success_output_waits_for_outer_commit(dictionary, django_capture_on_commit_callbacks):
    stdout = StringIO()
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            call_command("sync_skills", path=dictionary(entry("new")), stdout=stdout)
            assert stdout.getvalue() == ""
            transaction.set_rollback(True)
    assert stdout.getvalue() == ""
    assert not Skill.objects.exists()


def test_database_rejects_nul_and_rolls_back(dictionary, django_capture_on_commit_callbacks):
    sync(django_capture_on_commit_callbacks, path=dictionary(entry("existing")))
    before = snapshot()
    path = dictionary(entry("existing", name="Changed"), entry("new"), entry("bad", name="bad\x00"))
    assert len(load_dictionary(path)) == 3
    stdout = StringIO()
    with pytest.raises(CommandError, match="ERROR:"):
        call_command("sync_skills", path=path, stdout=stdout)
    assert stdout.getvalue() == ""
    assert snapshot() == before


def test_parent_write_failure_rolls_back(dictionary, django_capture_on_commit_callbacks):
    sync(django_capture_on_commit_callbacks, path=dictionary(entry("child")))
    before = snapshot()
    path = dictionary(entry("child", name="Changed", parent="parent"), entry("parent"))
    stdout = StringIO()

    def fail_parent_write(execute, sql, params, many, context):
        if sql.startswith('UPDATE "skill" SET ') and '"parent_id" =' in sql:
            assert Skill.objects.get(slug="child").name == "Changed"
            assert Skill.objects.filter(slug="parent").exists()
            return execute("SELECT 1 / 0", None, False, context)
        return execute(sql, params, many, context)

    with connection.execute_wrapper(fail_parent_write), pytest.raises(CommandError, match="ERROR:"):
        call_command("sync_skills", path=path, stdout=stdout)
    assert stdout.getvalue() == ""
    assert snapshot() == before


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("skills: [", "ERROR:"),
        ("skills: []\nskills: []\n", "duplicate YAML key"),
        (
            yaml.safe_dump({"skills": [entry("valid"), entry("child", parent="absent")]}),
            "unknown slug",
        ),
        ("skills: []", "스킬 목록이 비어 있습니다"),
        (None, "ERROR:"),
    ],
)
def test_invalid_dictionary_before_database_query(tmp_path, source, message):
    path = tmp_path / "invalid.yaml"
    if source is not None:
        path.write_text(source, encoding="utf-8")
    with CaptureQueriesContext(connection) as queries, pytest.raises(CommandError, match=message):
        call_command("sync_skills", path=path)
    assert len(queries) == 0
