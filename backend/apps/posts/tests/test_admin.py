"""자료 공유 admin 테스트. 숨김만 바꾸고 다른 필드는 덮어쓰지 않는다."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.posts.models import Post

pytestmark = pytest.mark.django_db

PASSWORD = "wekey-test-1234"


@pytest.fixture
def post():
    """게시된 글 하나."""
    classroom = Classroom.objects.create(
        name="테스트 99기 서울 1반", cohort=99, region="서울", class_number=1
    )
    author = User.objects.create_user(
        "author@example.com",
        PASSWORD,
        name="작성자",
        classroom=classroom,
        status=User.Status.APPROVED,
        terms_agreed_at=timezone.now(),
    )
    return Post.objects.create(
        author=author,
        classroom=classroom,
        category="tech",
        title="처음 제목",
        body="처음 본문",
        status=Post.Status.PUBLISHED,
        published_at=timezone.now(),
    )


@pytest.fixture
def root_client(client):
    """루트 관리자로 로그인한 테스트 클라이언트."""
    client.force_login(User.objects.create_superuser("root@example.com", PASSWORD, name="루트"))
    return client


def change_url(post):
    return reverse("admin:posts_post_change", args=[post.pk])


def test_change_form_edits_only_hidden(root_client, post):
    """수정 화면에서 입력칸은 숨김뿐이다."""
    response = root_client.get(change_url(post))

    assert response.status_code == 200
    assert list(response.context["adminform"].form.fields) == ["is_hidden"]


def test_hide_keeps_body_changed_after_form_opened(root_client, post):
    """화면을 연 뒤 작성자가 본문을 고쳐도, 숨김만 저장하면 새 본문이 남는다."""
    root_client.get(change_url(post))
    Post.objects.filter(pk=post.pk).update(title="새 제목", body="새 본문", view_count=7)

    response = root_client.post(change_url(post), {"is_hidden": "on"})

    assert response.status_code == 302
    post.refresh_from_db()
    assert post.is_hidden is True
    assert (post.title, post.body, post.view_count) == ("새 제목", "새 본문", 7)


def test_save_without_change_writes_nothing(root_client, post):
    """아무것도 안 바꾸고 저장하면 updated_at도 그대로다."""
    before = post.updated_at

    root_client.post(change_url(post), {})

    post.refresh_from_db()
    assert post.updated_at == before


def test_hide_and_unhide_actions(root_client, post):
    """목록에서 골라 숨기고 다시 풀 수 있다. 본문은 그대로다."""
    url = reverse("admin:posts_post_changelist")
    Post.objects.filter(pk=post.pk).update(body="새 본문")

    root_client.post(url, {"action": "hide_posts", "_selected_action": [post.pk]})
    post.refresh_from_db()
    assert post.is_hidden is True

    root_client.post(url, {"action": "unhide_posts", "_selected_action": [post.pk]})
    post.refresh_from_db()
    assert post.is_hidden is False
    assert post.body == "새 본문"


def test_cannot_add_post_from_admin(root_client):
    """글은 admin에서 만들지 않는다."""
    assert root_client.get(reverse("admin:posts_post_add")).status_code == 403
