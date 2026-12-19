"""기사 한 건의 관련 뉴스를 계산한다."""

import argparse
import json
import re
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from recommendation.recommender import DEFAULT_TOP_N, recommend, validate_top_n

UTC = timezone(timedelta(0))


def parse_as_of(value):
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("expected a UTC timestamp in YYYY-MM-DDTHH:MM:SSZ format")


def parse_top_n(value):
    try:
        return validate_top_n(int(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--article-id", required=True, type=int)
    parser.add_argument("--as-of", required=True, type=parse_as_of)
    parser.add_argument("--top-n", type=parse_top_n, default=DEFAULT_TOP_N)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not -(2**31) <= args.article_id < 2**31:
        parser.error("--article-id must fit PostgreSQL integer")

    result = recommend(args.article_id, args.as_of, args.top_n, dry_run=args.dry_run)
    output = asdict(result)
    output["evaluated_at"] = result.evaluated_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    output["result_count"] = result.result_count
    print(json.dumps(output, default=datetime.isoformat))
    return 2 if result.status == "input_error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
