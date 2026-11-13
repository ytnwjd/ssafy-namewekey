"""Producer 실행 진입점 (담당: 유수정).

수집원마다 collector.collect.collect() 결과를 공통 JSON으로 바꿔 news.raw 토픽에 전송한다.

사용 예:
  python -m producer.main --once
  python -m producer.main --interval 600
"""
