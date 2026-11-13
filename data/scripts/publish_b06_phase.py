"""Publish one B-06 test phase as raw bytes through the isolated Kafka CLI."""

import argparse
import subprocess

from scripts.send_test_messages import build_b06_cases


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", required=True, choices=(
        "baseline", "company-add", "similarity-candidates", "content-update", "db-recovery"
    ))
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    payload = b"\n".join(case.value for case in build_b06_cases(args.run_id, args.phase)) + b"\n"
    command = [
        "docker", "compose", "-p", "news-b06-verify",
        "-f", "docker-compose.yml", "-f", "docker-compose-kafka.yml",
        "-f", "docker-compose-flink.yml", "-f", "docker-compose-verify.yml",
        "exec", "-T", "kafka", "kafka-console-producer",
        "--bootstrap-server", "kafka:29092", "--topic", "news.raw",
    ]
    result = subprocess.run(command, input=payload, check=False)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
