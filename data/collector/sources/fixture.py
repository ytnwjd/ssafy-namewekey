from pathlib import Path

from collector.sources.work24 import parse_jobs


DATA_ROOT = Path(__file__).resolve().parents[2]

FIXTURE_PATH = (
    DATA_ROOT
    / "tests"
    / "fixtures"
    / "jobs"
    / "work24_list.xml"
)


def collect_jobs():
    """테스트용 채용 공고를 수집한다."""

    xml_data = FIXTURE_PATH.read_bytes()

    return parse_jobs(xml_data)
