"""Emit B-06 phase payloads as base64-encoded newline-delimited Kafka values.

This keeps the test-message builder independent from confluent-kafka and lets
PowerShell pipe ASCII safely into the isolated Kafka console producer.
"""

import argparse
import base64
import sys

from scripts.send_test_messages import build_b06_cases


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", required=True, choices=(
        "baseline", "company-add", "similarity-candidates", "content-update", "db-recovery"
    ))
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    payloads = [case.value for case in build_b06_cases(args.run_id, args.phase)]
    sys.stdout.write(base64.b64encode(b"\n".join(payloads)).decode("ascii") + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
