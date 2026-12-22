"""Bluesky Kafka 데이터를 집계해 Elasticsearch에 저장한다."""

import os

from consumer.bluesky_flink_state import attach_dedup
from consumer.bluesky_skills import (
    attach_skill_filter,
    make_skill_id_extractor,
)
from consumer.bluesky_windows import (
    attach_event_time,
    attach_windows,
)
from consumer.bluesky_window_sink import attach_es_sinks


def load_skill_ids():
    from storage import db

    with db.transaction(db.get_connection()) as cur:
        cur.execute("SELECT slug, id FROM skill")
        mapping = {slug: str(skill_id) for slug, skill_id in cur.fetchall()}

    if not mapping:
        raise ValueError("skill table is empty")

    return mapping


def build_job(
    env,
    slug_to_id,
    bootstrap_servers,
    es_endpoint=None,
    *,
    pg_enabled=True,
    topic="bluesky.raw",
    dlq_topic="bluesky.dlq",
    group_id="flink-bluesky-trends",
):
    env.enable_checkpointing(30_000)

    from consumer.bluesky_kafka_routing import attach_routing

    validated = attach_routing(
        env,
        bootstrap_servers,
        topic=topic,
        dlq_topic=dlq_topic,
        group_id=group_id,
    )
    extract = make_skill_id_extractor(slug_to_id)
    timed = attach_event_time(validated)
    filtered = attach_skill_filter(timed, extract)
    unique = attach_dedup(filtered)
    windows = attach_windows(
        unique,
        timestamps_assigned=True,
    )
    outputs = attach_es_sinks(windows, es_endpoint) if es_endpoint else {}

    if pg_enabled:
        from pyflink.common import Types
        from consumer.bluesky_pg_function import PostgresWindowFunction

        for size, (stream, _) in windows.items():
            stream.map(
                PostgresWindowFunction(),
                output_type=Types.STRING(),
            ).name(f"bluesky-pg-{size}").print()


    for size, stream in outputs.items():
        stream.print(f"bluesky-es-{size}")

    return outputs



def configure_recovery(env):
    """Preserve recovery state after terminal job failures."""
    from pyflink.common.restart_strategy import RestartStrategies
    from pyflink.datastream.checkpoint_config import (
        ExternalizedCheckpointCleanup,
    )

    env.set_restart_strategy(
        RestartStrategies.fixed_delay_restart(12, 15_000)
    )

    checkpoint = env.get_checkpoint_config()

    checkpoint.set_externalized_checkpoint_cleanup(
        ExternalizedCheckpointCleanup.RETAIN_ON_CANCELLATION
    )

    checkpoint.set_tolerable_checkpoint_failure_number(2)


def main():
    from pyflink.datastream import StreamExecutionEnvironment

    bootstrap = os.environ["KAFKA_BOOTSTRAP_SERVERS"]
    endpoint = os.getenv("ELASTICSEARCH_URL", "").strip() or None
    mapping = load_skill_ids()

    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(3)
    configure_recovery(env)

    jar = os.environ.get("FLINK_KAFKA_JAR")
    if jar:
        env.add_jars(jar)

    build_job(
        env,
        mapping,
        bootstrap,
        endpoint,
        pg_enabled=os.getenv("BLUESKY_PG_ENABLED", "true").lower()
        in {"1", "true", "yes", "on"},
        topic=os.getenv("KAFKA_TOPIC_BLUESKY", "bluesky.raw"),
        dlq_topic=os.getenv("KAFKA_TOPIC_BLUESKY_DLQ", "bluesky.dlq"),
        group_id=os.getenv("KAFKA_CONSUMER_GROUP", "flink-bluesky-trends"),
    )
    env.execute("bluesky trends")


if __name__ == "__main__":
    main()
