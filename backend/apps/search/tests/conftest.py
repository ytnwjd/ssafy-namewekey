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
        self._call("search", kwargs)
        # 진짜 ES처럼 must_not ids로 뺀 문서는 hits와 건수에서 모두 빠진다
        excluded = {
            value
            for clause in kwargs.get("query", {}).get("bool", {}).get("must_not", [])
            for value in clause.get("ids", {}).get("values", [])
        }
        hits = [hit for hit in self.hits if hit["_id"] not in excluded]
        total = len(hits) if self.total is None else self.total
        return {"hits": {"total": {"value": total}, "hits": hits}}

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
