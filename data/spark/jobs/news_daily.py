"""KST 처리일의 기사를 JDBC로 읽고 Spark에서 집계한 뒤 한 트랜잭션으로 저장한다."""

import argparse
import logging
import os
import unicodedata
from pathlib import Path

import yaml
from pyspark.sql import SparkSession, Window, functions as F

from news_daily_db import connect, input_counts, lock_date, save, utc_iso, window
from skill_matcher import build_alias_pattern

LOG = logging.getLogger(__name__)
CATEGORY_NAMES = {"규제·소송", "투자·M&A", "실적", "채용", "인사·조직", "신사업·기술"}


def keyword_form(value):
    if value is None:
        return None
    display = value.strip()
    return display, unicodedata.normalize("NFC", display).casefold()


def parse_period(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run-date", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    args = parser.parse_args(argv)
    try:
        bounds = window(args.run_date)
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))
    if (args.start, args.end) != tuple(map(utc_iso, bounds)):
        parser.error("--start and --end must be the UTC Z boundaries for the KST --run-date")
    return args.run_date, bounds


def load_categories(path):
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    entries = config.get("categories") if isinstance(config, dict) else None
    if not isinstance(entries, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("name"), str) for item in entries
    ):
        raise ValueError("Expected a list of named batch categories")
    names = tuple(item["name"] for item in entries)
    if len(names) != len(CATEGORY_NAMES) or set(names) != CATEGORY_NAMES or config.get("default") != "기타":
        raise ValueError("Expected the six contract categories and 기타 as the default")
    return (*names, "기타")


def load_skills(path):
    content = Path(path).read_text(encoding="utf-8")
    if not any(line.strip() and not line.lstrip().startswith("#") for line in content.splitlines()):
        LOG.warning("Empty skills dictionary at %s; top_skills will be empty", path)
        return {}
    config = yaml.safe_load(content)
    if not isinstance(config, dict) or not isinstance(config.get("skills"), list):
        raise ValueError("The skill dictionary must provide a skills list")
    skills = {}
    if not config["skills"]:
        LOG.warning("Empty skills dictionary at %s; top_skills will be empty", path)
    for skill in config["skills"]:
        if not isinstance(skill, dict):
            raise ValueError("Expected each skill to be a mapping")
        slug, aliases = skill.get("slug"), skill.get("aliases")
        if (not isinstance(slug, str) or not slug.strip() or slug in skills
                or not isinstance(aliases, list) or not aliases
                or any(not isinstance(alias, str) or not alias.strip() for alias in aliases)):
            raise ValueError("Each skill needs a unique slug and nonempty aliases")
        is_strict = skill.get("is_strict", False)
        if type(is_strict) is not bool:
            raise ValueError(f"Skill {slug!r} is_strict must be a boolean")
        # TODO: 공식명과 안전한 별칭의 대소문자 정책을 분리하고 Go/C의 문맥을 판별한다.
        # TODO: 최장 구간·연속 조사·형태소를 처리하고 실제 뉴스·공고로 정밀도·재현율·F1을 검증한다.
        skills[slug] = build_alias_pattern(slug, aliases, is_strict)
    return skills


def read_articles(spark, bounds):
    start, end = map(utc_iso, bounds)
    # Both timestamp literals are generated from a validated date and fixed timezone.
    query = f"""
        SELECT a.id, a.collected_at, a.title, a.summary, a.category, a.keywords,
               ARRAY(SELECT ac.company_id FROM article_company ac
                     WHERE ac.article_id = a.id) AS company_ids
        FROM news_article a
        WHERE a.collected_at >= TIMESTAMPTZ '{start}'
          AND a.collected_at < TIMESTAMPTZ '{end}'
    """
    return read_jdbc(spark, query)


def read_company_terms(spark):
    return company_keyword_terms(read_jdbc(spark, "SELECT name, aliases FROM company"))


def company_keyword_terms(companies):
    normalize = F.udf(keyword_form, "struct<display:string,key:string>")
    return (
        companies.select(F.explode(F.concat(F.array("name"), F.coalesce("aliases", F.array()))).alias("term"))
        .select(normalize("term").getField("key").alias("company_term"))
        .where(F.col("company_term") != "")
        .distinct()
    )


def read_jdbc(spark, query):
    host, port = os.environ["POSTGRES_HOST"], os.environ["POSTGRES_PORT"]
    database = os.environ["POSTGRES_DB"]
    return (
        spark.read.format("jdbc")
        .option("url", f"jdbc:postgresql://{host}:{port}/{database}?connectTimeout=5")
        .option("driver", "org.postgresql.Driver")
        .option("query", query)
        .option("user", os.environ["POSTGRES_USER"])
        .option("password", os.environ["POSTGRES_PASSWORD"])
        .option("fetchsize", 1000)
        .load()
    )


def aggregate(articles, skills, categories, company_terms):
    normalize = F.udf(keyword_form, "struct<display:string,key:string>")
    def metric(kind, value, position=F.lit(0)):
        return F.struct(
            F.lit(kind).alias("kind"), value.alias("value"),
            position.alias("position"),
        )

    text = F.concat_ws(" ", "title", "summary")
    matched_skills = F.array(*(F.when(text.rlike(pattern), F.lit(slug))
                               for slug, pattern in skills.items())).cast("array<string>")
    category = F.when(F.col("category").isin(*categories), F.col("category")).otherwise("기타")
    metrics = F.concat(
        F.array(metric("category", category)),
        F.transform(F.coalesce("keywords", F.array()), lambda word, pos: metric("keyword", word, pos)),
        F.transform(matched_skills, lambda slug: metric("skill", slug)),
    )
    groups = F.concat(F.array(F.lit(None).cast("int")), F.array_distinct("company_ids"))
    terms = (
        articles.select("id", "collected_at", F.explode(groups).alias("company_id"), metrics.alias("metrics"))
        .select("id", "collected_at", "company_id", F.explode("metrics").alias("metric"))
        .select("id", "collected_at", "company_id", "metric.*")
        .withColumn("form", normalize("value"))
        .withColumn("key", F.when(F.col("kind") == "keyword", F.col("form.key")).otherwise(F.col("value")))
        .where(F.col("key") != "")
        .withColumn("value", F.when(F.col("kind") == "keyword", F.col("form.display")).otherwise(F.col("value")))
    )
    counts = (
        terms.join(F.broadcast(company_terms),
                   (terms.kind == "keyword") & (terms.key == company_terms.company_term), "left_anti")
        .groupBy("company_id", "kind", "key")
        .agg(F.countDistinct("id").alias("count"),
             F.min(F.struct("collected_at", "id", "position", "value")).alias("first"))
        .select("company_id", "kind", "count", F.col("first.value").alias("value"))
    )
    ranking = Window.partitionBy("company_id", "kind").orderBy(F.desc("count"), "value")
    ranked = counts.withColumn("rank", F.row_number().over(ranking)).where(
        (F.col("kind") == "category") | (F.col("rank") <= 10)
    )

    def empty():
        return dict(article_count=0, category_counts=dict.fromkeys(categories, 0),
                    top_keywords=[], top_skills=[])

    results = {None: empty()}
    # Only grouped aggregates cross into the driver. Preserve Spark's ranking in the JSON arrays.
    for row in ranked.orderBy("company_id", "kind", "rank").toLocalIterator():
        result = results.setdefault(row.company_id, empty())
        if row.kind == "category":
            result["article_count"] += row["count"]
            result["category_counts"][row.value] = row["count"]
        elif row.kind == "keyword":
            result["top_keywords"].append(dict(keyword=row.value, count=row["count"]))
        else:
            result["top_skills"].append(dict(slug=row.value, count=row["count"]))
    return results


def main():
    stat_date, bounds = parse_period()
    start, end = map(utc_iso, bounds)
    skills = load_skills(os.environ["NEWS_BATCH_SKILLS_PATH"])
    categories = load_categories(os.environ["NEWS_BATCH_CATEGORIES_PATH"])
    spark = SparkSession.builder.appName("news_stat_daily").getOrCreate()
    try:
        with connect() as conn:
            lock_date(conn, stat_date)
            counts = input_counts(stat_date)
            print(f"stat_date={stat_date} start={start} end={end} input_articles={counts[0]} "
                  f"input_company_pairs={counts[1]} input_companies={counts[2]}", flush=True)
            results = aggregate(read_articles(spark, bounds), skills, categories, read_company_terms(spark))
            save(conn, stat_date, results, counts, categories)
        print(
            f"stat_date={stat_date} input_articles={counts[0]} "
            f"article_count={results[None]['article_count']} output_rows={len(results)}",
            flush=True,
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
