"""프로필 모델의 PostgreSQL 스키마와 저장 계약."""

from importlib import import_module

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.db.migrations import RunPython
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import BigAutoField, RestrictedError
from django.utils import timezone

from apps.profiles.models import JobRole, Skill, UserDesiredRole, UserSkill

pytestmark = pytest.mark.django_db

SEEDS = [
    ("backend", "백엔드", 1, []),
    ("frontend", "프론트엔드", 2, []),
    ("mobile", "모바일", 3, []),
    ("data", "데이터", 4, []),
    ("ai", "AI", 5, []),
    ("devops", "DevOps", 6, []),
]


@pytest.fixture
def user():
    return get_user_model().objects.create_user(
        email="profiles@example.com", name="테스트", terms_agreed_at=timezone.now()
    )


@pytest.fixture
def skill():
    return Skill.objects.create(slug="python", name="Python", category="language")


@pytest.fixture
def role():
    return JobRole.objects.get(slug="backend")


@pytest.mark.parametrize(
    ("model", "table", "columns", "arrays"),
    [
        (
            Skill,
            "skill",
            "id slug name category roles parent_id aliases is_strict created_at updated_at",
            {"roles", "aliases"},
        ),
        (
            JobRole,
            "job_role",
            "id slug name saramin_codes sort_order created_at updated_at",
            {"saramin_codes"},
        ),
        (UserSkill, "user_skill", "id user_id skill_id level created_at updated_at", set()),
        (UserDesiredRole, "user_desired_role", "id user_id job_role_id priority created_at", set()),
    ],
)
def test_postgresql_schema(model, table, columns, arrays):
    assert model._meta.db_table == table
    assert isinstance(model._meta.pk, BigAutoField)
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name, data_type, udt_name, is_identity
            FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = %s
            """,
            [table],
        )
        actual = {name: (kind, udt, identity) for name, kind, udt, identity in cursor.fetchall()}
        constraints = connection.introspection.get_constraints(cursor, table)
    assert set(actual) == set(columns.split())
    assert actual["id"] == ("bigint", "int8", "YES")
    assert any(c["primary_key"] and c["columns"] == ["id"] for c in constraints.values())
    assert {name for name, info in actual.items() if info[:2] == ("ARRAY", "_text")} == arrays
    if model is UserDesiredRole:
        assert not hasattr(model, "updated_at")


def test_timestamps(skill, role, user):
    user_skill = UserSkill.objects.create(user=user, skill=skill, level=0)
    desired = UserDesiredRole.objects.create(user=user, job_role=role)
    for instance in (skill, role, user_skill, desired):
        instance.refresh_from_db()
        created = instance.created_at
        assert timezone.is_aware(created)
        if instance is desired:
            continue
        previous = instance.updated_at
        instance.save()
        instance.refresh_from_db()
        assert instance.created_at == created
        assert instance.updated_at > previous


@pytest.mark.parametrize(
    ("model", "field"),
    [
        *(
            (Skill, field)
            for field in ("slug", "name", "category", "roles", "aliases", "is_strict")
        ),
        *((JobRole, field) for field in ("slug", "name", "saramin_codes", "sort_order")),
        *((UserSkill, field) for field in ("user", "skill", "level")),
        *((UserDesiredRole, field) for field in ("user", "job_role", "priority")),
    ],
)
def test_required_fields_reject_null(model, field, skill, role, user):
    instances = {
        Skill: skill,
        JobRole: role,
        UserSkill: UserSkill.objects.create(user=user, skill=skill, level=0),
        UserDesiredRole: UserDesiredRole.objects.create(user=user, job_role=role),
    }
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        model.objects.filter(pk=instances[model].pk).update(**{field: None})
    assert error.value.__cause__.diag.column_name == model._meta.get_field(field).column


@pytest.mark.parametrize("model", [Skill, JobRole])
def test_unique_slug(model, skill, role):
    values = {"slug": role.slug, "name": role.name}
    if model is Skill:
        values = {"slug": skill.slug, "name": skill.name, "category": skill.category}
    with pytest.raises(IntegrityError), transaction.atomic():
        model.objects.create(**values)


@pytest.mark.parametrize(
    "category",
    (
        "language",
        "backend",
        "frontend",
        "mobile",
        "database",
        "messaging",
        "data",
        "ai",
        "infra",
        "devops",
        "tool",
        "concept",
    ),
)
def test_skill_category(category):
    skill = Skill.objects.create(slug="test", name="테스트", category=category)
    skill.refresh_from_db()
    assert skill.category == category


def test_skill_rejects_invalid_category():
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        Skill.objects.create(slug="test", name="테스트", category="invalid")
    assert error.value.__cause__.diag.constraint_name == "ck_skill_category"


def test_skill_arrays_and_parent(skill):
    child = Skill.objects.create(
        slug="django",
        name="Django",
        category="backend",
        roles=["backend"],
        aliases=["장고", "django-web"],
        parent=skill,
    )
    child.refresh_from_db()
    assert child.roles == ["backend"]
    assert child.aliases == ["장고", "django-web"]
    assert child.parent == skill
    assert skill.parent is None
    assert skill.is_strict is False
    with pytest.raises(RestrictedError):
        skill.delete()


def test_array_defaults_are_independent():
    first, second = Skill(), Skill()
    first.roles.append("backend")
    first.aliases.append("별칭")
    assert second.roles == second.aliases == []
    first_role, second_role = JobRole(), JobRole()
    first_role.saramin_codes.append("test")
    assert second_role.saramin_codes == []


def test_job_role_array_and_sort_order():
    role = JobRole.objects.create(slug="test", name="테스트", saramin_codes=["test-1", "test-2"])
    role.refresh_from_db()
    assert role.saramin_codes == ["test-1", "test-2"]
    assert role.sort_order == 0


def test_seed_roles():
    assert (
        list(
            JobRole.objects.order_by("sort_order").values_list(
                "slug", "name", "sort_order", "saramin_codes"
            )
        )
        == SEEDS
    )


def test_seed_reapplication_preserves_existing_rows(role):
    seed_migration = import_module("apps.profiles.migrations.0002_seed_job_roles")
    assert seed_migration.Migration.operations[0].reverse_code is RunPython.noop
    schema_editor = connection.schema_editor()
    recorder = MigrationRecorder(connection)
    applied_before = set(recorder.applied_migrations())
    roles = JobRole.objects.using(connection.alias)
    existing_values = {"name": "Custom backend", "sort_order": 99, "saramin_codes": ["custom"]}
    roles.filter(pk=role.pk).update(**existing_values)
    roles.filter(slug="devops").delete()
    existing_pks = dict(roles.values_list("slug", "pk"))
    assert len(existing_pks) == 5

    seed_migration.seed_job_roles(apps, schema_editor)

    first_pks = dict(roles.values_list("slug", "pk"))
    assert roles.count() == 6
    assert set(first_pks) == {slug for slug, *_ in SEEDS}
    assert {slug: first_pks[slug] for slug in existing_pks} == existing_pks
    assert roles.filter(slug="devops").values_list("name", "sort_order", "saramin_codes").get() == (
        "DevOps",
        6,
        [],
    )
    assert roles.values(*existing_values).get(pk=role.pk) == existing_values

    seed_migration.seed_job_roles(apps, schema_editor)

    assert roles.count() == 6
    assert dict(roles.values_list("slug", "pk")) == first_pks
    assert roles.values(*existing_values).get(pk=role.pk) == existing_values
    assert set(recorder.applied_migrations()) == applied_before


@pytest.mark.parametrize("level", [0, 1, 2])
def test_user_skill_stores_level(user, skill, level):
    entry = UserSkill.objects.create(user=user, skill=skill, level=level)
    entry.refresh_from_db()
    assert (entry.user, entry.skill, entry.level) == (user, skill, level)


@pytest.mark.parametrize("level", [-1, 3, 4])
def test_user_skill_rejects_invalid_level(user, skill, level):
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        UserSkill.objects.create(user=user, skill=skill, level=level)
    assert error.value.__cause__.diag.constraint_name == "ck_user_skill_level"


def test_user_skill_pair_is_unique(user, skill):
    UserSkill.objects.create(user=user, skill=skill, level=0)
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        UserSkill.objects.create(user=user, skill=skill, level=1)
    assert error.value.__cause__.diag.constraint_name == "uq_user_skill_user_skill"


def test_user_skill_deletion_rules(user, skill):
    entry = UserSkill.objects.create(user=user, skill=skill, level=0)
    with pytest.raises(RestrictedError):
        skill.delete()
    user.delete()
    assert not UserSkill.objects.filter(pk=entry.pk).exists()
    assert Skill.objects.filter(pk=skill.pk).exists()


@pytest.mark.parametrize("priority", [1, 2, 3])
def test_desired_role_stores_priority(user, role, priority):
    entry = UserDesiredRole.objects.create(user=user, job_role=role, priority=priority)
    entry.refresh_from_db()
    assert (entry.user, entry.job_role, entry.priority) == (user, role, priority)


@pytest.mark.parametrize("priority", [-1, 0, 4])
def test_desired_role_rejects_invalid_priority(user, role, priority):
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        UserDesiredRole.objects.create(user=user, job_role=role, priority=priority)
    assert error.value.__cause__.diag.constraint_name == "ck_user_desired_role_priority"


def test_desired_role_default_and_unique_pair(user, role):
    entry = UserDesiredRole.objects.create(user=user, job_role=role)
    entry.refresh_from_db()
    assert entry.priority == 1
    another = UserDesiredRole.objects.create(user=user, job_role=JobRole.objects.get(slug="ai"))
    assert another.priority == 1
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        UserDesiredRole.objects.create(user=user, job_role=role, priority=2)
    assert error.value.__cause__.diag.constraint_name == "uq_user_desired_role_user_role"


def test_desired_role_deletion_rules(user, role):
    entry = UserDesiredRole.objects.create(user=user, job_role=role)
    with pytest.raises(RestrictedError):
        role.delete()
    user.delete()
    assert not UserDesiredRole.objects.filter(pk=entry.pk).exists()
    assert JobRole.objects.filter(pk=role.pk).exists()
