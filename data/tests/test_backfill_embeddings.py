from consumer import embedding
from scripts import backfill_embeddings as backfill


DIM = backfill.VECTOR_DIM


def article(article_id=1, *, title="title", summary=None, content_hash="hash"):
    return (article_id, f"https://example.test/{article_id}", title, summary, content_hash)


def setup_candidates(monkeypatch, rows):
    candidates = list(rows)
    state = {row[0]: {"hash": row[4], "target": True} for row in rows}

    def snapshot():
        active = [row for row in candidates if state[row[0]]["target"]]
        return len(active), max((row[0] for row in active), default=None)

    def fetch(after_id, through_id, batch_size):
        return [
            row for row in candidates
            if after_id < row[0] <= through_id and state[row[0]]["target"]
        ][:batch_size]

    monkeypatch.setattr(backfill, "_target_snapshot", snapshot)
    monkeypatch.setattr(backfill, "_fetch_batch", fetch)
    monkeypatch.setattr(backfill, "_count_targets", lambda: sum(item["target"] for item in state.values()))

    writes = []

    def conditional_update(sql, params):
        writes.append((sql, params))
        if "SET embedding = %s::vector" in sql:
            vector, model, article_id, expected_hash = params
        else:
            article_id, expected_hash = params
        current = state[article_id]
        if current["hash"] != expected_hash or not current["target"]:
            return False
        current["target"] = "embedding_status = 'failed'" in sql
        return True

    monkeypatch.setattr(backfill, "_conditional_update", conditional_update)
    return state, writes


def test_success_uses_a_embedding_text_and_persists_model_vector(monkeypatch):
    state, writes = setup_candidates(monkeypatch, [article(), article(2, summary="summary")])
    calls = []

    def fake_embed(texts):
        calls.append(texts)
        return [[0.5] * DIM for _ in texts]

    stats = backfill.run_backfill(
        batch_size=2,
        embed_fn=fake_embed,
        model_name_fn=lambda: "text-embedding-3-small",
    )

    assert calls == [["title", "title\nsummary"]]
    assert stats.target_at_start == 2
    assert (stats.succeeded, stats.failed, stats.skipped, stats.remaining) == (2, 0, 0, 0)
    assert len(writes) == 2
    assert all("content_hash = %s" in sql and "embedding_status IN ('pending', 'failed')" in sql for sql, _ in writes)
    assert all(params[1] == "text-embedding-3-small" for _, params in writes)
    assert all(item["target"] is False for item in state.values())


def test_failed_embedding_remains_target_and_succeeds_on_next_run(monkeypatch):
    row = article()
    state, _ = setup_candidates(monkeypatch, [row])
    first = backfill.run_backfill(
        embed_fn=lambda _texts: (_ for _ in ()).throw(embedding.EmbeddingError("fake GMS failure")),
        model_name_fn=lambda: "test-model",
    )
    assert (first.failed, first.succeeded, first.remaining) == (1, 0, 1)
    assert state[1]["target"] is True

    second = backfill.run_backfill(
        embed_fn=lambda texts: [[0.25] * DIM for _ in texts],
        model_name_fn=lambda: "test-model",
    )
    assert (second.failed, second.succeeded, second.remaining) == (0, 1, 0)
    assert state[1]["target"] is False


def test_content_change_during_api_call_is_skipped_and_remains_for_later_run(monkeypatch):
    row = article()
    state, _ = setup_candidates(monkeypatch, [row])

    def embedding_changes_content(_texts):
        state[1]["hash"] = "new-hash"
        return [[0.1] * DIM]

    stats = backfill.run_backfill(
        embed_fn=embedding_changes_content,
        model_name_fn=lambda: "test-model",
    )

    assert (stats.succeeded, stats.failed, stats.skipped, stats.remaining) == (0, 0, 1, 1)
    assert state[1]["hash"] == "new-hash"


def test_concurrently_completed_embedding_is_skipped(monkeypatch):
    row = article()
    state, _ = setup_candidates(monkeypatch, [row])

    def embedding_fills_row(_texts):
        state[1]["target"] = False
        return [[0.1] * DIM]

    stats = backfill.run_backfill(
        embed_fn=embedding_fills_row,
        model_name_fn=lambda: "test-model",
    )

    assert (stats.succeeded, stats.skipped, stats.remaining) == (0, 1, 0)


def test_dry_run_counts_targets_without_embedding_or_writes(monkeypatch):
    setup_candidates(monkeypatch, [article(), article(2)])
    monkeypatch.setattr(
        embedding,
        "default_client",
        lambda: (_ for _ in ()).throw(AssertionError("dry-run must not initialize GMS client")),
    )
    stats = backfill.run_backfill(dry_run=True, limit=1)

    assert (stats.target_at_start, stats.scheduled, stats.remaining) == (2, 1, 2)
    assert (stats.succeeded, stats.failed, stats.skipped) == (0, 0, 0)


def test_invalid_embedding_values_are_left_failed_for_a_later_run(monkeypatch):
    row = article()
    state, _ = setup_candidates(monkeypatch, [row])

    stats = backfill.run_backfill(
        embed_fn=lambda _texts: [[float("nan")] * DIM],
        model_name_fn=lambda: "test-model",
    )

    assert (stats.succeeded, stats.failed, stats.remaining) == (0, 1, 1)
    assert state[1]["target"] is True


def test_wrong_vector_count_is_recorded_as_batch_failure(monkeypatch):
    state, _ = setup_candidates(monkeypatch, [article(), article(2)])

    stats = backfill.run_backfill(
        batch_size=2,
        embed_fn=lambda _texts: [[0.1] * DIM],
        model_name_fn=lambda: "test-model",
    )

    assert (stats.succeeded, stats.failed, stats.remaining) == (0, 2, 2)
    assert all(item["target"] is True for item in state.values())
