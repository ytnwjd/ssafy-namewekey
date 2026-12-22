"""검색 테스트 공통: 가짜 Elasticsearch 클라이언트와 es fixture. 부른 내용을 calls에 남긴다."""

from fnmatch import fnmatch

import pytest

from apps.search import indexing


class FakeIndices:
    """client.indices 중 색인 코드가 쓰는 것만."""

    def __init__(self, es):
        self.es = es
        self.existing = set()
        self.aliases = {}  # 별칭 -> 인덱스 이름 집합

    def create(self, index, **kwargs):
        self.es.calls.append(("indices.create", {"index": index, **kwargs}))
        self.existing.add(index)

    def delete(self, index):
        self.es.calls.append(("indices.delete", {"index": index}))
        self.existing.discard(index)

    def refresh(self, index):
        self.es.calls.append(("indices.refresh", {"index": index}))

    def exists(self, index):
        return index in self.existing

    def exists_alias(self, name):
        return bool(self.aliases.get(name))

    def get_alias(self, name):
        return {index: {} for index in self.aliases[name]}

    def get(self, index):
        return {name: {} for name in self.existing if fnmatch(name, index)}

    def update_aliases(self, actions):
        self.es.calls.append(("indices.update_aliases", {"actions": actions}))
        for action in actions:
            ((kind, body),) = action.items()
            if kind == "add":
                self.aliases.setdefault(body["alias"], set()).add(body["index"])
            elif kind == "remove":
                self.aliases[body["alias"]].discard(body["index"])
            elif kind == "remove_index":
                self.existing.discard(body["index"])


def must_not_ids(query):
    """bool 쿼리의 must_not에 든 ids 값 (정렬). 쿼리 구조는 여기서만 읽는다."""
    clauses = query.get("bool", {}).get("must_not", [])
    return sorted(value for clause in clauses for value in clause.get("ids", {}).get("values", []))


class FakeES:
    """search는 hits를 돌려주고, fail에 예외를 넣으면 search · index · bulk가 그 예외를 낸다."""

    def __init__(self):
        self.calls = []
        self.hits = []
        self.total = None
        self.fail = None
        self.indices = FakeIndices(self)

    def options(self, **kwargs):
        self.calls.append(("options", kwargs))
        return self

    def _call(self, name, kwargs):
        self.calls.append((name, kwargs))
        if self.fail is not None:
            raise self.fail

    def index(self, **kwargs):
        self._call("index", kwargs)

    def delete(self, **kwargs):
        self._call("delete", kwargs)

    def bulk(self, operations):
        self._call("bulk", {"operations": operations})
        return {"errors": False, "items": []}

    def search(self, **kwargs):
        """hits를 돌려준다. 진짜 ES처럼 must_not ids로 뺀 문서는 hits와 건수에서 모두 빠진다.

        total을 정해 두면 (hits보다 많이 찾은 것처럼) 그 값에서 뺀 hits 수만큼 줄인다.
        흉내는 must_not ids 하나만 낸다. 쿼리를 더 해석해야 하면 FakeES를 키우지 말고
        로컬 ES 응답을 스냅샷으로 떠서 fixture로 비교하는 쪽으로 바꾼다.
        """
        self._call("search", kwargs)
        excluded = set(must_not_ids(kwargs.get("query", {})))
        hits = [hit for hit in self.hits if hit["_id"] not in excluded]
        found = len(self.hits) if self.total is None else self.total
        total = found - (len(self.hits) - len(hits))
        return {"hits": {"total": {"value": total}, "hits": hits}}

    def last_excluded_ids(self):
        """마지막 search에서 must_not ids로 뺀 문서 id (정렬)."""
        return must_not_ids(self.named("search")[-1]["query"])

    def named(self, name):
        """name으로 부른 호출의 인자들."""
        return [kwargs for call, kwargs in self.calls if call == name]


@pytest.fixture
def es(settings, monkeypatch):
    """ES를 켠 상태로 만들고 가짜 클라이언트를 끼운다."""
    settings.ELASTICSEARCH_URL = "http://es.test:9200"
    # 테스트 트랜잭션은 롤백돼 커밋 콜백이 안 돌므로, 앞 테스트에서 모아 둔 것을 비운다
    indexing._pending.items = set()
    fake = FakeES()
    monkeypatch.setattr("apps.search.indexing.get_client", lambda: fake)
    monkeypatch.setattr("apps.search.query.get_client", lambda: fake)
    monkeypatch.setattr(
        "apps.search.management.commands.rebuild_search_index.get_client", lambda: fake
    )
    return fake
