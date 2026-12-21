import json
import sys
from types import SimpleNamespace

import pytest

from data.spark.jobs.train_roles import ROLES, main, metrics, read_rows


def test_metrics():
    report = metrics([(0, 0), (0, 1), (1, 1)])
    assert report["accuracy"] == pytest.approx(2 / 3)
    assert report["macro_f1"] == pytest.approx(2 / 9)


def test_leakage(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text("\n".join(json.dumps(dict(id=s, group="shared", tokens=["go"],
                                              role="backend", split=s))
                              for s in ("train", "test")))
    with pytest.raises(ValueError, match="cross-split"):
        read_rows(path)


def test_spark_round_trip(tmp_path, monkeypatch):
    pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession
    from data.spark.jobs.jobs_predict import predict_jobs
    from backend.apps.profiles.role_ranking import rank_roles

    path = tmp_path / "fixture.jsonl"
    model = tmp_path / "model"
    with path.open("w") as out:
        for split in ("train", "validation", "test"):
            for role in ROLES:
                key = split + role
                print(json.dumps(dict(id=key, group=key, role=role, split=split,
                                      tokens=[role + "_token"])), file=out)
    monkeypatch.setattr(sys, "argv", ["train", "--input", str(path), "--output", str(model),
                                      "--version", "test", "--source", "fixture-only"])
    main()
    spark = SparkSession.builder.getOrCreate()
    try:
        jobs = spark.createDataFrame(
            [([r + "_token"], []) for r in ROLES] + [(["unknown"], []), ([], [])],
            "required_skill_candidates array<string>,preferred_skill_candidates array<string>",
        )
        args = SimpleNamespace(model=model.as_uri(), model_version="test")
        meta = json.loads((model / "role_model.json").read_text())
        rows = predict_jobs(spark, jobs, args).collect()
        assert len(rows) == 8
        for row in rows:
            ranking = rank_roles(meta, row.tokens)
            expected = row.tokens[0].split("_")[0] if ranking else None
            assert row.predicted_role == expected
            assert not row.service_import_approved
            if expected:
                assert ranking[0] == expected
            else:
                assert row.prediction_status == "insufficient_features"
        assert {row.predicted_role for row in rows} == set(ROLES) | {None}
    finally:
        spark.stop()


def test_match_score_boundaries():
    pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession
    from data.spark.jobs.jobs_match_daily import calculate_scores

    spark = SparkSession.builder.config("spark.sql.shuffle.partitions", "2").getOrCreate()
    try:
        df = spark.createDataFrame
        rows = calculate_scores(
            df([(1,), (2,), (3,)], "user_id long"),
            df([(10, ["data"]), (11, [])], "job_posting_id long, job_roles array<string>"),
            df([(10, "sql", True), (10, "spark", False)],
               "job_posting_id long, skill_slug string, is_required boolean"),
            df([(1, "sql", 2), (1, "spark", 2), (2, "sql", 1)],
               "user_id long, skill_slug string, level int"),
            df([(1, "data")], "user_id long, role_slug string"),
        ).collect()
        scores = {(r.user_id, r.job_posting_id): r for r in rows}
        assert len(rows) == len(scores) == 6
        assert scores[1, 10].score == 100
        assert scores[2, 10].score == 27
        assert scores[2, 10].missing_skill_slugs == ["spark"]
        assert scores[3, 10].score == 0
        assert all(scores[i, 11].score == 0 for i in (1, 2, 3))
        from backend.apps.jobs.scoring import score_posting

        for uid, levels in ((1, {"sql": 2, "spark": 2}), (2, {"sql": 1}), (3, {})):
            for jid in (10, 11):
                expected = score_posting(
                    [("sql", True), ("spark", False)] if jid == 10 else [],
                    ["data"] if jid == 10 else [], levels, {"data"} if uid == 1 else set(),
                )
                for field, value in expected.items():
                    actual = scores[uid, jid][field]
                    assert (sorted(actual) if isinstance(actual, list) else actual) == value
    finally:
        spark.stop()
