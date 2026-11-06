"""기사-기업 매칭.

TODO: config/companies.yaml을 로드해 {name, aliases} 목록을 준비하고,
title + summary 텍스트에 기업명 또는 별칭이 포함되면 companies 리스트에 추가한다.
대소문자 구분 여부, 부분 문자열 오탐(예: "토스"가 다른 단어에 포함되는 경우) 처리 방식은
구현 시 companies.yaml 예시로 검증한다.
"""


def load_companies(path: str = "config/companies.yaml") -> list[dict]:
    raise NotImplementedError


def match_companies(title: str, summary: str | None, companies: list[dict]) -> list[str]:
    raise NotImplementedError
