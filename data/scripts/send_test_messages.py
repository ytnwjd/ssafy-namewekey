"""검증용 테스트 메시지 전송 (담당: 유수정).

정상 메시지, 깨진 JSON, 필수 필드 누락, 시각 형식 오류, 같은 기사 반복, 내용이 바뀐 같은 URL
메시지를 news.raw에 보내 Flink의 DLQ 분리·중복·갱신 처리를 확인한다.

사용 예:
  python -m scripts.send_test_messages
"""
