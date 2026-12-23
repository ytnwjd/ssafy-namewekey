"""Stable Wanted processing entry point."""

from data.spark.jobs import jobs_process_impl as _implementation

RESULT_SCHEMA = _implementation.RESULT_SCHEMA
build_output_path = _implementation.build_output_path
inspect_jobs = _implementation.inspect_jobs
normalize_job = _implementation.normalize_job
read_jobs = _implementation.read_jobs
save_jobs = _implementation.save_jobs
transform_jobs = _implementation.transform_jobs


def parse_args():
    return _implementation.parse_args()


def main():
    return _implementation.main()


if __name__ == "__main__":
    main()
