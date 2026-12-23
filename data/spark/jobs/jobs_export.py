"""Stable Wanted export entry point."""

from data.spark.jobs import jobs_export_impl as _implementation

INSERT_JOB = _implementation.INSERT_JOB
INSERT_SKILL = _implementation.INSERT_SKILL
build_params = _implementation.build_params
connect_demo_db = _implementation.connect_demo_db
export_jobs = _implementation.export_jobs
load_jobs = _implementation.load_jobs
main = _implementation.main
parse_args = _implementation.parse_args


if __name__ == "__main__":
    main()
