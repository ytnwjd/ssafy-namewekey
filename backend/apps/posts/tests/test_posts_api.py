"""자료 공유 작성 · 목록 · 상세 · 수정 · 삭제 API 테스트."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.common.models import BannedWord
from apps.posts.models import Post
from apps.posts.serializers import make_excerpt

pytestmark = pytest.mark.django_db

LIST_URL = "/api/v1/posts/"
VALID = {
    "category": "coding_test",
    "title": "DP 정리",
    "body": "# 점화식\n\n작은 문제부터",
    "tags": ["DP"],
}


def detail_url(pk):
    """상세 주소."""
    return f"{LIST_URL}{pk}/"


@pytest.fixture
def classes():
    """테스트 전용 반 두 개."""
    return [
        Classroom.objects.create(
            name=f"테스트 99기 서울 {n}반", cohort=99, region="서울", class_number=n
        )
        for n in (1, 2)
    ]


def make_user(name, classroom=None, **kwargs):
    """승인된 사용자."""
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


@pytest.fixture
def users(classes):
    """같은 반 작성자 · 친구 · 반장, 다른 반 사용자, 루트."""
    mine, other = classes
    return {
        "author": make_user("author", mine),
        "friend": make_user("friend", mine),
        "leader": make_user("leader", mine, role=User.Role.LEADER),
        "other_leader": make_user("oleader", other, role=User.Role.LEADER),
        "stranger": make_user("stranger", other),
        "root": make_user("root", role=User.Role.ROOT),
    }


def client_for(user):
    """access 토큰을 붙인 클라이언트."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def make_post(author, **kwargs):
    """게시된 글 (기본)."""
    kwargs.setdefault("category", "tech")
    kwargs.setdefault("title", "글")
    kwargs.setdefault("status", Post.Status.PUBLISHED)
    if kwargs["status"] == Post.Status.PUBLISHED:
        kwargs.setdefault("published_at", timezone.now())
    return Post.objects.create(author=author, classroom=author.classroom, **kwargs)


def list_titles(client, **params):
    """목록 제목만."""
    response = client.get(LIST_URL, params)
    assert response.status_code == 200
    return [item["title"] for item in response.json()["data"]["results"]]


# 작성


def test_create_publishes_in_my_classroom(users):
    response = client_for(users["author"]).post(LIST_URL, VALID, format="json")

    assert response.status_code == 201
    data = response.json()["data"]
    post = Post.objects.get(pk=data["id"])
    assert post.classroom == users["author"].classroom
    assert post.author == users["author"]
    assert post.published_at is not None
    assert data["status"] == "published"
    assert data["can_edit"] is True
    assert data["author"]["name"] == "author"


def test_create_draft_has_no_published_at(users):
    body = {**VALID, "status": "draft"}
    response = client_for(users["author"]).post(LIST_URL, body, format="json")

    assert response.status_code == 201
    assert Post.objects.get().published_at is None


def test_create_cleans_tags(users):
    body = {**VALID, "tags": [" #DP ", "dp", "", "그리디"]}
    response = client_for(users["author"]).post(LIST_URL, body, format="json")

    assert response.json()["data"]["tags"] == ["DP", "그리디"]


def test_create_rejects_too_many_tags(users):
    body = {**VALID, "tags": [f"t{n}" for n in range(11)]}
    response = client_for(users["author"]).post(LIST_URL, body, format="json")

    assert response.status_code == 400
    assert "tags" in response.json()["details"]


@pytest.mark.parametrize("field", ["category", "title"])
def test_create_requires_field(users, field):
    body = {key: value for key, value in VALID.items() if key != field}
    response = client_for(users["author"]).post(LIST_URL, body, format="json")

    assert response.status_code == 400
    assert set(response.json()["details"]) == {field}


def test_create_rejects_banned_word_in_tags(users):
    BannedWord.objects.create(word="금지어", classroom=users["author"].classroom)
    body = {**VALID, "tags": ["금지어"]}
    response = client_for(users["author"]).post(LIST_URL, body, format="json")

    assert response.status_code == 400
    assert response.json()["code"] == "BANNED_WORD_INCLUDED"
    assert not Post.objects.exists()


def test_root_without_classroom_cannot_create(users):
    response = client_for(users["root"]).post(LIST_URL, VALID, format="json")

    assert response.status_code == 403


def test_pending_user_cannot_create(classes):
    pending = make_user("pending", classes[0], status=User.Status.PENDING)
    response = client_for(pending).post(LIST_URL, VALID, format="json")

    assert response.status_code == 403
    assert response.json()["code"] == "ACCOUNT_NOT_APPROVED"


# 목록


def test_list_shows_only_my_classroom_published(users):
    make_post(users["author"], title="우리 반")
    make_post(users["stranger"], title="다른 반")
    make_post(users["author"], title="임시", status=Post.Status.DRAFT)
    make_post(users["author"], title="숨김", is_hidden=True)
    make_post(users["author"], title="삭제", deleted_at=timezone.now())

    assert list_titles(client_for(users["friend"])) == ["우리 반"]


def test_root_sees_every_classroom(users):
    make_post(users["author"], title="1반")
    make_post(users["stranger"], title="2반")

    assert set(list_titles(client_for(users["root"]))) == {"1반", "2반"}


def test_list_filters(users):
    make_post(users["author"], title="DP 풀이", category="coding_test", tags=["DP"])
    make_post(users["author"], title="면접 후기", category="interview", body="그리디 질문")

    client = client_for(users["friend"])
    assert list_titles(client, category="interview") == ["면접 후기"]
    assert list_titles(client, tag="DP") == ["DP 풀이"]
    # 태그는 대소문자 · 앞의 #을 무시하고 거른다
    assert list_titles(client, tag="dp") == ["DP 풀이"]
    assert list_titles(client, tag="#Dp") == ["DP 풀이"]
    assert list_titles(client, tag="D") == []
    assert list_titles(client, q="그리디") == ["면접 후기"]
    assert list_titles(client, q="dp") == ["DP 풀이"]


def test_list_orders_by_latest_or_likes(users):
    now = timezone.now()
    make_post(users["author"], title="옛날 인기", like_count=5, published_at=now.replace(year=2025))
    make_post(users["author"], title="새 글", like_count=1, published_at=now)

    client = client_for(users["friend"])
    assert list_titles(client) == ["새 글", "옛날 인기"]
    assert list_titles(client, ordering="-like_count") == ["옛날 인기", "새 글"]


def test_list_rejects_unknown_ordering(users):
    response = client_for(users["friend"]).get(LIST_URL, {"ordering": "title"})

    assert response.status_code == 400


def test_draft_list_is_mine_only(users):
    make_post(users["author"], title="내 임시", status=Post.Status.DRAFT)
    make_post(users["friend"], title="친구 임시", status=Post.Status.DRAFT)

    assert list_titles(client_for(users["author"]), status="draft") == ["내 임시"]


def test_list_item_has_excerpt_not_body(users):
    make_post(users["author"], body="## 제목\n\n**굵게** 쓴 `코드`")

    item = client_for(users["friend"]).get(LIST_URL).json()["data"]["results"][0]
    assert "body" not in item
    assert item["excerpt"] == "제목 굵게 쓴 코드"


def test_excerpt_keeps_word_spacing_around_emphasis():
    assert make_excerpt("**만료 시간**을 꼭 `TTL`로") == "만료 시간을 꼭 TTL로"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        # 본문 속 기호는 Markdown 문법이 아니라서 그대로 둔다
        ("dp[i] = dp[i-1] + dp[i-2]", "dp[i] = dp[i-1] + dp[i-2]"),
        ("코테 (필수) 준비 2026-12-21 합격!", "코테 (필수) 준비 2026-12-21 합격!"),
        ("snake_case 와 __init__ 메서드", "snake_case 와 init 메서드"),
        ("2*3*4 = 24, a * b", "2*3*4 = 24, a * b"),
        ("배열 arr[0]은 [미정]", "배열 arr[0]은 [미정]"),
        # 문법으로 쓰인 것만 지운다
        ("[백준 1234](https://boj.kr/1234) 풀이", "백준 1234 풀이"),
        ("![구조도](/media/a.png) 설명", "구조도 설명"),
        ("# 제목\n## 소제목\n> 인용", "제목 소제목 인용"),
        ("- 하나\n* 둘\n1. 셋\n- [x] 끝낸 일\n> - 인용 속 목록", "하나 둘 셋 끝낸 일 인용 속 목록"),
        ("| 이름 | 점수 |\n| --- | :-: |\n| dp[i] | 10 |", "이름 점수 dp[i] 10"),
        ("위\n\n---\n\n아래", "위 아래"),
        ("앞\n```python\nprint(dp[0])\n```\n뒤", "앞 뒤"),
        ("*기울임* 과 _밑줄_ 과 ~~취소~~", "기울임 과 밑줄 과 취소"),
    ],
)
def test_excerpt_removes_only_markdown_syntax(body, expected):
    assert make_excerpt(body) == expected


def test_excerpt_is_cut():
    assert make_excerpt("가" * 200) == "가" * 120 + "…"


@pytest.mark.parametrize("unit", ["**a ", "*a ", "~~a ", "[", " "])
def test_excerpt_of_max_length_body_is_fast(unit):
    """닫지 않은 기호가 반복되는 5만 자 글도 바로 끝난다 (전체를 처리하면 5초 넘게 걸렸다)."""
    body = (unit * 50000)[:50000]

    started = time.perf_counter()
    make_excerpt(body)

    assert time.perf_counter() - started < 1


@pytest.mark.parametrize("url", [LIST_URL, "/api/v1/main/community/"])
def test_list_reads_only_the_head_of_body(users, url):
    """목록 · 메인은 5만 자 본문을 DB에서 다 가져오지 않는다."""
    make_post(users["author"], body="## 긴 글\n" + "가" * 40000, source_text="재료" * 10000)
    client = client_for(users["friend"])

    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)

    assert response.status_code == 200
    data = response.json()["data"]
    [item] = data["results"] if "results" in data else data["recent_posts"]
    assert item["excerpt"].startswith("긴 글 가가") and len(item["excerpt"]) == 121
    head = 'LEFT("post"."body", 2000)'
    [sql] = [query["sql"] for query in queries if head in query["sql"]]
    rest = sql.replace(head, "")
    assert '"post"."body"' not in rest and '"post"."source_text"' not in rest


# 상세


def test_detail_counts_view(users):
    post = make_post(users["author"])
    response = client_for(users["friend"]).get(detail_url(post.pk))

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["view_count"] == 1
    assert data["can_edit"] is False
    assert data["can_delete"] is False


def test_author_view_is_not_counted(users):
    """작성자가 보거나 고치기 화면을 열 때는 조회 수가 오르지 않는다."""
    post = make_post(users["author"])

    response = client_for(users["author"]).get(detail_url(post.pk))

    assert response.json()["data"]["view_count"] == 0
    post.refresh_from_db()
    assert post.view_count == 0


@pytest.mark.parametrize(
    ("kwargs", "viewer", "status"),
    [
        ({}, "stranger", 404),
        ({}, "root", 200),
        ({"status": Post.Status.DRAFT}, "friend", 404),
        ({"status": Post.Status.DRAFT}, "author", 200),
        ({"is_hidden": True}, "friend", 404),
        ({"is_hidden": True}, "author", 200),
        ({"is_hidden": True}, "leader", 200),
        ({"is_hidden": True}, "other_leader", 404),
        ({"deleted_at": timezone.now()}, "author", 404),
    ],
)
def test_detail_visibility(users, kwargs, viewer, status):
    post = make_post(users["author"], **kwargs)
    response = client_for(users[viewer]).get(detail_url(post.pk))

    assert response.status_code == status


def test_detail_of_missing_post(users):
    client = client_for(users["friend"])

    assert client.get(detail_url(999999)).status_code == 404
    assert client.get(detail_url(2**63)).status_code == 404


def test_detail_of_withdrawn_author(users):
    post = make_post(users["author"])
    users["author"].delete()

    data = client_for(users["friend"]).get(detail_url(post.pk)).json()["data"]
    assert data["author"] is None
    assert data["can_edit"] is False


# 수정


def test_author_updates_only_sent_fields(users):
    post = make_post(users["author"], body="원래 본문", tags=["DP"])
    response = client_for(users["author"]).patch(
        detail_url(post.pk), {"title": "새 제목"}, format="json"
    )

    assert response.status_code == 200
    post.refresh_from_db()
    assert post.title == "새 제목"
    assert post.body == "원래 본문"
    assert post.tags == ["DP"]


def test_publish_draft(users):
    post = make_post(users["author"], status=Post.Status.DRAFT)
    response = client_for(users["author"]).patch(
        detail_url(post.pk), {"status": "published"}, format="json"
    )

    assert response.status_code == 200
    post.refresh_from_db()
    assert post.status == Post.Status.PUBLISHED
    assert post.published_at is not None


def test_cannot_unpublish(users):
    post = make_post(users["author"])
    response = client_for(users["author"]).patch(
        detail_url(post.pk), {"status": "draft"}, format="json"
    )

    assert response.status_code == 400
    assert response.json()["code"] == "POST_ALREADY_PUBLISHED"


def test_update_writes_only_sent_fields(users):
    post = make_post(users["author"])

    with CaptureQueriesContext(connection) as queries:
        client_for(users["author"]).patch(detail_url(post.pk), {"title": "새 제목"}, format="json")

    # 다른 요청이 바꿀 수 있는 값(조회 수 · 숨김 · 삭제)은 UPDATE에 들어가지 않는다
    update = next(q["sql"] for q in queries if q["sql"].startswith('UPDATE "post"'))
    assert '"title"' in update and '"updated_at"' in update
    for column in ("view_count", "is_hidden", "deleted_at", "like_count", "body"):
        assert f'"{column}"' not in update


def hold_lock_then(post_pk, change, barrier):
    """글 행을 먼저 잠근 채로 잠시 기다렸다가 바꾼다 (관리자 숨김 · 다른 삭제 흉내)."""
    try:
        with transaction.atomic():
            Post.objects.select_for_update().get(pk=post_pk)
            barrier.wait(timeout=10)
            time.sleep(0.3)
            Post.objects.filter(pk=post_pk).update(**change)
    finally:
        connection.close()


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.parametrize(
    ("change", "status"),
    [({"is_hidden": True}, 403), ({"deleted_at": timezone.now()}, 404)],
)
def test_update_waits_for_hide_or_delete_and_does_not_undo_it(users, change, status):
    post = make_post(users["author"], view_count=5)
    barrier = Barrier(2)

    def edit():
        try:
            barrier.wait(timeout=10)
            return (
                client_for(users["author"])
                .patch(detail_url(post.pk), {"title": "늦은 수정"}, format="json")
                .status_code
            )
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        pool.submit(hold_lock_then, post.pk, change, barrier)
        result = pool.submit(edit).result()

    # 수정은 숨김 · 삭제가 끝난 뒤의 상태로 판단하고, 그 값을 되돌리지 않는다
    assert result == status
    post.refresh_from_db()
    assert post.title == "글"
    for field, value in change.items():
        assert getattr(post, field) == value


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_update_keeps_view_count_raised_meanwhile(users):
    post = make_post(users["author"], view_count=5)
    barrier = Barrier(2)

    def edit():
        try:
            barrier.wait(timeout=10)
            return (
                client_for(users["author"])
                .patch(detail_url(post.pk), {"title": "새 제목"}, format="json")
                .status_code
            )
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        pool.submit(hold_lock_then, post.pk, {"view_count": 6}, barrier)
        assert pool.submit(edit).result() == 200

    post.refresh_from_db()
    assert (post.title, post.view_count) == ("새 제목", 6)


@pytest.mark.parametrize("editor", ["friend", "leader", "root"])
def test_only_author_updates(users, editor):
    post = make_post(users["author"])
    response = client_for(users[editor]).patch(detail_url(post.pk), {"title": "x"}, format="json")

    assert response.status_code == 403


def test_author_cannot_update_hidden_post(users):
    post = make_post(users["author"], is_hidden=True)
    response = client_for(users["author"]).patch(detail_url(post.pk), {"title": "x"}, format="json")

    assert response.status_code == 403


def test_update_checks_banned_words(users):
    BannedWord.objects.create(word="금지어")
    post = make_post(users["author"])
    response = client_for(users["author"]).patch(
        detail_url(post.pk), {"body": "금 지 어"}, format="json"
    )

    assert response.status_code == 400
    post.refresh_from_db()
    assert post.body == ""


# 삭제


@pytest.mark.parametrize("deleter", ["author", "leader", "root"])
def test_delete_by_author_or_admin(users, deleter):
    post = make_post(users["author"])
    response = client_for(users[deleter]).delete(detail_url(post.pk))

    assert response.status_code == 200
    assert response.json()["data"] is None
    post.refresh_from_db()
    assert post.deleted_at is not None


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_deletes_delete_once(users):
    post = make_post(users["author"])
    barrier = Barrier(2)

    def delete(user):
        try:
            barrier.wait(timeout=10)
            return client_for(user).delete(detail_url(post.pk)).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        statuses = sorted(pool.map(delete, [users["author"], users["leader"]]))

    assert statuses == [200, 404]


@pytest.mark.parametrize(("deleter", "status"), [("friend", 403), ("other_leader", 404)])
def test_others_cannot_delete(users, deleter, status):
    post = make_post(users["author"])
    response = client_for(users[deleter]).delete(detail_url(post.pk))

    assert response.status_code == status
    post.refresh_from_db()
    assert post.deleted_at is None
