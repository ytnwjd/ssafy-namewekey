"""collector/clean.py 순수 함수 테스트.

구현 완료 후 채운다. 현재는 함수 시그니처만 확정된 상태(NotImplementedError).
"""

import pytest

from collector.clean import normalize_url, parse_datetime, strip_html, validate


@pytest.mark.skip(reason="clean.py 구현 전 — 스켈레톤 단계")
def test_strip_html_removes_tags_and_entities():
    pass


@pytest.mark.skip(reason="clean.py 구현 전 — 스켈레톤 단계")
def test_parse_datetime_assumes_kst_when_missing_tz():
    pass


@pytest.mark.skip(reason="clean.py 구현 전 — 스켈레톤 단계")
def test_normalize_url_strips_utm_params():
    pass


@pytest.mark.skip(reason="clean.py 구현 전 — 스켈레톤 단계")
def test_validate_requires_url_and_title():
    pass
