"""ES 색인: 전체 재색인(별칭 교체)과 한 건 반영.

- rebuild(kind): 새 인덱스를 만들어 다 채운 뒤 별칭을 한 번에 옮기고 옛 인덱스를 지운다.
  채우는 동안에도 검색은 옛 인덱스로 계속된다. 공고처럼 SQL로 한꺼번에 들어오는 데이터,
  시그널을 거치지 않는 queryset.update 변경도 이것으로 맞춘다 (search-sync가 주기적으로 돈다).
- schedule(kind, pk): 저장 · 삭제 시그널이 부른다. 트랜잭션이 커밋된 뒤에 한 번만 반영한다.
  ES가 꺼져 있거나 실패해도 저장 요청은 실패시키지 않고 로그만 남긴다 (다음 재색인 때 맞춰진다).
"""

import logging
import threading

from django.db import transaction
from django.utils import timezone

from apps.search.client import SearchUnavailable, get_client, is_enabled
from apps.search.documents import INDEX_SETTINGS, SPECS, indexable_rows, load_indexable, to_document

logger = logging.getLogger(__name__)

BULK_CHUNK = 500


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
    """kind 인덱스를 새로 만들어 별칭을 옮긴다. 색인한 문서 수를 돌려준다."""
    client = client or get_client()
    alias = SPECS[kind].alias
    current = _current_indices(client, alias)

    # 지난 재색인이 중간에 실패해 남은 인덱스 (별칭이 없는 {alias}-*) 정리
    for name in client.indices.get(index=f"{alias}-*"):
        if name not in current:
            client.indices.delete(index=name)

    new = f"{alias}-{timezone.now():%Y%m%d%H%M%S%f}"
    _create_index(client, kind, new)
    count = 0
    try:
        actions = []
        for row in indexable_rows(kind).iterator(chunk_size=BULK_CHUNK):
            actions += [{"index": {"_index": new, "_id": str(row.pk)}}, to_document(kind, row)]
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
    # 별칭 없이 자동 생성된 같은 이름의 인덱스가 있으면 별칭을 붙일 수 없어 같이 지운다
    if not current and client.indices.exists(index=alias):
        swap.append({"remove_index": {"index": alias}})
    client.indices.update_aliases(actions=swap)
    for name in current:
        client.indices.delete(index=name)
    return count


def index_one(kind, pk):
    """한 건을 지금 상태로 반영한다. 색인할 상태가 아니면 ES에서 지운다. 실패는 로그만 남긴다."""
    alias = SPECS[kind].alias
    try:
        client = get_client()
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
