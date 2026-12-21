"""반 활동 인덱스: 활동 문서 변환 · 재색인(별칭 교체 · 잠금) 테스트 (가짜 ES)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.db import connections
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.chat.models import ChatMessage, ChatRoom
from apps.companies.models import Company
from apps.posts.models import Post
from apps.search.activity import (
    ACTIVITY_LOCK_KEY,
    activity_documents,
    actor_key,
    rebuild_activity,
)
from apps.search.indexing import LOCK_NAMESPACE, RebuildInProgress
from apps.search.models import SearchLog
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection

pytestmark = pytest.mark.django_db

SEOUL = ZoneInfo("Asia/Seoul")


@pytest.fixture
def activity_es(es, monkeypatch):
    monkeypatch.setattr("apps.search.activity.get_client", lambda: es)
    monkeypatch.setattr(
        "apps.search.management.commands.sync_activity_index.get_client", lambda: es
    )
    return es


@pytest.fixture
def classroom():
    return Classroom.objects.create(cohort=99, region="서울", class_number=1, name="99기 서울 1반")


@pytest.fixture
def user(classroom):
    return User.objects.create_user(
        "member@example.com",
        "wekey-test-1234",
        name="반 친구",
        classroom=classroom,
        status=User.Status.APPROVED,
        terms_agreed_at=timezone.now(),
    )


@pytest.fixture
def room(classroom, user):
    return ChatRoom.objects.create(
        classroom=classroom, room_type=ChatRoom.RoomType.ALL, name="99기 서울 1반", created_by=user
    )


def set_created(model, pk, at):
    """auto_now_add라 만든 뒤 시각을 바꾼다."""
    model.objects.filter(pk=pk).update(created_at=at)


def docs():
    return dict(activity_documents())


def make_revision(document, editor, section=None, **kwargs):
    section = section or WikiSection.objects.create(
        document=document, heading="면접 후기", body="1차 기술 면접", edit_scope="owner"
    )
    return WikiRevision.objects.create(
        section=section,
        document=document,
        version=1,
        heading="면접 후기",
        body="1차 기술 면접",
        editor=editor,
        **kwargs,
    )


# ── 문서 변환 ──


def test_chat_message_becomes_activity_with_seoul_weekday_and_hour(room, user, classroom):
    message = ChatMessage.objects.create(room=room, sender=user, content="오늘 코테 봤어요")
    # 2026-12-21(월) 23:30 서울 = 14:30 UTC
    set_created(ChatMessage, message.pk, datetime(2026, 12, 21, 23, 30, tzinfo=SEOUL))

    doc = docs()[f"chat-{message.pk}"]

    assert doc["kind"] == "chat"
    assert doc["kind_label"] == "채팅"
    assert doc["weekday"] == "1 월"
    assert doc["hour"] == 23
    assert doc["classroom_id"] == classroom.pk
    assert doc["classroom"] == "99기 서울 1반"
    assert doc["room_type"] == "반 전체방"
    assert doc["at"].startswith("2026-12-21T14:30:00")


def test_activity_has_no_name_or_message_body_and_actor_is_anonymous(room, user):
    message = ChatMessage.objects.create(room=room, sender=user, content="비밀 이야기")

    doc = docs()[f"chat-{message.pk}"]

    assert "비밀 이야기" not in str(doc)
    assert user.name not in str(doc)
    assert user.email not in str(doc)
    assert doc["actor"] == actor_key(user.pk)
    assert doc["actor"] != str(user.pk)
    assert len(doc["actor"]) == 16


def test_actor_key_is_stable_per_user_and_none_without_user():
    assert actor_key(1) == actor_key(1)
    assert actor_key(1) != actor_key(2)
    assert actor_key(None) is None


def test_skips_system_deleted_and_hidden_messages(room, user):
    kept = ChatMessage.objects.create(room=room, sender=user, content="안녕하세요")
    system = ChatMessage.objects.create(
        room=room, content="입장했어요", message_type=ChatMessage.MessageType.SYSTEM
    )
    deleted = ChatMessage.objects.create(
        room=room, sender=user, content="지움", deleted_at=timezone.now()
    )
    hidden = ChatMessage.objects.create(room=room, sender=user, content="숨김", is_hidden=True)

    ids = set(docs())

    assert f"chat-{kept.pk}" in ids
    assert not {f"chat-{m.pk}" for m in (system, deleted, hidden)} & ids


def test_company_wiki_edit_counts_for_editor_classroom(user, classroom):
    company = Company.objects.create(name="토스")
    document = WikiDocument.objects.create(doc_type="company", title="토스", company=company)
    revision = make_revision(document, user)

    doc = docs()[f"wiki-{revision.pk}"]

    assert doc["wiki_type"] == "기업 위키"
    assert doc["company"] == "토스"
    assert doc["classroom_id"] == classroom.pk


def test_personal_wiki_edit_and_hidden_revision(user):
    document = WikiDocument.objects.create(
        doc_type="personal", title="반 친구", owner=user, classroom=user.classroom
    )
    shown = make_revision(document, user)
    hidden = make_revision(document, user, is_hidden=True)

    result = docs()

    assert result[f"wiki-{shown.pk}"]["wiki_type"] == "개인 위키"
    assert "company" not in result[f"wiki-{shown.pk}"]
    assert f"wiki-{hidden.pk}" not in result


def test_hidden_company_wiki_edits_are_not_activity(user):
    shown_company = Company.objects.create(name="토스")
    hidden_company = Company.objects.create(name="숨긴 기업", is_hidden=True)
    shown = make_revision(
        WikiDocument.objects.create(doc_type="company", title="토스", company=shown_company),
        user,
    )
    hidden = make_revision(
        WikiDocument.objects.create(doc_type="company", title="숨김", company=hidden_company),
        user,
    )

    result = docs()

    assert f"wiki-{shown.pk}" in result
    assert f"wiki-{hidden.pk}" not in result


def test_hidden_section_and_its_children_edits_are_not_activity(user):
    document = WikiDocument.objects.create(
        doc_type="personal", title="반 친구", owner=user, classroom=user.classroom
    )

    def section(heading, **kwargs):
        return WikiSection.objects.create(
            document=document, heading=heading, edit_scope="owner", **kwargs
        )

    hidden_parent = section("숨긴 섹션", is_hidden=True)
    visible_parent = section("보이는 섹션")
    revisions = {
        "hidden": make_revision(document, user, section=hidden_parent),
        "child_of_hidden": make_revision(
            document, user, section=section("하위", parent=hidden_parent)
        ),
        "visible": make_revision(document, user, section=visible_parent),
        "visible_child": make_revision(
            document, user, section=section("보이는 하위", parent=visible_parent)
        ),
    }

    result = docs()

    assert {name for name, rev in revisions.items() if f"wiki-{rev.pk}" in result} == {
        "visible",
        "visible_child",
    }


def test_only_published_posts_with_category_label(user, classroom):
    def make(**kwargs):
        kwargs.setdefault("status", Post.Status.PUBLISHED)
        kwargs.setdefault("published_at", timezone.now())
        return Post.objects.create(
            classroom=classroom, author=user, category="interview", title="면접 정리", **kwargs
        )

    published = make()
    draft = make(status=Post.Status.DRAFT, published_at=None)
    deleted = make(deleted_at=timezone.now())

    result = docs()

    assert result[f"post-{published.pk}"]["post_category"] == "면접"
    assert f"post-{draft.pk}" not in result
    assert f"post-{deleted.pk}" not in result


def test_search_keyword_is_normalized_and_left_user_has_no_actor(user, classroom):
    log = SearchLog.objects.create(user=user, keyword="  Kafka ", search_type="all", result_count=3)
    left = SearchLog.objects.create(user=None, keyword="토스", search_type="wiki", result_count=1)

    result = docs()

    assert result[f"search-{log.pk}"]["keyword"] == "kafka"
    assert result[f"search-{log.pk}"]["classroom_id"] == classroom.pk
    assert result[f"search-{left.pk}"]["classroom"] == "반 없음"
    assert "actor" not in result[f"search-{left.pk}"]


def test_since_keeps_only_recent_activity(room, user):
    old = ChatMessage.objects.create(room=room, sender=user, content="옛날")
    set_created(ChatMessage, old.pk, timezone.now() - timedelta(days=40))
    new = ChatMessage.objects.create(room=room, sender=user, content="요즘")

    ids = set(dict(activity_documents(since=timezone.now() - timedelta(days=30))))

    assert ids == {f"chat-{new.pk}"}


# ── 재색인 ──


def test_rebuild_fills_new_index_then_swaps_alias(activity_es, room, user):
    ChatMessage.objects.create(room=room, sender=user, content="안녕")
    SearchLog.objects.create(user=user, keyword="토스", search_type="all", result_count=1)
    activity_es.indices.existing.add("wekey-activity-old")
    activity_es.indices.aliases["wekey-activity"] = {"wekey-activity-old"}

    count = rebuild_activity()

    assert count == 2
    (created,) = activity_es.named("indices.create")
    new = created["index"]
    assert new.startswith("wekey-activity-")
    assert created["mappings"]["dynamic"] == "strict"
    (bulk,) = activity_es.named("bulk")
    assert [op["index"]["_index"] for op in bulk["operations"][::2]] == [new, new]
    assert activity_es.indices.aliases["wekey-activity"] == {new}
    assert "wekey-activity-old" not in activity_es.indices.existing


def test_rebuild_failure_drops_new_index_and_keeps_alias(activity_es, room, user):
    ChatMessage.objects.create(room=room, sender=user, content="안녕")
    activity_es.indices.existing.add("wekey-activity-old")
    activity_es.indices.aliases["wekey-activity"] = {"wekey-activity-old"}
    activity_es.fail = RuntimeError("bulk 실패")

    with pytest.raises(RuntimeError):
        rebuild_activity()

    assert activity_es.indices.aliases["wekey-activity"] == {"wekey-activity-old"}
    assert activity_es.indices.existing == {"wekey-activity-old"}


def test_rebuild_skips_while_another_rebuild_holds_the_lock(activity_es):
    other = connections.create_connection("default")
    try:
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s, %s)", (LOCK_NAMESPACE, ACTIVITY_LOCK_KEY))
        with pytest.raises(RebuildInProgress):
            rebuild_activity()
        assert activity_es.named("indices.create") == []
    finally:
        other.close()


def test_rebuild_releases_lock_after_failure(activity_es, room, user):
    ChatMessage.objects.create(room=room, sender=user, content="안녕")
    activity_es.fail = RuntimeError("bulk 실패")
    with pytest.raises(RuntimeError):
        rebuild_activity()

    activity_es.fail = None
    assert rebuild_activity() == 1


def test_command_prints_count(activity_es, room, user, capsys):
    ChatMessage.objects.create(room=room, sender=user, content="안녕")

    call_command("sync_activity_index", "--days", "7")

    assert "wekey-activity: 1건" in capsys.readouterr().out
