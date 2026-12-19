"""자료 좋아요 누르기 · 취소 API 테스트."""

import threading
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.posts import views
from apps.posts.models import Post, PostLike
from apps.posts.tests.test_posts_api import client_for, detail_url, make_post, make_user

pytestmark = pytest.mark.django_db


def like_url(pk):
    """좋아요 주소."""
    return f"{detail_url(pk)}like/"


@pytest.fixture
def users():
    """같은 반 작성자 · 친구 · 반장, 다른 반 사용자, 루트."""
    mine, other = (
        Classroom.objects.create(
            name=f"테스트 99기 대전 {n}반", cohort=99, region="대전", class_number=n
        )
        for n in (1, 2)
    )
    return {
        "author": make_user("author", mine),
        "friend": make_user("friend", mine),
        "leader": make_user("leader", mine, role=User.Role.LEADER),
        "stranger": make_user("stranger", other),
        "root": make_user("root", role=User.Role.ROOT),
    }


def like(user, post, method="post"):
    """좋아요 누르기(post) · 취소(delete) 응답."""
    return getattr(client_for(user), method)(like_url(post.pk))


def test_like_then_unlike(users):
    post = make_post(users["author"])

    response = like(users["friend"], post)
    assert response.status_code == 200
    assert response.json()["data"] == {"liked": True, "like_count": 1}

    response = like(users["friend"], post, "delete")
    assert response.status_code == 200
    assert response.json()["data"] == {"liked": False, "like_count": 0}
    post.refresh_from_db()
    assert post.like_count == 0
    assert not PostLike.objects.exists()


def test_like_twice_counts_once(users):
    post = make_post(users["author"])
    like(users["friend"], post)

    response = like(users["friend"], post)

    assert response.json()["data"] == {"liked": True, "like_count": 1}
    assert PostLike.objects.filter(post=post).count() == 1


def test_unlike_without_like_is_ok(users):
    post = make_post(users["author"])

    response = like(users["friend"], post, "delete")

    assert response.status_code == 200
    assert response.json()["data"] == {"liked": False, "like_count": 0}


def test_count_is_shared_by_people(users):
    post = make_post(users["author"])
    for name in ("friend", "leader", "author", "root"):
        like(users[name], post)

    response = like(users["friend"], post, "delete")

    assert response.json()["data"]["like_count"] == 3
    post.refresh_from_db()
    assert post.like_count == 3


def test_detail_shows_my_like(users):
    post = make_post(users["author"])
    like(users["friend"], post)

    mine = client_for(users["friend"]).get(detail_url(post.pk)).json()["data"]
    theirs = client_for(users["leader"]).get(detail_url(post.pk)).json()["data"]

    assert (mine["is_liked"], mine["like_count"]) == (True, 1)
    assert (theirs["is_liked"], theirs["like_count"]) == (False, 1)


def test_list_orders_by_likes(users):
    first = make_post(users["author"], title="첫 글")
    make_post(users["author"], title="둘째 글")
    like(users["friend"], first)

    response = client_for(users["friend"]).get("/api/v1/posts/", {"ordering": "-like_count"})

    assert response.json()["data"]["results"][0]["title"] == "첫 글"


@pytest.mark.parametrize(
    "state",
    [
        {"status": Post.Status.DRAFT},
        {"is_hidden": True},
        {"deleted_at": timezone.now()},
    ],
)
@pytest.mark.parametrize("method", ["post", "delete"])
def test_unpublished_post_is_404_even_for_author(users, state, method):
    post = make_post(users["author"], **state)

    # 임시 저장 · 숨긴 글은 작성자에게 보여도 좋아요는 못 누른다
    assert like(users["author"], post, method).status_code == 404
    assert not PostLike.objects.exists()


def test_other_class_post_is_404(users):
    post = make_post(users["author"])

    assert like(users["stranger"], post).status_code == 404


def test_missing_post_is_404(users):
    assert client_for(users["friend"]).post(like_url(10**20)).status_code == 404


def test_login_required(users, client):
    post = make_post(users["author"])

    assert client.post(like_url(post.pk)).status_code == 401


def test_count_fixes_itself_from_rows(users):
    # 어떤 이유로 개수가 어긋나 있어도 다음 좋아요 때 실제 행 수로 맞춰진다
    post = make_post(users["author"], like_count=7)

    response = like(users["friend"], post)

    assert response.json()["data"]["like_count"] == 1
    post.refresh_from_db()
    assert post.like_count == 1


# 동시성: 다른 스레드가 데이터를 봐야 해서 실제로 커밋한다. 마이그레이션 시드는 끝나고 되살린다
concurrent = pytest.mark.django_db(transaction=True, serialized_rollback=True)


def run_at_once(calls):
    """요청들을 한꺼번에 출발시키고 (상태 코드, data)를 돌려준다."""
    barrier = Barrier(len(calls))

    def run(call):
        try:
            barrier.wait(timeout=10)
            response = call()
            return response.status_code, response.json()["data"]
        finally:
            connection.close()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


@concurrent
def test_many_people_like_at_once(users):
    post = make_post(users["author"])
    people = [make_user(f"friend{n}", users["friend"].classroom) for n in range(8)]

    results = run_at_once([lambda user=user: like(user, post) for user in people])

    assert {status for status, _ in results} == {200}
    # 응답마다 개수가 달라도 하나씩 늘어난 값이고, 마지막엔 행 수와 같다
    assert sorted(data["like_count"] for _, data in results) == list(range(1, 9))
    post.refresh_from_db()
    assert post.like_count == PostLike.objects.filter(post=post).count() == 8


@concurrent
def test_same_person_double_click_counts_once(users):
    post = make_post(users["author"])

    results = run_at_once([lambda: like(users["friend"], post)] * 4)

    # 중복 행 · 500 없이 모두 성공하고, 개수는 1
    assert results == [(200, {"liked": True, "like_count": 1})] * 4
    post.refresh_from_db()
    assert post.like_count == PostLike.objects.filter(post=post).count() == 1


@concurrent
def test_like_and_unlike_at_once_match_rows(users):
    post = make_post(users["author"])
    like(users["friend"], post)

    run_at_once(
        [
            lambda: like(users["friend"], post, "delete"),
            lambda: like(users["leader"], post),
            lambda: like(users["root"], post),
            lambda: like(users["friend"], post, "delete"),
        ]
    )

    post.refresh_from_db()
    assert post.like_count == PostLike.objects.filter(post=post).count() == 2


@concurrent
def test_like_waits_for_delete_and_is_404(users, monkeypatch):
    """글을 지우는 중에 좋아요가 오면 지운 뒤의 상태로 판단해 404 (지운 글의 개수는 그대로)."""
    post = make_post(users["author"])
    paused, resume = threading.Event(), threading.Event()
    original = views.get_visible_post

    def slow_get(user, pk, lock=False):
        found = original(user, pk, lock)
        if threading.current_thread().name == "deleter":
            paused.set()
            assert resume.wait(10)
        return found

    monkeypatch.setattr(views, "get_visible_post", slow_get)
    results = {}

    def call(name, user, method, url):
        try:
            results[name] = getattr(client_for(user), method)(url).status_code
        finally:
            connection.close()

    deleter = threading.Thread(
        target=call,
        args=("delete", users["author"], "delete", detail_url(post.pk)),
        name="deleter",
    )
    deleter.start()
    assert paused.wait(10)
    liker = threading.Thread(target=call, args=("like", users["friend"], "post", like_url(post.pk)))
    liker.start()
    liker.join(0.5)
    assert liker.is_alive()  # 글 행 잠금을 기다린다
    resume.set()
    deleter.join(10)
    liker.join(10)

    assert results == {"delete": 200, "like": 404}
    post.refresh_from_db()
    assert post.like_count == 0
    assert not PostLike.objects.exists()


def test_leader_cannot_like_hidden_post(users):
    # 반장은 숨긴 글을 볼 수 있지만 좋아요는 못 누른다
    post = make_post(users["author"], is_hidden=True)

    assert like(users["leader"], post).status_code == 404


def test_like_keeps_after_unhide(users):
    post = make_post(users["author"])
    like(users["friend"], post)
    Post.objects.filter(pk=post.pk).update(is_hidden=True)
    # 숨긴 동안은 취소도 못 하고, 풀면 그대로 남아 있다
    assert like(users["friend"], post, "delete").status_code == 404
    Post.objects.filter(pk=post.pk).update(is_hidden=False)

    data = client_for(users["friend"]).get(detail_url(post.pk)).json()["data"]

    assert (data["is_liked"], data["like_count"]) == (True, 1)


def run_while_paused(monkeypatch, name, first, second):
    """first가 views.name을 부른 직후(글 행을 잠근 뒤) 멈춘 사이 second를 보낸다.

    second가 잠금을 기다렸는지와 두 응답의 상태 코드를 돌려준다.
    """
    paused, resume = threading.Event(), threading.Event()
    original = getattr(views, name)

    def slow(*args, **kwargs):
        found = original(*args, **kwargs)
        if threading.current_thread().name == "first":
            paused.set()
            assert resume.wait(10)
        return found

    monkeypatch.setattr(views, name, slow)
    results = {}

    def call(key, request):
        try:
            results[key] = request().status_code
        finally:
            connection.close()

    holder = threading.Thread(target=call, args=("first", first), name="first")
    holder.start()
    assert paused.wait(10)
    waiter = threading.Thread(target=call, args=("second", second))
    waiter.start()
    waiter.join(0.5)
    waited = waiter.is_alive()
    resume.set()
    holder.join(10)
    waiter.join(10)
    return waited, results


@concurrent
def test_edit_and_like_at_once_keep_both(users, monkeypatch):
    """고치는 중에 좋아요가 오면 수정이 끝난 뒤 처리되고, 고친 제목 · 좋아요 둘 다 남는다."""
    post = make_post(users["author"])

    waited, results = run_while_paused(
        monkeypatch,
        "check_post_words",
        lambda: client_for(users["author"]).patch(
            detail_url(post.pk), {"title": "고친 제목"}, format="json"
        ),
        lambda: like(users["friend"], post),
    )

    assert waited
    assert results == {"first": 200, "second": 200}
    post.refresh_from_db()
    assert (post.title, post.like_count) == ("고친 제목", 1)


@concurrent
def test_hide_while_liking_waits_and_keeps_count(users, monkeypatch):
    """좋아요를 처리하는 중에 관리자가 숨기면, 숨김은 좋아요가 끝난 뒤에 들어가고 개수는 남는다."""
    post = make_post(users["author"])

    def hide():
        Post.objects.filter(pk=post.pk).update(is_hidden=True)
        return type("Done", (), {"status_code": 200})()

    waited, results = run_while_paused(
        monkeypatch, "get_visible_post", lambda: like(users["friend"], post), hide
    )

    assert waited
    assert results == {"first": 200, "second": 200}
    post.refresh_from_db()
    assert (post.is_hidden, post.like_count) == (True, 1)
