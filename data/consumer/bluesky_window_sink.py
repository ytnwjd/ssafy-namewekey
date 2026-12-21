"""Flink 윈도우 집계 결과를 Elasticsearch에 저장한다."""

from consumer.bluesky_es_sink import persist_count


def persist_window(row, endpoint):
    skill_id, window_size, window_start, count, _ = row

    return persist_count(
        endpoint,
        skill_id,
        window_size,
        window_start,
        count,
    )


class ElasticsearchWindowWriter:
    def __init__(self, endpoint):
        self.endpoint = endpoint

    def __call__(self, row):
        status = persist_window(row, self.endpoint)

        return (
            f"{row[0]}:{row[1]}:{row[2]} "
            f"count={row[3]} status={status}"
        )


def attach_es_sinks(windows, endpoint):
    from pyflink.common import Types

    return {
        size: stream.map(
            ElasticsearchWindowWriter(endpoint),
            output_type=Types.STRING(),
        ).name(f"bluesky-es-{size}")
        for size, (stream, _) in windows.items()
    }
