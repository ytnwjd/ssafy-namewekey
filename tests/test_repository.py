"""storage/repository.py 테스트 (테스트 DB 필요).

구현 완료 후 채운다. 현재는 시나리오만 명시된 스켈레톤 상태.
"""

import pytest


@pytest.mark.skip(reason="repository.py 구현 전 — 스켈레톤 단계")
def test_save_twice_is_idempotent():
    """같은 데이터 두 번 저장 시 두 번째는 inserted=0, unchanged=N."""


@pytest.mark.skip(reason="repository.py 구현 전 — 스켈레톤 단계")
def test_save_with_changed_title_updates_row():
    """제목을 바꿔 재저장하면 updated=1."""


@pytest.mark.skip(reason="repository.py 구현 전 — 스켈레톤 단계")
def test_save_skips_invalid_items_but_keeps_rest():
    """필수 값 누락 항목이 섞여도 나머지는 저장된다."""
