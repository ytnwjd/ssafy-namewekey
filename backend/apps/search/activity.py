"""반 활동 인덱스: 채팅 · 위키 편집 · 자료 게시 · 검색을 한 건씩 문서로 모은다 (Kibana용).

- rebuild_activity(): DB에서 다 읽어 새 인덱스를 채운 뒤 별칭을 한 번에 옮긴다.
  활동은 지워지거나 숨겨지기도 해서 한 건씩 더하지 않고 매번 새로 만든다
  (search-sync가 주기적으로 돈다).
- 사람 이름 · 아이디는 넣지 않는다. 활동한 사람 수만 셀 수 있게 actor에 HMAC 익명 키를 둔다.
- 요일 · 시각은 서울 시간으로 미리 계산해 둔다 (Kibana 히트맵이 브라우저 시간대에 흔들리지 않게).
"""

import hashlib
import hmac
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import connection
from django.utils import timezone

from apps.accounts.models import Classroom
from apps.chat.models import ChatMessage, ChatRoom
from apps.posts.models import Post
from apps.search.client import get_client
from apps.search.indexing import (
    BULK_CHUNK,
    LOCK_NAMESPACE,
    RebuildInProgress,
    _bulk,
    _current_indices,
)
from apps.search.models import SearchLog
from apps.wiki.models import WikiDocument, WikiRevision

# 재색인 잠금 두 번째 키 (검색 인덱스는 KINDS 순서 0, 1, 2를 쓴다)
ACTIVITY_LOCK_KEY = 100
SEOUL = ZoneInfo("Asia/Seoul")
WEEKDAYS = ["1 월", "2 화", "3 수", "4 목", "5 금", "6 토", "7 일"]  # 앞 숫자로 정렬된다

KIND_LABELS = {
    "chat": "채팅",
    "wiki": "위키 편집",
    "post": "자료 게시",
    "search": "검색",
}

MAPPINGS = {
    "dynamic": "strict",
    "properties": {
        "kind": {"type": "keyword"},
        "kind_label": {"type": "keyword"},
        "at": {"type": "date"},
        "weekday": {"type": "keyword"},
        "hour": {"type": "integer"},
        "classroom_id": {"type": "integer"},
        "classroom": {"type": "keyword"},
        "actor": {"type": "keyword"},
        "room_type": {"type": "keyword"},
        "wiki_type": {"type": "keyword"},
        "company": {"type": "keyword"},
        "post_category": {"type": "keyword"},
        "keyword": {"type": "keyword"},
        "search_type": {"type": "keyword"},
    },
}


def activity_alias():
    return f"{settings.SEARCH_INDEX_PREFIX}-activity"


def actor_key(user_id):
    """사람마다 같은 값이지만 user id로 되돌릴 수 없는 키."""
    if user_id is None:
        return None
    digest = hmac.new(settings.SECRET_KEY.encode(), f"activity:{user_id}".encode(), hashlib.sha256)
    return digest.hexdigest()[:16]


def _base(kind, at, classroom_id, user_id, classrooms):
    local = timezone.localtime(at, SEOUL)
    doc = {
        "kind": kind,
        "kind_label": KIND_LABELS[kind],
        "at": at.isoformat(),
        "weekday": WEEKDAYS[local.weekday()],
        "hour": local.hour,
        "classroom_id": classroom_id,
        "classroom": classrooms.get(classroom_id, "반 없음"),
    }
    actor = actor_key(user_id)
    if actor:
        doc["actor"] = actor
    return doc


def _chat_rows(since):
    rows = ChatMessage.objects.filter(
        message_type=ChatMessage.MessageType.TEXT, deleted_at__isnull=True, is_hidden=False
    )
    if since:
        rows = rows.filter(created_at__gte=since)
    return rows.values_list(
        "pk", "created_at", "room__classroom_id", "sender_id", "room__room_type"
    )


def _wiki_rows(since):
    # 검색 색인(wiki_body)과 같은 기준: 숨긴 문서 · 기업 · 섹션(상위 섹션을 숨기면 하위도)은 뺀다
    rows = (
        WikiRevision.objects.filter(
            is_hidden=False,
            document__deleted_at__isnull=True,
            document__is_hidden=False,
            section__is_hidden=False,
        )
        .exclude(document__company__is_hidden=True)
        .exclude(section__parent__is_hidden=True)
    )
    if since:
        rows = rows.filter(created_at__gte=since)
    return rows.values_list(
        "pk",
        "created_at",
        "document__classroom_id",
        "editor_id",
        "editor__classroom_id",
        "document__doc_type",
        "document__company__name",
    )


def _post_rows(since):
    rows = Post.objects.filter(
        status=Post.Status.PUBLISHED,
        published_at__isnull=False,
        deleted_at__isnull=True,
        is_hidden=False,
    )
    if since:
        rows = rows.filter(published_at__gte=since)
    return rows.values_list("pk", "published_at", "classroom_id", "author_id", "category")


def _search_rows(since):
    rows = SearchLog.objects.all()
    if since:
        rows = rows.filter(created_at__gte=since)
    return rows.values_list(
        "pk", "created_at", "user__classroom_id", "user_id", "keyword", "search_type"
    )


def activity_documents(since=None):
    """(문서 id, 문서) 를 차례로 돌려준다. since가 있으면 그 뒤 활동만."""
    classrooms = dict(Classroom.objects.values_list("pk", "name"))
    categories = dict(Post.Category.choices)
    wiki_types = dict(WikiDocument.DocType.choices)
    room_types = dict(ChatRoom.RoomType.choices)

    for pk, at, classroom_id, user_id, room_type in _chat_rows(since).iterator(BULK_CHUNK):
        doc = _base("chat", at, classroom_id, user_id, classrooms)
        doc["room_type"] = room_types.get(room_type, room_type)
        yield f"chat-{pk}", doc

    rows = _wiki_rows(since).iterator(BULK_CHUNK)
    for pk, at, doc_classroom_id, user_id, editor_classroom_id, doc_type, company in rows:
        # 기업 위키는 반이 없어서 편집한 사람의 반으로 센다
        doc = _base("wiki", at, doc_classroom_id or editor_classroom_id, user_id, classrooms)
        doc["wiki_type"] = wiki_types.get(doc_type, doc_type)
        if company:
            doc["company"] = company
        yield f"wiki-{pk}", doc

    for pk, at, classroom_id, user_id, category in _post_rows(since).iterator(BULK_CHUNK):
        doc = _base("post", at, classroom_id, user_id, classrooms)
        doc["post_category"] = categories.get(category, category)
        yield f"post-{pk}", doc

    for pk, at, classroom_id, user_id, keyword, search_type in _search_rows(since).iterator(
        BULK_CHUNK
    ):
        doc = _base("search", at, classroom_id, user_id, classrooms)
        doc["keyword"] = keyword.strip().lower()
        doc["search_type"] = search_type
        yield f"search-{pk}", doc


def _lock():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", (LOCK_NAMESPACE, ACTIVITY_LOCK_KEY))
        return cursor.fetchone()[0]


def _unlock():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_unlock(%s, %s)", (LOCK_NAMESPACE, ACTIVITY_LOCK_KEY))


def rebuild_activity(days=None, client=None):
    """활동 인덱스를 새로 만들어 별칭을 옮긴다. 넣은 문서 수를 돌려준다.

    days가 있으면 최근 days일 활동만 넣는다. 이미 다른 쪽이 돌고 있으면 RebuildInProgress.
    """
    client = client or get_client()
    if not _lock():
        raise RebuildInProgress("activity: 다른 재색인이 돌고 있어 건너뜀")
    try:
        return _rebuild(client, timezone.now() - timedelta(days=days) if days else None)
    finally:
        _unlock()


def _rebuild(client, since):
    alias = activity_alias()
    current = _current_indices(client, alias)
    for name in client.indices.get(index=f"{alias}-*"):
        if name not in current:  # 지난번에 실패해 남은 인덱스
            client.indices.delete(index=name)

    new = f"{alias}-{timezone.now():%Y%m%d%H%M%S%f}"
    client.indices.create(
        index=new, settings={"number_of_shards": 1, "number_of_replicas": 0}, mappings=MAPPINGS
    )
    count = 0
    try:
        actions = []
        for doc_id, doc in activity_documents(since):
            actions += [{"index": {"_index": new, "_id": doc_id}}, doc]
            count += 1
            if len(actions) >= BULK_CHUNK * 2:
                _bulk(client, new, actions)
                actions = []
        if actions:
            _bulk(client, new, actions)
        client.indices.refresh(index=new)
    except Exception:
        client.indices.delete(index=new)
        raise

    swap = [{"add": {"index": new, "alias": alias}}]
    swap += [{"remove": {"index": name, "alias": alias}} for name in current]
    if not current and client.indices.exists(index=alias):
        swap.append({"remove_index": {"index": alias}})
    client.indices.update_aliases(actions=swap)
    for name in current:
        client.indices.delete(index=name)
    return count
