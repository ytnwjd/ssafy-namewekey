"""Flink Job 진입점 (담당: 임승화).

news.raw를 계속 수신 -> 파싱·구조 검증 -> flink_state -> enrich -> embedding -> sink.
JSON 파싱 실패나 구조 오류 메시지는 전체 처리를 멈추지 않고 news.dlq로 분리한다.
"""
