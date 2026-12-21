"""통합 검색 API 테스트 (가짜 ES). 쿼리 모양 · 반 범위 · DB 권한 재확인 · 검색 로그."""

import pytest
from django.utils import timezone
from elastic_transport import ConnectionError as ESConnectionError
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.jobs.models import JobPosting
from apps.posts.models import Post
from apps.search.models import SearchLog
from apps.wiki.models import WikiDocument, WikiSection

pytestmark = pytest.mark.django_db

URL = "/api/v1/search/"


@pytest.fixture
def classes():
    return [
        Classroom.objects.create(cohort=99, region="서울", class_number=n, name=f"99기 서울 {n}반")
        for n in (1, 2)
    ]


def make_user(name, classroom=None, **kwargs):
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


@pytest.fixture
def users(classes):
    mine, other = classes
    return {
        "me": make_user("me", mine),
        "friend": make_user("friend", mine),
        "stranger": make_user("stranger", other),
        "no_class": make_user("noclass"),
        "root": make_user("root", role=User.Role.ROOT),
    }


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def make_post(author, **kwargs):
    kwargs.setdefault("status", Post.Status.PUBLISHED)
    kwargs.setdefault("published_at", timezone.now())
    return Post.objects.create(
        classroom=author.classroom,
        author=author,
        category="tech",
        title=kwargs.pop("title", "카프카 정리"),
        body=kwargs.pop("body", "파티션과 <컨슈머> 그룹"),
        **kwargs,
    )


def hit(row, **highlight):
    return {"_id": str(row.pk), "highlight": highlight}


def search_filters(es):
    return es.named("search")[-1]["query"]["bool"]["filter"]


# ── 입력 · 오류 ──


def test_login_required():
    assert APIClient().get(URL, {"q": "카프카"}).status_code == 401


@pytest.mark.parametrize("q", ["", "   ", "가" * 101])
def test_invalid_keyword(users, es, q):
    response = client_for(users["me"]).get(URL, {"q": q, "type": "posts"})
    assert response.status_code == 400
    assert es.named("search") == []


def test_unknown_type(users, es):
    assert client_for(users["me"]).get(URL, {"q": "a", "type": "chat"}).status_code == 400


def test_search_off_is_503(users):
    response = client_for(users["me"]).get(URL, {"q": "카프카"})
    assert response.status_code == 503
    assert response.json()["code"] == "SEARCH_UNAVAILABLE"
    assert not SearchLog.objects.exists()


def test_es_down_is_503(users, es):
    es.fail = ESConnectionError("connection refused")
    response = client_for(users["me"]).get(URL, {"q": "카프카", "type": "jobs"})
    assert response.status_code == 503
    assert response.json()["code"] == "SEARCH_UNAVAILABLE"


# ── 쿼리 모양 · 반 범위 ──


def test_query_uses_keyword_fields_highlight_and_paging(users, es):
    client_for(users["me"]).get(
        URL, {"q": "  카프카   스트림  ", "type": "posts", "page": 3, "page_size": 5}
    )
    [call] = es.named("search")
    assert call["index"] == "wekey-posts"
    assert (call["from_"], call["size"], call["source"]) == (10, 5, False)
    match = call["query"]["bool"]["must"][0]["multi_match"]
    assert match["query"] == "카프카 스트림"
    assert "title^3" in match["fields"]
    assert call["highlight"]["encoder"] == "html"
    assert call["highlight"]["fields"]["title"] == {"number_of_fragments": 0}
    assert call["highlight"]["require_field_match"] is False


def test_wiki_scope_is_my_class_and_company_wikis(users, es, classes):
    client_for(users["me"]).get(URL, {"q": "토스", "type": "wiki"})
    [scope] = search_filters(es)
    should = scope["bool"]["should"]
    assert {"term": {"doc_type": "company"}} in should
    assert {
        "bool": {
            "filter": [
                {"term": {"doc_type": "personal"}},
                {"term": {"classroom_id": classes[0].pk}},
            ]
        }
    } in should


def test_user_without_class_sees_only_company_wikis(users, es):
    client_for(users["no_class"]).get(URL, {"q": "토스", "type": "wiki"})
    assert search_filters(es) == [
        {"bool": {"should": [{"term": {"doc_type": "company"}}], "minimum_should_match": 1}}
    ]


def test_post_scope_is_my_class(users, es, classes):
    client_for(users["me"]).get(URL, {"q": "카프카", "type": "posts"})
    assert search_filters(es) == [{"term": {"classroom_id": classes[0].pk}}]


def test_user_without_class_has_no_posts_to_search(users, es):
    response = client_for(users["no_class"]).get(URL, {"q": "카프카", "type": "posts"})
    assert response.json()["data"]["count"] == 0
    assert es.named("search") == []


def test_root_and_jobs_are_not_scoped(users, es):
    client_for(users["root"]).get(URL, {"q": "토스", "type": "wiki"})
    client_for(users["me"]).get(URL, {"q": "백엔드", "type": "jobs"})
    assert [call["query"]["bool"]["filter"] for call in es.named("search")] == [[], []]


# ── 결과: DB 권한 재확인 · 모양 ──


def test_results_are_rechecked_against_the_database(users, es):
    visible = make_post(users["friend"])
    hidden = make_post(users["friend"], is_hidden=True)  # ES 반영이 늦어 아직 남아 있는 글
    other_class = make_post(users["stranger"])
    es.hits = [
        hit(visible, title=["<mark>카</mark><mark>프카</mark> 정리"]),
        hit(hidden),
        hit(other_class),
    ]
    es.total = 3

    data = client_for(users["me"]).get(URL, {"q": "카프카", "type": "posts"}).json()["data"]

    assert data["count"] == 3  # ES가 찾은 수 그대로
    [result] = data["results"]
    assert result["id"] == visible.pk
    assert result["title_html"] == "<mark>카프카</mark> 정리"
    # 본문 하이라이트가 없으면 원문을 이스케이프해 미리보기로 준다
    assert result["snippet_html"] == "파티션과 &lt;컨슈머&gt; 그룹"
    assert result["author_name"] == "friend"


def test_wiki_results(users, es):
    company = Company.objects.create(name="토스")
    company_wiki = WikiDocument.objects.create(doc_type="company", title="토스", company=company)
    others = WikiDocument.objects.create(
        doc_type="personal",
        title="stranger",
        owner=users["stranger"],
        classroom=users["stranger"].classroom,
    )
    WikiSection.objects.create(
        document=company_wiki, heading="면접 후기", body="토스 면접은 2번", edit_scope="all"
    )
    es.hits = [hit(company_wiki, body=["<mark>토스</mark> 면접"]), hit(others)]

    data = client_for(users["me"]).get(URL, {"q": "토스", "type": "wiki"}).json()["data"]

    [result] = data["results"]
    assert (result["id"], result["doc_type"], result["company_id"]) == (
        company_wiki.pk,
        "company",
        company.pk,
    )
    assert result["snippet_html"] == "<mark>토스</mark> 면접"


@pytest.fixture
def secret_wiki(users):
    """같은 반 위키. 주인이 '연봉' 섹션을 방금 숨겼고, ES에는 아직 숨기기 전 본문이 남아 있다."""
    document = WikiDocument.objects.create(
        doc_type="personal",
        title="friend",
        owner=users["friend"],
        classroom=users["friend"].classroom,
    )
    WikiSection.objects.create(
        document=document,
        heading="소개",
        body="토스 지원 준비 중",
        sort_order=1,
        edit_scope="owner",
    )
    WikiSection.objects.create(
        document=document,
        heading="연봉",
        body="토스 최종 연봉 6000",
        sort_order=2,
        is_hidden=True,
        edit_scope="owner",
    )
    return document


def test_stale_highlight_of_a_hidden_section_is_not_shown(users, es, secret_wiki):
    es.hits = [hit(secret_wiki, body=["<mark>토스</mark> 최종 연봉 6000"])]

    [result] = (
        client_for(users["me"]).get(URL, {"q": "토스", "type": "wiki"}).json()["data"]["results"]
    )

    assert "6000" not in result["snippet_html"]
    # 지금 보이는 섹션으로 미리보기를 만든다
    assert result["snippet_html"] == "소개\n토스 지원 준비 중".replace("\n", " ")


def test_highlight_of_a_visible_section_is_kept(users, es, secret_wiki):
    es.hits = [hit(secret_wiki, body=["소개\n<mark>토스</mark> 지원 준비 중"])]

    [result] = (
        client_for(users["me"]).get(URL, {"q": "토스", "type": "wiki"}).json()["data"]["results"]
    )

    assert result["snippet_html"] == "소개\n<mark>토스</mark> 지원 준비 중"


@pytest.mark.parametrize(
    "stale",
    [
        {"title": ["<mark>카프카</mark> 옛 제목"]},
        {"body": ["지운 <mark>카프카</mark> 문단"]},
    ],
)
def test_stale_post_highlight_falls_back_to_current_text(users, es, stale):
    post = make_post(users["friend"])  # 글을 고친 뒤 ES 반영이 늦은 경우
    es.hits = [hit(post, **stale)]

    [result] = (
        client_for(users["me"]).get(URL, {"q": "카프카", "type": "posts"}).json()["data"]["results"]
    )

    assert result["title_html"] == "카프카 정리"
    assert result["snippet_html"] == "파티션과 &lt;컨슈머&gt; 그룹"


def test_escaped_highlight_matching_current_text_is_kept(users, es):
    post = make_post(users["friend"])
    es.hits = [hit(post, body=["파티션과 &lt;<mark>컨슈머</mark>&gt; 그룹"])]

    [result] = (
        client_for(users["me"]).get(URL, {"q": "컨슈머", "type": "posts"}).json()["data"]["results"]
    )

    assert result["snippet_html"] == "파티션과 &lt;<mark>컨슈머</mark>&gt; 그룹"


def test_job_results(users, es):
    job = JobPosting.objects.create(
        source="saramin",
        source_id="search-1",
        url="https://example.com/jobs/1",
        company_name_raw="토스",
        title="백엔드 개발자",
        description="Kotlin · Spring",
        career_type="new",
        location="서울",
        posted_at=timezone.now(),
        is_always_open=True,
    )
    es.hits = [hit(job)]

    [result] = (
        client_for(users["me"]).get(URL, {"q": "백엔드", "type": "jobs"}).json()["data"]["results"]
    )
    assert result["company_name"] == "토스"
    assert result["title_html"] == "백엔드 개발자"
    assert result["is_always_open"] is True


# ── 전체 탭 · 검색 로그 ──


def test_all_searches_every_kind_and_logs_once(users, es):
    post = make_post(users["me"])
    es.hits = [hit(post)]  # 가짜 ES는 어느 인덱스에도 같은 hits를 준다

    response = client_for(users["me"]).get(URL, {"q": " 카프카 "})

    data = response.json()["data"]
    assert data["type"] == "all"
    assert set(data["sections"]) == {"wiki", "posts", "jobs"}
    assert [r["id"] for r in data["sections"]["posts"]["results"]] == [post.pk]
    assert [call["index"] for call in es.named("search")] == [
        "wekey-wiki",
        "wekey-posts",
        "wekey-jobs",
    ]
    assert {call["size"] for call in es.named("search")} == {3}
    [log] = SearchLog.objects.all()
    assert (log.user, log.keyword, log.search_type, log.result_count) == (
        users["me"],
        "카프카",
        "all",
        3,
    )


def test_tab_and_page_requests_are_not_logged(users, es):
    client_for(users["me"]).get(URL, {"q": "카프카", "type": "posts"})
    client_for(users["me"]).get(URL, {"q": "카프카", "type": "posts", "page": 2})
    assert not SearchLog.objects.exists()
