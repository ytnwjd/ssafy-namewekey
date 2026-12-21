"""개인 위키 자동 생성 (가입 승인 · 기존 사용자 채우기)."""

import importlib
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.wiki import services
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import create_personal_wiki

pytestmark = pytest.mark.django_db

EXPECTED_SECTIONS = [
    ("profile", "프로필", "class", 0),
    ("job_status", "취준 현황", "owner", 1),
    ("quotes", "어록", "class", 2),
    ("tmi", "TMI", "class", 3),
]


@pytest.fixture
def classroom():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return classroom


def make_user(name, **kwargs):
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(f"{name}@example.com", "wekey-test-1234", name=name, **kwargs)


def decide(admin, target, decision):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(admin)}")
    data = {"decision": decision}
    if decision == "reject":
        data["rejected_reason"] = "명단에 없어요."
    return client.post(f"/api/v1/admin/signup-requests/{target.pk}/decision/", data)


def assert_personal_wiki(user):
    document = WikiDocument.objects.get(owner=user)
    assert (document.doc_type, document.title, document.classroom_id) == (
        "personal",
        user.name,
        user.classroom_id,
    )
    sections = document.sections.order_by("sort_order")
    assert [
        (s.template_key, s.heading, s.edit_scope, s.sort_order) for s in sections
    ] == EXPECTED_SECTIONS
    assert all(s.version == 1 and s.body == "" and s.parent_id is None for s in sections)

    revisions = WikiRevision.objects.filter(document=document)
    assert sorted((r.section.template_key, r.version, r.editor_id) for r in revisions) == sorted(
        (key, 1, user.pk) for key, *_ in EXPECTED_SECTIONS
    )


def test_creates_document_sections_and_revisions(classroom):
    user = make_user("수정", classroom=classroom, status=User.Status.APPROVED)

    document = create_personal_wiki(user)

    assert document.owner == user
    assert_personal_wiki(user)


def test_second_call_returns_same_document(classroom):
    user = make_user("수정", classroom=classroom, status=User.Status.APPROVED)

    first = create_personal_wiki(user)
    second = create_personal_wiki(user)

    assert first.pk == second.pk
    assert WikiSection.objects.count() == 4 and WikiRevision.objects.count() == 4


def test_user_without_class_gets_no_wiki():
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    assert create_personal_wiki(root) is None
    assert not WikiDocument.objects.exists()


def test_approval_creates_personal_wiki(classroom):
    leader = make_user("반장", classroom=classroom, role=User.Role.LEADER, status="approved")
    applicant = make_user("신청자", classroom=classroom, status=User.Status.PENDING)

    response = decide(leader, applicant, "approve")

    assert response.status_code == 200
    assert_personal_wiki(applicant)


def test_rejection_creates_nothing(classroom):
    leader = make_user("반장", classroom=classroom, role=User.Role.LEADER, status="approved")
    applicant = make_user("신청자", classroom=classroom, status=User.Status.PENDING)

    response = decide(leader, applicant, "reject")

    assert response.status_code == 200
    assert not WikiDocument.objects.exists()


def test_wiki_failure_rolls_back_approval(classroom, monkeypatch):
    leader = make_user("반장", classroom=classroom, role=User.Role.LEADER, status="approved")
    applicant = make_user("신청자", classroom=classroom, status=User.Status.PENDING)
    # 기본 섹션 하나를 DB CHECK에 걸리는 값으로 바꿔 중간에 실패하게 한다
    broken = (*services.PERSONAL_SECTIONS[:3], ("tmi", "TMI", "nobody"))
    monkeypatch.setattr(services, "PERSONAL_SECTIONS", broken)
    client_errors = APIClient(raise_request_exception=False)
    client_errors.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(leader)}")

    response = client_errors.post(
        f"/api/v1/admin/signup-requests/{applicant.pk}/decision/", {"decision": "approve"}
    )

    assert response.status_code == 500
    applicant.refresh_from_db()
    assert applicant.status == User.Status.PENDING
    assert not WikiDocument.objects.exists()


def test_backfill_migration_fills_only_missing(classroom):
    backfill = importlib.import_module("apps.wiki.migrations.0002_backfill_personal_wikis").backfill
    done = make_user("이미있음", classroom=classroom, status=User.Status.APPROVED)
    create_personal_wiki(done)
    missing = make_user("빠짐", classroom=classroom, status=User.Status.APPROVED)
    make_user("대기", classroom=classroom, status=User.Status.PENDING)
    make_user("거절", classroom=classroom, status=User.Status.REJECTED)
    User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")
    schema_editor = SimpleNamespace(connection=connection)

    backfill(apps, schema_editor)
    backfill(apps, schema_editor)

    assert set(WikiDocument.objects.values_list("owner__name", flat=True)) == {"이미있음", "빠짐"}
    assert_personal_wiki(missing)
    assert WikiSection.objects.count() == 8 and WikiRevision.objects.count() == 8


@pytest.mark.parametrize("duplicated", [False, True])
def test_skill_backfill_stops_at_real_subsection_count(classroom, duplicated):
    """하위 섹션이 한도만큼 있으면 (같은 제목이 섞여 있어도) 기술 섹션을 더 만들지 않는다."""
    from apps.profiles.models import Skill, UserSkill
    from apps.wiki.services import SUBSECTION_LIMIT

    backfill = importlib.import_module(
        "apps.wiki.migrations.0003_backfill_skill_subsections"
    ).backfill
    user = make_user("백필", classroom=classroom, status=User.Status.APPROVED)
    create_personal_wiki(user)
    parent = WikiSection.objects.get(document__owner=user, template_key="job_status")
    headings = [f"섹션 {n}" for n in range(SUBSECTION_LIMIT)]
    if duplicated:
        headings[-1] = headings[-2]
    WikiSection.objects.bulk_create(
        WikiSection(
            document=parent.document, parent=parent, heading=h, sort_order=n, edit_scope="owner"
        )
        for n, h in enumerate(headings)
    )
    skill, _ = Skill.objects.get_or_create(
        slug="test-backfill", defaults={"name": "Test Backfill", "category": "backend"}
    )
    UserSkill.objects.create(user=user, skill=skill, level=1)

    backfill(apps, SimpleNamespace(connection=connection))

    assert parent.children.count() == SUBSECTION_LIMIT
    assert not parent.children.filter(heading="Test Backfill").exists()


def test_skill_backfill_fills_up_to_limit(classroom):
    """한도까지 한 자리가 남으면 기술 하나만 만든다."""
    from apps.profiles.models import Skill, UserSkill
    from apps.wiki.services import SUBSECTION_LIMIT

    backfill = importlib.import_module(
        "apps.wiki.migrations.0003_backfill_skill_subsections"
    ).backfill
    user = make_user("백필2", classroom=classroom, status=User.Status.APPROVED)
    create_personal_wiki(user)
    parent = WikiSection.objects.get(document__owner=user, template_key="job_status")
    headings = [f"섹션 {n}" for n in range(SUBSECTION_LIMIT - 1)]
    headings[-1] = headings[-2]
    WikiSection.objects.bulk_create(
        WikiSection(
            document=parent.document, parent=parent, heading=h, sort_order=n, edit_scope="owner"
        )
        for n, h in enumerate(headings)
    )
    for slug in ("test-a", "test-b"):
        skill, _ = Skill.objects.get_or_create(
            slug=slug, defaults={"name": slug.upper(), "category": "backend"}
        )
        UserSkill.objects.create(user=user, skill=skill, level=1)

    backfill(apps, SimpleNamespace(connection=connection))

    assert parent.children.count() == SUBSECTION_LIMIT


# 이름 변경 → 개인 위키 제목


@pytest.fixture
def renamed_wikis(classroom):
    """개인 위키 둘과 기업 위키 하나. 기업 위키는 이름 변경과 상관없다."""
    from apps.companies.models import Company

    me = make_user("유수정test2", classroom=classroom, status=User.Status.APPROVED)
    friend = make_user("친구", classroom=classroom, status=User.Status.APPROVED)
    create_personal_wiki(me)
    create_personal_wiki(friend)
    company = WikiDocument.objects.create(
        doc_type="company", title="유수정test2", company=Company.objects.create(name="가상")
    )
    return me, friend, company


def titles(*documents):
    return [WikiDocument.objects.get(pk=document.pk).title for document in documents]


def test_renaming_user_renames_personal_wiki(renamed_wikis):
    me, friend, company = renamed_wikis

    me.name = "유수정"
    me.save()

    assert titles(me.wiki_documents.get(), friend.wiki_documents.get(), company) == [
        "유수정",
        "친구",
        "유수정test2",
    ]


def test_saving_other_fields_does_not_touch_title(renamed_wikis, django_assert_num_queries):
    me, _, _ = renamed_wikis
    me.name = "저장 안 한 이름"

    # 로그인 시각만 저장하면 위키는 건드리지 않는다 (UPDATE 1번)
    with django_assert_num_queries(1):
        me.save(update_fields=["last_login"])

    assert titles(me.wiki_documents.get()) == ["유수정test2"]


def test_migration_syncs_titles_already_out_of_date(renamed_wikis):
    me, friend, company = renamed_wikis
    # 시그널 전에 바뀐 이름 (관리자 화면에서 바꿔 제목이 남아 있던 상태)
    User.objects.filter(pk=me.pk).update(name="유수정")
    migration = importlib.import_module("apps.wiki.migrations.0004_sync_personal_wiki_titles")

    migration.sync_titles(apps, SimpleNamespace(connection=connection))

    assert titles(me.wiki_documents.get(), friend.wiki_documents.get(), company) == [
        "유수정",
        "친구",
        "유수정test2",
    ]
