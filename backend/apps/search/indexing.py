"""ES 색인: 전체 재색인(별칭 교체)과 한 건 반영.

- rebuild(kind): 새 인덱스를 만들어 다 채운 뒤 별칭을 한 번에 옮기고 옛 인덱스를 지운다.
  채우는 동안에도 검색은 옛 인덱스로 계속된다. 공고처럼 SQL로 한꺼번에 들어오는 데이터,
  시그널을 거치지 않는 queryset.update 변경도 이것으로 맞춘다 (search-sync가 주기적으로 돈다).
- schedule(kind, pk): 저장 · 삭제 시그널이 부른다. 트랜잭션이 커밋된 뒤에 한 번만 반영한다.
  ES가 꺼져 있거나 실패해도 저장 요청은 실패시키지 않고 로그만 남긴다 (다음 재색인 때 맞춰진다).

동시성
- 같은 종류의 재색인은 Postgres advisory lock으로 하나만 돈다. 겹치면 뒤에 온 쪽은 건너뛴다
  (겹치면 서로의 새 인덱스를 "남은 인덱스"로 알고 지울 수 있다).
- 재색인이 DB를 읽은 뒤 저장된 글은 옛 인덱스에만 들어간다. 그래서 별칭을 옮긴 뒤
  시작 시각(조금 앞당김) 이후에 바뀐 행을 한 번 더 반영한다.
- 재색인이 읽은 뒤 물리 삭제된 행은 삭제 시그널이 옛 인덱스에서만 지우고, DB에 없어
  changed_since로도 찾을 수 없다. 그래서 새 인덱스에 넣은 pk 중 별칭을 옮긴 뒤 DB에 없는
  것도 따라잡기 때 지운다.
- 한 건 반영은 요청 스레드에서 돌므로 짧게 기다리고 재시도하지 않는다 (ES가 멈춰도 저장은 빠르게).
- 같은 글을 거의 동시에 두 번 고치면 늦게 읽은 쪽이 먼저 반영돼 ES에 옛 내용이 남을 수 있다.
  ES 버전(external version)으로 막을 수 있지만 위키는 섹션 삭제 등으로 기준 시각이 애매해
  두지 않는다. 노출 여부는 검색할 때 DB 권한으로 다시 확인하고, 내용은 다음 재색인 때 맞춰진다.
"""

import logging
import threading
from contextlib import contextmanager
from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone

from apps.search.client import SearchUnavailable, get_client, is_enabled
from apps.search.documents import (
    INDEX_SETTINGS,
    KINDS,
    SPECS,
    indexable_rows,
    load_indexable,
    to_document,
)

logger = logging.getLogger(__name__)

BULK_CHUNK = 500
# 재색인 잠금 키 (pg advisory lock의 첫 번째 키). 두 번째 키는 종류 순서
LOCK_NAMESPACE = 0x5EA4C4
# 따라잡기 기준을 앞당기는 시간: 재색인 시작 전에 저장했지만 커밋이 늦은 트랜잭션까지 잡으려고
CATCH_UP_MARGIN = timedelta(minutes=1)
# 한 건 반영은 저장 요청 안에서 도므로 짧게
SYNC_TIMEOUT = 2


class RebuildInProgress(Exception):
    """같은 종류의 재색인이 이미 돌고 있다."""


@contextmanager
def _rebuild_lock(kind):
    """같은 종류의 재색인을 하나만 돌린다. 이미 돌고 있으면 RebuildInProgress."""
    key = (LOCK_NAMESPACE, KINDS.index(kind))
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", key)
        if not cursor.fetchone()[0]:
            raise RebuildInProgress(f"{kind}: 다른 재색인이 돌고 있어 건너뜀")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s, %s)", key)


def _create_index(client, kind, name):
    client.indices.create(index=name, settings=INDEX_SETTINGS, mappings=SPECS[kind].mappings)


def _bulk(client, name, actions):
    """bulk 요청 하나. 실패한 문서가 있으면 RuntimeError."""
    response = client.bulk(operations=actions)
    if response.get("errors"):
        failed = [item for item in response["items"] if "error" in next(iter(item.values()))]
        raise RuntimeError(f"{name}: {len(failed)} document(s) failed, first={failed[:1]}")


def _current_indices(client, alias):
    """별칭이 가리키는 인덱스 이름들."""
    if not client.indices.exists_alias(name=alias):
        return []
    return list(client.indices.get_alias(name=alias))


def rebuild(kind, client=None):
    """kind 인덱스를 새로 만들어 별칭을 옮긴다. 색인한 문서 수를 돌려준다.

    같은 종류의 재색인이 이미 돌고 있으면 RebuildInProgress.
    """
    client = client or get_client()
    with _rebuild_lock(kind):
        return _rebuild(kind, client)


def _rebuild(kind, client):
    alias = SPECS[kind].alias
    started = timezone.now()
    current = _current_indices(client, alias)

    # 지난 재색인이 중간에 실패해 남은 인덱스 (별칭이 없는 {alias}-*) 정리
    for name in client.indices.get(index=f"{alias}-*"):
        if name not in current:
            client.indices.delete(index=name)

    new = f"{alias}-{timezone.now():%Y%m%d%H%M%S%f}"
    _create_index(client, kind, new)
    indexed = set()
    try:
        actions = []
        for row in indexable_rows(kind).iterator(chunk_size=BULK_CHUNK):
            actions += [{"index": {"_index": new, "_id": str(row.pk)}}, to_document(kind, row)]
            indexed.add(row.pk)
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
    # 별칭 없이 자동 생성된 같은 이름의 인덱스가 있으면 별칭을 붙일 수 없어 같이 지운다
    if not current and client.indices.exists(index=alias):
        swap.append({"remove_index": {"index": alias}})
    client.indices.update_aliases(actions=swap)
    for name in current:
        client.indices.delete(index=name)

    # 채우는 동안 저장 · 삭제된 행은 옛 인덱스에만 반영됐으므로 새 인덱스에 다시 반영한다.
    # 별칭을 옮긴 뒤에 읽어야 이후 삭제는 시그널이 새 인덱스에서 지운다
    changed = SPECS[kind].changed_since(started - CATCH_UP_MARGIN)
    for pk in sorted(changed | _deleted_since_read(kind, indexed)):
        index_one(kind, pk)
    return len(indexed)


def _deleted_since_read(kind, pks):
    """재색인이 읽은 pk 중 지금 DB에 행이 없는 것 (재색인 중 물리 삭제)."""
    model = indexable_rows(kind).model
    ordered = sorted(pks)
    existing = set()
    # IN 목록이 너무 길어지지 않게 나눠서 확인한다
    for start in range(0, len(ordered), BULK_CHUNK):
        chunk = ordered[start : start + BULK_CHUNK]
        existing |= set(model.objects.filter(pk__in=chunk).values_list("pk", flat=True))
    return pks - existing


def index_one(kind, pk):
    """한 건을 지금 상태로 반영한다. 색인할 상태가 아니면 ES에서 지운다. 실패는 로그만 남긴다."""
    alias = SPECS[kind].alias
    try:
        client = get_client().options(request_timeout=SYNC_TIMEOUT, max_retries=0)
        row = load_indexable(kind, pk)
        if row is None:
            client.options(ignore_status=404).delete(index=alias, id=str(pk))
        else:
            # 별칭이 없으면 (재색인 전) 매핑 없는 인덱스가 자동으로 생기지 않게 실패시킨다
            client.index(
                index=alias, id=str(pk), document=to_document(kind, row), require_alias=True
            )
    except SearchUnavailable:
        return
    except Exception:
        logger.warning("search index sync failed: %s %s", kind, pk, exc_info=True)


_pending = threading.local()


def _flush():
    """이번 트랜잭션에서 바뀐 행을 한 번씩 반영한다."""
    items = getattr(_pending, "items", None)
    if not items:
        return
    _pending.items = set()
    for kind, pk in sorted(items):
        index_one(kind, pk)


def schedule(kind, pk):
    """커밋 뒤에 kind/pk를 ES에 반영한다. 같은 트랜잭션에서 여러 번 불러도 한 번만 보낸다."""
    if not is_enabled() or pk is None:
        return
    if not hasattr(_pending, "items"):
        _pending.items = set()
    _pending.items.add((kind, pk))
    # 롤백되면 콜백이 사라지므로 매번 등록한다. 먼저 도는 콜백이 모아 둔 것을 다 비운다
    transaction.on_commit(_flush)
