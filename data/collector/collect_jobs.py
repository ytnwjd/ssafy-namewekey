import json
import os

from datetime import datetime, timezone

from collector.sources import fixture, work24
from storage.hdfs import write_file


def collect_and_save(collected_date=None):
    """채용 공고를 수집하고 HDFS에 저장한다."""

    source = os.environ.get("JOBS_SOURCE", "fixture")

    collected_at = datetime.now(timezone.utc)

    if collected_date is None:
        collected_date = collected_at.date().isoformat()

    if source == "fixture":

        jobs = fixture.collect_jobs()

        root_path = "/test/raw/jobs"
        provider = "work24"
        is_fixture = True

    elif source == "work24":

        jobs = work24.collect_jobs()

        root_path = "/raw/jobs"
        provider = "work24"
        is_fixture = False

    else:
        raise ValueError(
            f"Unsupported jobs source: {source}"
        )

    records = []

    for job in jobs:

        record = {
            "schema_version": 1,
            "source": provider,
            "source_id": job["wantedAuthNo"],
            "is_fixture": is_fixture,
            "collected_at": collected_at.isoformat(),
            "payload": job,
        }

        records.append(
            json.dumps(record, ensure_ascii=False)
        )

    content = "\n".join(records)

    if records:
        content += "\n"

    output_path = (
        f"{root_path}"
        f"/source={provider}"
        f"/collected_date={collected_date}"
        "/jobs.jsonl"
    )

    write_file(output_path, content)

    print(f"SOURCE: {source}")
    print(f"COLLECTED_COUNT: {len(jobs)}")
    print(f"HDFS_PATH: {output_path}")
    print("JOBS_COLLECTION_SUCCESS")

    return {
        "source": source,
        "count": len(jobs),
        "path": output_path,
    }


if __name__ == "__main__":
    collect_and_save()
