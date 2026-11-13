# 스트리밍 입출력 계약

Producer(유수정)와 Flink Job(임승화)이 함께 지키는 약속. 바꿀 때는 먼저 합의하고 이 문서와 `common/message.py`를 같이 수정한다.

## 토픽

| 토픽 | 용도 | 메시지 key |
| --- | --- | --- |
| `news.raw` | 기업 뉴스 | TODO |
| `news.dlq` | 파싱·구조 오류 메시지 | TODO |

## 공통 JSON 스키마

TODO: 필드, 타입, 필수 여부, 예시 메시지

## 가공 함수

TODO: `enrich()` / `embed()` 시그니처와 실패 시 동작

## DB 컬럼

TODO: `category`, `keywords`, `embedding`, `embedding_model`, `embedding_status`

## 실행 환경

TODO: compose 네트워크 이름, 서비스 주소
