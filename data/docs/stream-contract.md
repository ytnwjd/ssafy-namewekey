# 스트리밍 입출력 계약

Producer(유수정)와 Flink Job(임승화)이 함께 지키는 약속. 바꿀 때는 먼저 합의하고 이 문서와 `common/message.py`를 같이 수정한다.

확정일: 2026-11-13 · `schema_version: 1`

## 처리 흐름

```txt
collector.collect()  ──(정제 완료 Article)──▶  producer  ──▶  news.raw
                                                                  │
                                         Flink Job ◀──────────────┘
                                           │ parse_message()  ── 실패 ──▶ news.dlq
                                           │ flink_state (URL별 상태: 내용이 같으면 건너뜀)
                                           │ enrich()   카테고리·키워드
                                           │ embed()    임베딩 (실패 시 embedding_status='failed')
                                           ▼
                                      PostgreSQL (storage upsert 재사용 + 가공 컬럼)
```

- **정제는 Producer 쪽(collector)이 끝낸 상태로 보낸다.** HTML 제거, URL 정규화, 기업 매칭이 끝난 값이다. Flink는 다시 정제하지 않고 **검증만** 한다.
- 메시지 생성·검증 코드는 `common/message.py` 하나만 쓴다. 양쪽이 같은 함수를 쓰므로 형식이 어긋나지 않는다.

## 토픽

| 토픽 | 용도 | 메시지 key | 파티션 |
| --- | --- | --- | --- |
| `news.raw` | 기업 뉴스 | `article_id` | 1 |
| `news.dlq` | 파싱·구조 오류 메시지 | 원본 메시지의 key 그대로 (없으면 null) | 1 |

- 토픽 이름은 `.env`의 `KAFKA_TOPIC_NEWS`, `KAFKA_TOPIC_DLQ`로 바꿀 수 있다.
- key를 `article_id`로 두어, 파티션을 늘려도 같은 기사는 같은 파티션(같은 순서)으로 처리된다.

## `news.raw` 메시지

value는 UTF-8 JSON 객체 (`common.message.dumps()`, 한글은 이스케이프하지 않음).

| 필드 | 타입 | 필수 | 규칙 |
| --- | --- | --- | --- |
| `schema_version` | int | ✅ | `1` |
| `article_id` | string | ✅ | 정규화 URL의 SHA-256 hex (소문자 64자). `sha256(url)`과 일치해야 함 |
| `url` | string | ✅ | 정규화된 원문 URL, `http://` 또는 `https://` |
| `source` | string | ✅ | `naver_news` 또는 `rss_*` |
| `title` | string | ✅ | HTML 제거 완료. 빈 문자열·공백만 있는 문자열 불가 |
| `summary` | string \| null | | HTML 제거 완료. 없으면 `null` (필드 자체가 없어도 null로 취급) |
| `publisher` | string \| null | | 언론사. 없으면 `null` |
| `published_at` | string | ✅ | UTC, `2026-11-13T01:26:48Z` 형식 (초 단위, 끝에 `Z`). 원문에 없으면 Producer가 `collected_at`으로 대체 |
| `collected_at` | string | ✅ | UTC, 같은 형식 |
| `companies` | string[] | ✅ | 관심 기업 공식명 (`company.name`). 빈 배열 허용 |

- 계약에 없는 필드가 더 들어 있으면 **무시**한다(오류 아님). 이후 버전에서 필드를 추가해도 기존 Job이 멈추지 않게 하기 위해서다. 필드 의미를 바꾸거나 삭제할 때는 `schema_version`을 올린다.
- `summary`가 `null`인 메시지도 정상이다(요약이 없는 피드가 있음). 이때 임베딩 입력은 제목만 쓴다.
- `content_hash`는 메시지에 넣지 않는다. Flink 상태 비교와 DB 저장 모두 `storage.repository._content_hash(title, summary)`로 계산한다.

예시:

```json
{
  "schema_version": 1,
  "article_id": "4afc6922b3dea0131500dc85bab2ec5202f354ac9900f10a2db59c67123422df",
  "url": "https://www.etnews.com/20261113000084",
  "source": "rss_etnews",
  "title": "삼성전자, AI 반도체 투자 확대",
  "summary": "삼성전자가 투자를 늘린다.",
  "publisher": "전자신문",
  "published_at": "2026-11-13T01:26:48Z",
  "collected_at": "2026-11-13T02:00:03Z",
  "companies": ["삼성전자"]
}
```

## 검증과 DLQ

Flink는 `common.message.parse_message(raw)`로 읽는다.

| 상황 | 예외 | 처리 |
| --- | --- | --- |
| JSON 파싱 실패 (UTF-8 아님 포함) | `MessageParseError` | `news.dlq`, `error_type: "parse"` |
| JSON 객체가 아님 / 필수 필드 누락 / 타입·형식 오류 / `schema_version` 불일치 / `article_id`가 URL 해시와 다름 | `MessageSchemaError` | `news.dlq`, `error_type: "schema"` |
| 정상 | — | 다음 단계로 전달 |

- 한 메시지의 문제는 한 번에 모아서 `error`에 `;`로 이어 적는다.
- DLQ로 보낸 뒤에도 Job은 멈추지 않고 다음 메시지를 처리한다.

DLQ 메시지 (`common.message.dlq_message()`로 만든다):

```json
{
  "error_type": "parse",
  "error": "Expecting ',' delimiter: line 1 column 42 (char 41)",
  "raw": "원본 메시지 문자열 그대로",
  "source_topic": "news.raw",
  "partition": 0,
  "offset": 1532,
  "failed_at": "2026-11-13T02:00:05Z"
}
```

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `error_type` | string | `parse` 또는 `schema` |
| `error` | string | 오류 내용 |
| `raw` | string \| null | 원본 value. UTF-8이 아니면 깨진 문자를 대체 문자로 바꿔 남김 |
| `source_topic` | string | 원본 토픽 |
| `partition`, `offset` | int \| null | 원본 위치 |
| `failed_at` | string | UTC, 메시지 시각과 같은 형식 |

## `common/message.py` 함수

| 함수 | 사용 측 | 설명 |
| --- | --- | --- |
| `to_message(article)` | Producer | `Article` → 메시지 dict. 결과가 계약을 어기면 `MessageSchemaError` |
| `dumps(message)` | Producer | 메시지 dict → Kafka value bytes |
| `make_article_id(url)` | Producer | 메시지 key |
| `parse_message(raw)` | Flink | bytes/str → 검증된 dict |
| `validate_message(message)` | Flink | dict 검증만 |
| `from_message(message)` | Flink | 검증된 dict → `Article` (storage 저장 로직 재사용) |
| `dlq_message(raw, error, source_topic, partition, offset)` | Flink | DLQ 메시지 dict |
| `format_time(dt)` / `parse_time(s)` | 양쪽 | 시각 ↔ `2026-11-13T01:26:48Z` |

## 가공 함수 

```python
# consumer/enrich.py — 예외를 던지지 않는다. 실패하면 기본값
def enrich(title: str, summary: str | None, companies: list[str]) -> EnrichResult
#   EnrichResult(category: str, keywords: list[str])
#   기본값: category="기타", keywords=[]
#   카테고리: 채용, 실적, 투자·M&A, 신사업·기술, 규제·소송, 인사·조직, 기타 (config/categories.yaml)

# consumer/embedding.py — 실패하면 예외. 가짜 벡터를 반환하지 않는다
def embedding_text(title: str, summary: str | None) -> str
#   제목 + 요약, 요약이 없으면 제목만
def embed(texts: list[str]) -> list[list[float]]
#   len(결과) == len(texts), 각 벡터 EMBEDDING_DIM(1536)차원
#   timeout, 최대 3회 재시도 후에도 실패하면 EmbeddingError
def model_name() -> str
#   embedding_model 컬럼에 저장할 모델명
```

Flink Job에서 쓰는 예:

```python
from consumer.enrich import enrich
from consumer.embedding import EmbeddingError, embed, embedding_text, model_name

result = enrich(msg["title"], msg["summary"], msg["companies"])   # 항상 성공
try:
    [vector] = embed([embedding_text(msg["title"], msg["summary"])])
    embedding_status, embedding_model = "done", model_name()
except EmbeddingError:
    vector, embedding_status, embedding_model = None, "failed", None  # backfill 대상
```

- 모델: GMS `text-embedding-3-small`, 1536차원 (`.env`의 `EMBEDDING_MODEL`, `EMBEDDING_DIM`).
- 엔드포인트: `POST {GMS_BASE_URL}/embeddings`, 기본 `GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1`, 헤더 `Authorization: Bearer {GMS_API_KEY}`.
- 재시도 기준: timeout·연결 오류·429·5xx만 1초·2초 대기 후 최대 3회. 400·401·403처럼 요청 자체가 잘못된 경우는 바로 `EmbeddingError`.
- 카테고리·키워드(`enrich`)는 규칙 기반이라 같은 입력이면 결과가 같으므로 재시도하지 않는다. 실패하면 기본값으로 저장한다.
- 호출 단위: 처음에는 Flink에서 기사 1건씩 `embed([text])`로 호출하고, 흐름이 확인되면 여러 건을 모아 배치 호출로 바꾼다. 함수는 처음부터 리스트를 받는다.
- `EmbeddingError`가 나면 기사는 저장하되 `embedding_status='failed'`로 기록하고 `consumer/backfill.py`로 다시 처리한다.

## DB 컬럼 (`news_article`에 추가)

| 컬럼 | 타입 | 기본값 | 의미 |
| --- | --- | --- | --- |
| `category` | `TEXT NOT NULL` | `'기타'` | 카테고리 |
| `keywords` | `TEXT[] NOT NULL` | `'{}'` | 키워드 |
| `embedding` | `vector(1536)` | `NULL` | 임베딩 |
| `embedding_model` | `TEXT` | `NULL` | 임베딩을 만든 모델명 (예: `text-embedding-3-small`) |
| `embedding_status` | `TEXT NOT NULL` | `'pending'` | `done` / `failed` / `pending` |

- 기존 URL 기준 upsert·기사–기업 연결 규칙은 그대로다 (`data/README.md`의 "중복 · 변경 처리 정책").
- 내용 해시가 바뀌어 기사가 갱신되면 `embedding_status`를 `pending`으로 되돌리고 다시 임베딩한다.
- 모델을 바꾸면 기존 벡터와 섞어 쓰지 않는다. `embedding_model`이 다른 기사는 `backfill`로 다시 만든다.

## 실행 환경

| 항목 | 값 |
| --- | --- |
| compose 네트워크 | `news-pipeline` |
| Kafka (호스트에서) | `localhost:9092` |
| Kafka (컨테이너 안에서) | `kafka:29092` |
| PostgreSQL (호스트에서) | `localhost:5432` |
| PostgreSQL (컨테이너 안에서) | `postgres:5432` |

```bash
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml up -d
```

### 실제 Bluesky 통합 실행

서비스 PostgreSQL과 Django를 같은 DB로 사용하려면 repository root에서
`docker-compose.yml`과 `docker-compose.bluesky.yml`을 함께 사용한다. 이 overlay는
격리 검증용 기본 네트워크에 `10.200.0.0/24`를 지정하고, 기존 Docker 네트워크나
볼륨을 삭제하지 않는다. 호스트/VPN과 겹치는 경우 `BLUESKY_VERIFY_SUBNET`과
`BLUESKY_VERIFY_NETWORK`만 바꾼다.

```bash
docker compose --profile bluesky -p wekey-bluesky-e2e \
  -f docker-compose.yml -f docker-compose.bluesky.yml up -d --build
docker compose --profile bluesky -p wekey-bluesky-e2e \
  -f docker-compose.yml -f docker-compose.bluesky.yml run --rm bluesky-job-submit
```

`bluesky-kafka-init`은 `bluesky.raw`와 `bluesky.dlq`를 만들고, collector는
`wss://jetstream2.us-east.bsky.network/subscribe`에 접속해 cursor를
`bluesky-cursor` 볼륨에 유지한다. Flink의 `KAFKA_TOPIC_BLUESKY`와
`KAFKA_CONSUMER_GROUP`은 collector와 submitter에서 동일해야 한다. 이 overlay는
`ELASTICSEARCH_URL`을 비워 PostgreSQL sink만 사용하며, checkpoint는
`bluesky-checkpoints`에 저장한다. ES를 사용하는 기존 경로는
`data/docker-compose-elasticsearch.yml`을 별도로 합성한다.
