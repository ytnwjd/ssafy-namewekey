"""통합 검색의 시연 마스킹 (settings.DEMO_MASKING) 테스트 (가짜 ES)."""

import pytest

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.search.query import _hidden_by_name
from apps.search.tests.test_search_api import client_for, hit, make_post, make_user
from apps.wiki.models import WikiDocument

pytestmark = pytest.mark.django_db

URL = "/api/v1/search/"


@pytest.fixture
def people(classes):
    """같은 반: 시연 동의한 나, 동의하지 않은 친구."""
    room = classes[0]
    me = make_user("나동의", room)
    User.objects.filter(pk=me.pk).update(is_demo_consented=True)
    friend = make_user("유수정", room)
    return me, friend


@pytest.fixture
def classes():
    return [
        Classroom.objects.create(cohort=99, region="서울", class_number=1, name="99기 서울 1반")
    ]


def personal_wiki(owner):
    return WikiDocument.objects.create(
        doc_type="personal", title=owner.name, owner=owner, classroom=owner.classroom
    )


def search(user, **params):
    return client_for(user).get(URL, params).json()["data"]


def test_wiki_title_of_masked_owner_is_hidden(people, es, settings):
    settings.DEMO_MASKING = True
    me, friend = people
    es.hits = [hit(personal_wiki(friend), title=["<mark>유수정</mark>"])]

    [result] = search(me, q="카프카", type="wiki")["results"]

    assert result["title_html"] == "유**"


def test_searching_masked_owner_by_name_finds_nothing(people, es, settings):
    settings.DEMO_MASKING = True
    me, friend = people
    es.hits = [hit(personal_wiki(friend), title=["<mark>유수정</mark>"])]

    assert search(me, q="유수정 위키", type="wiki")["results"] == []


@pytest.mark.parametrize("keyword", ["alex", "ALEX KIM", "aLeX"])
def test_searching_masked_owner_by_name_ignores_case(people, es, settings, keyword):
    settings.DEMO_MASKING = True
    me, _ = people
    alex = make_user("Alex Kim", me.classroom)
    es.hits = [hit(personal_wiki(alex), title=["<mark>Alex</mark> Kim"])]

    assert search(me, q=keyword, type="wiki")["results"] == []


def must_not_ids(es):
    clauses = es.named("search")[-1]["query"]["bool"].get("must_not", [])
    return [value for clause in clauses for value in clause["ids"]["values"]]


def test_name_search_excludes_masked_wiki_from_count_and_pages(people, es, settings):
    settings.DEMO_MASKING = True
    me, friend = people
    hidden = personal_wiki(friend)
    es.hits = [hit(hidden, title=["<mark>유수정</mark>"])]

    found = search(me, q="유수정", type="wiki")

    # 결과만 빼면 count로 있다는 게 드러나므로 ES 쿼리에서 빼서 건수 · 페이지에도 반영한다
    assert must_not_ids(es) == [str(hidden.pk)]
    assert found["count"] == 0
    assert found["results"] == []


def test_name_search_excludes_masked_wiki_from_overview_count(people, es, settings):
    settings.DEMO_MASKING = True
    me, friend = people
    es.hits = [hit(personal_wiki(friend), title=["<mark>유수정</mark>"])]

    sections = search(me, q="유수정", type="all")["sections"]

    assert sections["wiki"]["count"] == 0


def test_other_masked_wikis_are_not_excluded(people, es, settings):
    settings.DEMO_MASKING = True
    me, friend = people
    other = make_user("임승화", me.classroom)
    personal_wiki(friend)
    kept = personal_wiki(other)
    es.hits = [hit(kept)]

    found = search(me, q="유수정", type="wiki")

    assert found["count"] == 1
    assert [r["id"] for r in found["results"]] == [kept.pk]


def test_consented_owner_wiki_is_not_excluded_by_name(people, es, settings):
    settings.DEMO_MASKING = True
    me, _ = people
    es.hits = [hit(personal_wiki(me))]

    found = search(me, q="나동의", type="wiki")

    # 결과에서 빼던 때와 같이 _masked_owner인 위키만 뺀다
    assert must_not_ids(es) == []
    assert found["count"] == 1


def test_company_wiki_is_not_excluded_by_name(people, es, settings):
    settings.DEMO_MASKING = True
    me, _ = people
    company = Company.objects.create(name="유수정랩")
    wiki = WikiDocument.objects.create(doc_type="company", title="유수정랩", company=company)
    es.hits = [hit(wiki)]

    found = search(me, q="유수정", type="wiki")

    assert must_not_ids(es) == []
    assert found["count"] == 1


def test_hidden_by_name_reads_masked_wikis_in_one_query(
    people, settings, django_assert_num_queries
):
    settings.DEMO_MASKING = True
    me, friend = people
    personal_wiki(friend)
    for number in range(30):
        personal_wiki(make_user(f"미동의{number}", me.classroom))

    with django_assert_num_queries(1):
        hidden = _hidden_by_name("유수정")

    assert hidden == [WikiDocument.objects.get(owner=friend).pk]


def test_nothing_is_excluded_when_masking_is_off(people, es):
    me, friend = people
    es.hits = [hit(personal_wiki(friend))]

    found = search(me, q="유수정", type="wiki")

    assert must_not_ids(es) == []
    assert found["count"] == 1


def test_consented_owner_wiki_is_not_masked(people, es, settings):
    settings.DEMO_MASKING = True
    me, _ = people
    es.hits = [hit(personal_wiki(me), title=["<mark>나동의</mark>"])]

    [result] = search(me, q="나동의", type="wiki")["results"]

    assert result["title_html"] == "<mark>나동의</mark>"


def test_post_author_of_masked_user_is_hidden(people, es, settings):
    settings.DEMO_MASKING = True
    me, friend = people
    es.hits = [hit(make_post(friend))]

    [result] = search(me, q="카프카", type="posts")["results"]

    assert result["author_name"] == "유**"


def test_names_are_shown_when_masking_is_off(people, es):
    me, friend = people
    es.hits = [hit(personal_wiki(friend))]

    [result] = search(me, q="유수정", type="wiki")["results"]

    assert result["title_html"] == "유수정"
