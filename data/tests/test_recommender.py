import json
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from recommendation import features, recommender, refresh_related_news, run_recommendation

from tests.test_recommendation_features import AS_OF, FIXTURE, cosine


def row(article, similarity=None, usable=False):
    return (
        article.id, article.title, article.summary or None, article.category,
        list(article.keywords),
        article.published_at, article.collected_at, list(article.company_ids), similarity, usable,
    )


@pytest.fixture
def fixture_rows(monkeypatch):
    skills = {article.title: article.skill_slugs for article, _ in FIXTURE.values()}
    monkeypatch.setattr(
        features,
        "extract_skills",
        lambda text, _: skills.get(text.strip(), frozenset()),
        raising=False,
    )
    base, vector = FIXTURE[1]
    return [
        row(base, usable=True),
        *(row(article, cosine(vector, embedding))
          for i, (article, embedding) in FIXTURE.items() if i in {2, 3, 4, 5, 8, 9}),
    ]


def test_contract_results_top_n_and_dry_run(monkeypatch, capsys, fixture_rows):
    conn = MagicMock()
    cur = conn.cursor.return_value
    cur.fetchall.return_value = fixture_rows + [fixture_rows[1]]
    monkeypatch.setattr(recommender, "get_connection", lambda: conn)
    monkeypatch.setattr(recommender, "load_skill_patterns", dict)

    result = recommender.recommend(1, AS_OF, dry_run=True)
    assert (result.status, result.candidate_count) == ("ok", 6)
    assert result.excluded_counts == {"same_title": 1, "low_similarity": 1}
    assert [(r.related_article_id, r.score.total) for r in result.recommendations] == [
        (2, 0.8762), (3, 0.6302), (4, 0.4638), (9, 0.4181),
    ]
    assert cur.execute.call_count == 2
    assert cur.execute.call_args_list[0].args == ("SET TRANSACTION READ ONLY",)
    assert cur.execute.call_args_list[1].args[0] == recommender._READ_SQL
    cur.executemany.assert_not_called()

    assert run_recommendation.main([
        "--article-id", "1", "--as-of", "2026-12-04T00:00:00Z", "--top-n", "1", "--dry-run",
    ]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["result_count"] == 1
    assert output["recommendations"][0]["rank"] == 1
    assert set(output["recommendations"][0]["score"]) == set(features.WEIGHTS) | {"total"}


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), None])
def test_undefined_similarity(value, fixture_rows):
    candidate = (*fixture_rows[1][:8], value, False)
    result = recommender._calculate([fixture_rows[0], candidate], 1, AS_OF, 5, {})
    assert result.status == "empty"
    assert result.excluded_counts == {"low_similarity": 1}


@pytest.mark.parametrize("rows, error", [
    ([], "article_not_found"),
    ([row(FIXTURE[1][0])], "embedding_missing"),
    ([row(FIXTURE[6][0], usable=True)], "future_article"),
    ([row(FIXTURE[10][0], usable=True)], "future_article"),
])
def test_input_errors(rows, error):
    result = recommender._calculate(rows, rows[0][0] if rows else 999, AS_OF, 5, {})
    assert (result.status, result.error_message, result.result_count) == ("input_error", error, 0)


@pytest.mark.parametrize("semantic,total,reason", [
    (0.2999, 0.25, "low_similarity"),
    (0.30, 0.2499, "low_score"),
    (0.30, 0.25, None),
])
def test_threshold_boundaries(monkeypatch, fixture_rows, semantic, total, reason):
    score = features.ScoreBreakdown(semantic, 0, 0, 0, 0, 0, 0, 0, total)
    monkeypatch.setattr(features, "score", lambda *_: score)
    result = recommender._calculate(fixture_rows[:2], 1, AS_OF, 5, {})
    assert result.excluded_counts == ({reason: 1} if reason else {})
    assert result.result_count == (0 if reason else 1)


def test_scoring_tie_breaks_at_top_n(fixture_rows):
    base, candidate = fixture_rows[:2]
    tied = (42, *candidate[1:])
    result = recommender._calculate([base, tied, candidate], 1, AS_OF, 1, {})
    assert [r.related_article_id for r in result.recommendations] == [2]


@pytest.mark.parametrize("value", ["2026-12-04", "2026-12-04T00:00:00", "2026-12-04T00:00:00+00:00",
                                   "2026-02-30T00:00:00Z"])
def test_invalid_as_of(value):
    with pytest.raises(SystemExit) as error:
        run_recommendation.main(["--article-id", "1", "--as-of", value])
    assert error.value.code == 2


@pytest.mark.parametrize("value", ["0", "-1", "32768", "1.5"])
def test_invalid_top_n(value):
    with pytest.raises(SystemExit) as error:
        run_recommendation.main([
            "--article-id", "1", "--as-of", "2026-12-04T00:00:00Z", "--top-n", value,
        ])
    assert error.value.code == 2


def test_refresh_continues_after_article_failure(monkeypatch, caplog):
    conn = MagicMock()
    cur = conn.cursor.return_value
    cur.fetchall.return_value = [(1,), (2,), (3,), (4,)]
    monkeypatch.setattr(refresh_related_news, "get_connection", lambda: conn)
    monkeypatch.setattr(refresh_related_news, "load_skill_patterns", dict)
    attempted = []

    def recommend(article_id, *_args, **_kwargs):
        attempted.append(article_id)
        if article_id == 2:
            raise RuntimeError("forced failure")
        result = recommender.RunResult(article_id, AS_OF, AS_OF, "ok", 0, {}, ())
        return replace(result, status={1: "ok", 3: "empty", 4: "input_error"}[article_id])

    monkeypatch.setattr(refresh_related_news, "recommend", recommend)
    with caplog.at_level("INFO"):
        assert refresh_related_news.main(["--as-of", "2026-12-04T00:00:00Z"]) == 1
    assert attempted == [1, 2, 3, 4]
    assert cur.execute.call_args.args[1] == (AS_OF - timedelta(days=7), AS_OF)
    assert "targets=4 ok=1 empty=1 input_error=1 failed=1" in caplog.text
    monkeypatch.setattr(refresh_related_news, "refresh", lambda *_: Counter(input_error=1))
    assert refresh_related_news.main(["--as-of", "2026-12-04T00:00:00Z"]) == 0


def test_storage_error_rolls_back(monkeypatch, fixture_rows):
    conn = MagicMock()
    cur = conn.cursor.return_value
    cur.fetchall.return_value = fixture_rows
    cur.executemany.side_effect = RuntimeError("forced result insert failure")
    monkeypatch.setattr(recommender, "get_connection", lambda: conn)
    monkeypatch.setattr(recommender, "load_skill_patterns", dict)
    with pytest.raises(RuntimeError, match="forced result insert failure"):
        recommender.recommend(1, AS_OF)
    conn.commit.assert_not_called()
    conn.rollback.assert_called_once()
    conn.close.assert_called_once()
