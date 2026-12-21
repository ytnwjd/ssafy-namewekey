"""Train from independently labelled, split JSONL. Output a new local model directory."""
import argparse
import json
from pathlib import Path

ROLES = ["backend", "frontend", "mobile", "data", "ai", "devops"]


def read_rows(path):
    seen, groups = set(), {}
    splits = {key: [] for key in ("train", "validation", "test")}
    with open(path, encoding="utf-8-sig") as source:
        for line in source:
            row = json.loads(line)
            key, group, split = row["id"], row["group"], row["split"]
            if not key or key in seen or not group or groups.setdefault(group, split) != split:
                raise ValueError(f"Duplicate ID or cross-split group: {key}")
            seen.add(key)
            tokens = row["tokens"]
            if not isinstance(tokens, list) or not tokens or not all(
                isinstance(t, str) and t.strip() == t and t for t in tokens
            ):
                raise ValueError(f"Invalid skills: {key}")
            splits[split].append((sorted(set(tokens)), float(ROLES.index(row["role"]))))
    for split, rows in splits.items():
        if len({label for _, label in rows}) != len(ROLES):
            raise ValueError(f"All six classes required in {split}")
    return splits


def metrics(pairs):
    matrix = [[0] * len(ROLES) for _ in ROLES]
    for label, prediction in pairs:
        matrix[label][prediction] += 1
    scores = {}
    for i, role in enumerate(ROLES):
        denom = sum(matrix[i]) + sum(row[i] for row in matrix)
        scores[role] = 2 * matrix[i][i] / denom if denom else 0
    return dict(count=len(pairs), confusion=matrix, f1=scores,
                macro_f1=sum(scores.values()) / len(scores),
                accuracy=sum(a == b for a, b in pairs) / len(pairs))


def main():
    from pyspark.ml import Pipeline
    from pyspark.ml.classification import NaiveBayes
    from pyspark.ml.feature import CountVectorizer
    from pyspark.sql import SparkSession

    parser = argparse.ArgumentParser()
    for name in ("input", "output", "source", "version"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    splits = read_rows(args.input)
    target = Path(args.output).resolve()
    if target.exists():
        raise FileExistsError(target)
    spark = SparkSession.builder.appName("wekey-roles").getOrCreate()
    try:
        frames = {s: spark.createDataFrame(rows, ["tokens", "label"]) for s, rows in splits.items()}
        pipeline = Pipeline(stages=[
            CountVectorizer(inputCol="tokens", outputCol="features", binary=True),
            NaiveBayes(modelType="multinomial", smoothing=1.0),
        ]).fit(frames["train"])
        vectorizer, nb = pipeline.stages
        report = dict(source=args.source, version=args.version, roles=ROLES,
                      train_count=len(splits["train"]))
        for split in ("validation", "test"):
            rows = pipeline.transform(frames[split]).select("label", "prediction", "features")
            pairs = [(int(r.label), int(r.prediction) if r.features.numNonzeros() else -1)
                     for r in rows.collect()]
            if any(pred < 0 for _, pred in pairs):
                raise ValueError(f"Unknown-only skill sets in {split}, review vocabulary coverage")
            report[split] = metrics(pairs)
        pipeline.save(target.as_uri())
        params = dict(version=args.version, uid=pipeline.uid, roles=ROLES,
                      vocabulary=vectorizer.vocabulary, pi=nb.pi.toArray().tolist(),
                      theta=nb.theta.toArray().tolist())
        for name, obj in (("role_model", params), ("metrics", report)):
            (target / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False,
                                                           allow_nan=False), encoding="utf8")
        print(json.dumps(report, ensure_ascii=False))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
