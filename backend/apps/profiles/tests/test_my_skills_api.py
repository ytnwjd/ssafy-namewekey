"""마이페이지 보유 기술 추가 · 숙련도 변경 · 삭제 API와 위키 하위 섹션 자동 생성."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection

from apps.profiles.models import Skill, UserSkill
from apps.profiles.tests.test_my_profile_api import classroom, client_for, make_user  # noqa: F401
from apps.wiki.models import WikiSection
from apps.wiki.services import SUBSECTION_LIMIT, create_personal_wiki

pytestmark = pytest.mark.django_db

URL = "/api/v1/users/me/skills/"


def skill(slug, name=None, category=Skill.Category.BACKEND):
    """테스트용 스킬 (이미 있으면 그대로)."""
    found, _ = Skill.objects.get_or_create(
        slug=slug, defaults={"name": name or slug.title(), "category": category}
    )
    return found


def detail_url(slug):
    return f"{URL}{slug}/"


@pytest.fixture
def me(classroom):  # noqa: F811
    user = make_user("나", classroom)
    create_personal_wiki(user)
    return user


def skill_children(user):
    """내 위키 취준 현황 아래 하위 섹션 제목 (순서대로)."""
    return list(
        WikiSection.objects.filter(
            document__owner=user, parent__template_key=WikiSection.TemplateKey.JOB_STATUS
        )
        .order_by("sort_order")
        .values_list("heading", flat=True)
    )


def add(user, slug, level=1):
    return client_for(user).post(URL, {"skill_slug": slug, "level": level}, format="json")


def test_add_skill_makes_wiki_subsection(me):
    skill("test-java", "Test Java")

    response = add(me, "test-java", 2)

    assert response.status_code == 201
    skills = response.json()["data"]["skills"]
    assert {"slug": "test-java", "name": "Test Java", "level": 2} in skills
    assert response.json()["data"]["wiki_section_added"] is True
    assert skill_children(me) == ["Test Java"]
    section = WikiSection.objects.get(document__owner=me, heading="Test Java")
    # 취준 현황과 같은 권한(주인만)으로, 편집 이력 v1과 함께 생긴다
    assert section.edit_scope == WikiSection.EditScope.OWNER
    assert section.revisions.get().summary == "보유 기술 추가"


def test_existing_subsection_with_same_name_is_reused(me):
    skill("test-java", "Test Java")
    add(me, "test-java")
    WikiSection.objects.filter(heading="Test Java").update(body="내가 쓴 내용")

    # 지웠다 다시 추가해도 섹션은 하나, 내용도 그대로
    client_for(me).delete(detail_url("test-java"))
    add(me, "test-java")

    assert skill_children(me) == ["Test Java"]
    assert WikiSection.objects.get(heading="Test Java").body == "내가 쓴 내용"


def test_same_name_differs_only_in_case_is_not_duplicated(me):
    skill("test-java", "Test Java")
    parent = WikiSection.objects.get(document__owner=me, template_key="job_status")
    WikiSection.objects.create(
        document=parent.document, parent=parent, heading="test java", edit_scope="owner"
    )

    add(me, "test-java")

    assert skill_children(me) == ["test java"]


def test_duplicate_skill_is_409(me):
    skill("test-java")
    add(me, "test-java")

    response = add(me, "test-java")

    assert response.status_code == 409
    assert response.json()["code"] == "PROFILE_SKILL_DUPLICATED"


def test_concept_or_unknown_skill_is_400(me):
    skill("test-concept", category=Skill.Category.CONCEPT)

    assert add(me, "test-concept").status_code == 400
    assert add(me, "no-such-skill").status_code == 400
    assert not UserSkill.objects.filter(user=me).exists()


def test_skill_limit(me):
    for number in range(30):
        UserSkill.objects.create(user=me, skill=skill(f"test-s{number}"), level=1)
    skill("test-one-more")

    response = add(me, "test-one-more")

    assert response.status_code == 400
    assert response.json()["code"] == "PROFILE_SKILL_LIMIT"


def test_full_subsections_still_add_skill(me):
    parent = WikiSection.objects.get(document__owner=me, template_key="job_status")
    WikiSection.objects.bulk_create(
        WikiSection(
            document=parent.document,
            parent=parent,
            heading=f"섹션 {n}",
            sort_order=n,
            edit_scope="owner",
        )
        for n in range(SUBSECTION_LIMIT)
    )
    skill("test-java", "Test Java")

    # 하위 섹션이 꽉 차도 기술은 추가되고, 섹션만 만들지 않는다
    response = add(me, "test-java")
    assert response.status_code == 201
    assert response.json()["data"]["wiki_section_added"] is False
    assert "Test Java" not in skill_children(me)


def fill_subsections(user, count, duplicated=False):
    """취준 현황 아래 하위 섹션을 count개 만든다. duplicated면 마지막 두 개를 같은 제목으로."""
    parent = WikiSection.objects.get(document__owner=user, template_key="job_status")
    headings = [f"섹션 {n}" for n in range(count)]
    if duplicated:
        headings[-1] = headings[-2]
    WikiSection.objects.bulk_create(
        WikiSection(
            document=parent.document,
            parent=parent,
            heading=heading,
            sort_order=n,
            edit_scope="owner",
        )
        for n, heading in enumerate(headings)
    )


@pytest.mark.parametrize(
    ("count", "duplicated", "expected"),
    [
        (SUBSECTION_LIMIT - 1, False, SUBSECTION_LIMIT),
        (SUBSECTION_LIMIT, False, SUBSECTION_LIMIT),
        # 리뷰: 제목이 겹치는 섹션이 있으면 중복을 뺀 개수로 세서 한도를 넘었다
        (SUBSECTION_LIMIT, True, SUBSECTION_LIMIT),
        (SUBSECTION_LIMIT - 1, True, SUBSECTION_LIMIT),
    ],
)
def test_subsection_limit_counts_real_sections(me, count, duplicated, expected):
    fill_subsections(me, count, duplicated)
    skill("test-java", "Test Java")

    assert add(me, "test-java").status_code == 201
    assert len(skill_children(me)) == expected


def test_hidden_job_status_gets_no_subsection(me):
    WikiSection.objects.filter(document__owner=me, template_key="job_status").update(is_hidden=True)
    skill("test-java", "Test Java")

    response = add(me, "test-java")
    assert response.status_code == 201
    assert response.json()["data"]["wiki_section_added"] is False
    assert skill_children(me) == []


def test_user_without_wiki_can_add_skill(classroom):  # noqa: F811
    user = make_user("위키없음", classroom)
    skill("test-java")

    assert add(user, "test-java").status_code == 201


def test_change_level(me):
    skill("test-java")
    add(me, "test-java", 0)

    response = client_for(me).patch(detail_url("test-java"), {"level": 2}, format="json")

    assert response.status_code == 200
    assert UserSkill.objects.get(user=me).level == 2


def test_bad_level_is_400(me):
    skill("test-java")
    add(me, "test-java")

    response = client_for(me).patch(detail_url("test-java"), {"level": 5}, format="json")

    assert response.status_code == 400


def test_delete_keeps_wiki_subsection(me):
    skill("test-java", "Test Java")
    add(me, "test-java")

    response = client_for(me).delete(detail_url("test-java"))

    assert response.status_code == 200
    assert response.json()["data"]["skills"] == []
    # 내가 쓴 내용이 있을 수 있어 위키 섹션은 남긴다
    assert skill_children(me) == ["Test Java"]


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_other_skill_is_404(me, method):
    other = make_user("남", me.classroom)
    UserSkill.objects.create(user=other, skill=skill("test-java"), level=1)

    response = getattr(client_for(me), method)(detail_url("test-java"), {"level": 1}, format="json")

    assert response.status_code == 404
    assert response.json()["code"] == "PROFILE_SKILL_NOT_FOUND"


def test_login_required(client):
    assert client.post(URL, {}, format="json").status_code == 401


def test_new_wiki_starts_with_signup_skills(classroom):  # noqa: F811
    user = make_user("새내기", classroom)
    UserSkill.objects.create(user=user, skill=skill("test-b", "Bbb"), level=1)
    UserSkill.objects.create(user=user, skill=skill("test-a", "Aaa"), level=2)

    document = create_personal_wiki(user)

    # 숙련도 높은 순 → 이름순
    assert skill_children(user) == ["Aaa", "Bbb"]
    document.refresh_from_db()
    assert document.edit_count == 0


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_same_skill_added_twice_at_once(classroom):  # noqa: F811
    user = make_user("동시", classroom)
    create_personal_wiki(user)
    skill("test-java", "Test Java")
    barrier = Barrier(2)

    def call(_):
        try:
            barrier.wait(timeout=10)
            return add(user, "test-java").status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        statuses = sorted(pool.map(call, range(2)))

    # 500 없이 하나만 추가되고, 하위 섹션도 하나
    assert statuses == [201, 409]
    assert UserSkill.objects.filter(user=user).count() == 1
    assert skill_children(user) == ["Test Java"]
