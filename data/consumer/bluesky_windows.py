"""Bluesky 기술별 이벤트 시간 윈도우 집계."""

import json
import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

from consumer.bluesky_trends import (
    event_time_ms,
    post_contributions,
)


def contribution_rows(raw, extract_skill_ids):
    message = json.loads(raw)
    timestamp = event_time_ms(
        message["occurred_at"]
    )

    for row in post_contributions(message, extract_skill_ids):
        yield (
            row["skill_id"],
            row["window_size"],
            row["window_start_ms"],
            row["count"],
            timestamp,
        )


def enriched_contribution_rows(post):
    """사전 추출된 기술 ID를 사용하여 윈도우 기여 데이터를 생성한다."""
    raw, skill_ids = post
    yield from contribution_rows(
        raw,
        lambda _: skill_ids,
    )


def sum_rows(left, right):
    return (
        left[0],
        left[1],
        left[2],
        left[3] + right[3],
        max(left[4], right[4]),
    )


def has_safe_event_time(raw):
    """Prevent future Kafka timestamps from advancing watermarks."""
    message = json.loads(raw)
    timestamp = event_time_ms(message["occurred_at"])
    produced = event_time_ms(message["produced_at"])

    now = datetime.now(timezone.utc)
    upper = event_time_ms(
        (now + timedelta(seconds=60)).isoformat()
    )

    if timestamp > upper or timestamp > produced + 60_000:
        logger.warning("Rejected future Bluesky event timestamp")
        return False

    return True


def attach_event_time(validated_posts):
    """Assign event time before skill filtering and deduplication."""
    from pyflink.common import Duration, WatermarkStrategy
    from pyflink.common.watermark_strategy import TimestampAssigner

    class MessageTimestampAssigner(TimestampAssigner):
        def extract_timestamp(self, value, record_timestamp):
            message = json.loads(value)
            return event_time_ms(message["occurred_at"])

    return validated_posts.filter(
        has_safe_event_time
    ).name(
        "bluesky-event-time-validation"
    ).assign_timestamps_and_watermarks(
        WatermarkStrategy
        .for_bounded_out_of_orderness(Duration.of_seconds(30))
        .with_idleness(Duration.of_seconds(60))
        .with_timestamp_assigner(MessageTimestampAssigner())
    )


def attach_windows(unique_posts, *, timestamps_assigned=False):
    from pyflink.common import Duration, Time, Types, WatermarkStrategy
    from pyflink.common.watermark_strategy import TimestampAssigner
    from pyflink.datastream import OutputTag
    from pyflink.datastream.window import TumblingEventTimeWindows

    row_type = Types.TUPLE([
        Types.STRING(),
        Types.STRING(),
        Types.LONG(),
        Types.LONG(),
        Types.LONG(),
    ])

    class PostTimestampAssigner(TimestampAssigner):
        def extract_timestamp(self, value, record_timestamp):
            return int(value[4])

    def expand(raw):
        yield from enriched_contribution_rows(raw)

    rows = unique_posts.flat_map(
        expand,
        output_type=row_type,
    )

    # Restore event timestamps at the window boundary.
    # PyFlink 1.19.3: configure idleness before the Python assigner.
    timed = (
        rows.assign_timestamps_and_watermarks(
            WatermarkStrategy
            .for_bounded_out_of_orderness(Duration.of_seconds(30))
            .with_idleness(Duration.of_seconds(60))
            .with_timestamp_assigner(PostTimestampAssigner())
        )
    )

    results = {}

    for size, minutes in (("1m", 1), ("1h", 60), ("24h", 1440)):
        selected = timed.filter(
            lambda row, expected=size: row[1] == expected
        )

        # Java에 전달된 타입 객체를 재사용하지 않는다.
        late_tag = OutputTag(
            f"bluesky-late-{size}",
            Types.TUPLE([
                Types.STRING(),
                Types.STRING(),
                Types.LONG(),
                Types.LONG(),
                Types.LONG(),
            ]),
        )

        aggregated = (
            selected
            .key_by(
                lambda row: row[0],
                key_type=Types.STRING(),
            )
            .window(
                TumblingEventTimeWindows.of(Time.minutes(minutes))
            )
            .allowed_lateness(600_000)
            .side_output_late_data(late_tag)
            .reduce(sum_rows)
        )

        results[size] = (
            aggregated,
            aggregated.get_side_output(late_tag),
        )

    return results
