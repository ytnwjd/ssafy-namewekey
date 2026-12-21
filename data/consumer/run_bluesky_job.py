"""Bluesky Kafka 데이터를 집계해 Elasticsearch에 저장한다."""

import os

from consumer.bluesky_job_validation import validate_raw
from consumer.bluesky_flink_state import attach_dedup
from consumer.bluesky_skills import make_skill_id_extractor
from consumer.bluesky_windows import attach_windows
from consumer.bluesky_window_sink import attach_es_sinks


def load_skill_ids():
    from storage import db

    with db.transaction(db.get_connection()) as cur:
        cur.execute("SELECT slug, id FROM skill")
        mapping = {slug: str(skill_id) for slug, skill_id in cur.fetchall()}

    if not mapping:
        raise ValueError("skill table is empty")

    return mapping


def build_job(env, slug_to_id, bootstrap_servers, es_endpoint, *, pg_enabled=False):
    from pyflink.common import Types, WatermarkStrategy
    from pyflink.common.serialization import SimpleStringSchema
    from pyflink.datastream.connectors.kafka import (
        KafkaOffsetResetStrategy,
        KafkaOffsetsInitializer,
        KafkaSource,
    )

    env.enable_checkpointing(30_000)

    from consumer.bluesky_kafka_routing import attach_routing

    validated = attach_routing(env, bootstrap_servers)
    unique = attach_dedup(validated)
    extract = make_skill_id_extractor(slug_to_id)
    windows = attach_windows(unique, extract)
    outputs = attach_es_sinks(windows, es_endpoint)

    if pg_enabled:
        from pyflink.common import Types
        from consumer.bluesky_pg_sink import PostgresWindowWriter

        for size, (stream, _) in windows.items():
            stream.map(
                PostgresWindowWriter(),
                output_type=Types.STRING(),
            ).name(f"bluesky-pg-{size}").print()


    for size, stream in outputs.items():
        stream.print(f"bluesky-es-{size}")

    return outputs


def main():
    from pyflink.datastream import StreamExecutionEnvironment

    bootstrap = os.environ["KAFKA_BOOTSTRAP_SERVERS"]
    endpoint = os.environ["ELASTICSEARCH_URL"]
    mapping = load_skill_ids()

    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(3)

    jar = os.environ.get("FLINK_KAFKA_JAR")
    if jar:
        env.add_jars(jar)

    build_job(env, mapping, bootstrap, endpoint, pg_enabled=True)
    env.execute("bluesky trends")


if __name__ == "__main__":
    main()
