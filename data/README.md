# data — 기업 뉴스 수집기

> SSAFY 관통 프로젝트 6회차. 관심 기업의 기업 뉴스를 주기적으로 수집·정제해 PostgreSQL에 저장한다.
> 다음 회차에서 Kafka Producer / Flink 연동으로 확장될 예정이라 수집(collector)과 저장(storage)을 분리된 모듈로 구성한다.

## 활용 목적

TODO

## 수집원 · 주기

| 수집원 | 방식 | 수집 범위 |
| --- | --- | --- |
| `naver_news` | NAVER API HUB 뉴스 검색 (`sort=date`) | `config/companies.yaml`의 기업마다 최신 기사 20건 |
| `rss_etnews` | 전자신문 RSS (`Section901`) | 최신 기사 30건 중 관심 기업이 언급된 기사 |
| `rss_zdnet` | ZDNet Korea RSS | 최신 기사 30건 중 관심 기업이 언급된 기사 |
| `rss_yna_industry` | 연합뉴스 산업 RSS | 최신 기사 120건 중 관심 기업이 언급된 기사 |

- 기본 수집 주기: `COLLECT_INTERVAL_SECONDS` (기본 600초). `python main.py --interval N`으로 덮어쓸 수 있다.
- 여러 기업 검색에 같은 기사가 걸리면 URL 기준으로 1건으로 합치고, 매칭 기업은 모두 연결한다.

### RSS 수집원

- 피드 목록은 `config/rss_feeds.yaml`에서 관리한다. `name`은 `rss_`로 시작해야 하고, 추가·변경 후 `python -m storage.seed`를 실행하면 `news_source`에 반영된다. 코드 수정 없이 `main.py`가 새 피드도 함께 수집한다.
- 피드 선택 기준: 실제로 호출해 확인했을 때 `link`가 **언론사 원문 URL**(리다이렉트 아님)이고, 발행 시각에 시간대가 포함되어 있으며, 요청이 안정적으로 응답한 피드. 원문 URL이라 네이버 `originallink`와 같은 기사면 URL이 같아져 수집원 사이 중복이 1행으로 저장된다.
  - 제외한 후보: 한국경제(요약 없음), 매일경제(같은 요청에 빈 응답이 오는 경우가 있음), 구글 뉴스 검색 RSS(링크가 구글 리다이렉트 주소라 원문 URL을 알 수 없음).
- 한계
  - 섹션(카테고리) 피드라 기업명 검색이 안 된다. 받은 기사 중 제목·요약에 관심 기업(별칭 포함)이 언급된 기사만 저장하고, 나머지는 저장하지 않는다. 그래서 RSS 수집원의 `collect_log`는 `fetched`가 `valid`보다 훨씬 크다(검증 실패가 아니므로 `skipped`에는 포함하지 않고 로그에 `irrelevant`로 남긴다).
  - 피드에 실린 최신 기사만 받을 수 있어, 수집 주기가 길면 그 사이 기사는 놓칠 수 있다.
  - 피드마다 요약 길이·품질이 다르고, 요약이 없으면 `summary`는 NULL이다.
- 발행 시각은 feedparser가 UTC로 정규화한 값(`published_parsed`)을 우선 사용한다. `+09:00`처럼 표준과 다른 시간대 표기도 처리하기 위해서다.
- 같은 URL이 여러 수집원에서 들어오면 먼저 저장한 수집원(`source_id`)을 유지한다. `main.py`는 `naver_news`를 먼저 실행한다.

## 디렉터리 구조

```
/
├── docker-compose.yml
├── .env.example
├── requirements.txt
├── config/
│   └── companies.yaml
├── common/
│   ├── models.py
│   ├── config.py
│   └── logging_setup.py
├── collector/
│   ├── sources/
│   ├── clean.py
│   ├── company_matcher.py
│   └── collect.py
├── storage/
│   ├── db.py
│   └── repository.py
├── postgres/
│   └── init.sql
├── scripts/
│   └── verify.sql
├── main.py
├── tests/
└── docs/
    └── verification.md
```

## 테이블 정의

`postgres/init.sql`은 팀 ERD의 다섯 테이블을 다음과 같이 구현한다.

| 테이블 | 주요 컬럼과 키 | 역할 |
| --- | --- | --- |
| `news_source` | `id` PK, `name` UNIQUE, `type`, `base_url` | 수집원 사전. 기사 입력의 수집원 이름을 이 테이블에서 찾아 `news_article.source_id`로 참조한다. |
| `news_article` | `id` PK, `url` UNIQUE, `source_id` FK → `news_source.id` | 기사 본문 메타데이터. 정규화 URL이 중복 판별 키다. |
| `company` | `id` PK, `name` UNIQUE, `aliases` | 관심 기업 사전. 별칭은 `TEXT[]`로 보관한다. |
| `article_company` | `article_id` FK → `news_article.id`, `company_id` FK → `company.id`, 두 컬럼 복합 PK | 기사와 매칭된 기업의 다대다 연결. 참조 대상 삭제 시 연결 행도 삭제한다(`ON DELETE CASCADE`). |
| `collect_log` | `id` PK, `source` TEXT | 수집 실행별 시작·종료 시각, 수집/저장 건수, 상태와 오류 요약을 기록한다. `source`는 수집원 이름을 담는 TEXT다. |

`news_article`의 나머지 컬럼은 `title`, nullable `summary`, nullable `publisher`, `published_at`, `collected_at`, nullable `updated_at`, `content_hash`다. `news_source.type`에는 현재 `api` 또는 `rss` CHECK 제약이 있고, `updated_at`은 NULL을 허용한다. 두 세부 규칙은 팀 ERD에 명시되어 있지 않아 기존 SQL 동작을 유지하며, 팀과 검토할 항목이다.

ERD와 SQL은 테이블·식별자·관계 및 핵심 컬럼에서 일치한다. SQL은 정수 PK를 `SERIAL`로 구현하고, ERD에 세부 규칙이 없는 NOT NULL/CHECK 제약, 기사 발행 시각 인덱스, 연결 테이블의 삭제 cascade를 추가로 둔다. `news_article.url`의 UNIQUE 제약은 정규화 URL 중복 방지를 위한 것이다. ERD에 없는 `content_hash`와 `updated_at`도 기존 변경 감지 정책을 위해 SQL에 정의되어 있다.

### A → B 입력 계약 (`common/models.py`)

저장기는 A가 전달하는 `Article`과 `CollectStats`를 입력으로 받는다. A가 생성하는 기사/기업/수집원 데이터와 DB 필드의 대응은 다음과 같다.

| A 입력 필드 | DB 매핑과 처리 기준 |
| --- | --- |
| `Article.url` | `news_article.url`; A가 정규화한 URL을 그대로 사용한다. UNIQUE 키다. |
| `Article.source` | `news_source.name`에서 수집원 행을 조회하고 그 `id`를 `news_article.source_id`에 저장한다. 수집원 이름은 `collect_log.source`에도 TEXT로 기록한다. |
| `Article.title` | `news_article.title`; 필수 문자열이다. |
| `Article.summary` | `news_article.summary`; 요약이 없으면 `None`을 전달하고 DB NULL로 저장한다. |
| `Article.publisher` | `news_article.publisher`; 언론사명에 매핑하며, 없으면 DB NULL이다. |
| `Article.published_at` | `news_article.published_at`; timezone-aware 시각이어야 한다. 원문 발행 시각을 모르면 A가 `collected_at`으로 대체해 전달한다. |
| `Article.collected_at` | `news_article.collected_at`; timezone-aware 수집 시각이다. |
| `Article.companies` | 각 기업명을 `company.name`과 대응시켜 `article_company` 연결로 저장한다. 빈 목록은 연결 행이 없음을 뜻한다. |
| `CollectStats.source` | `collect_log.source` TEXT. `Article.source`와 같은 수집원 이름을 사용한다. |
| `CollectStats.started_at`, `finished_at` | `collect_log.started_at`, `finished_at`. |
| `CollectStats.fetched`, `valid`, `skipped` | 같은 이름의 `collect_log` 건수 컬럼. |
| `CollectStats.errors` | `collect_log.error_message`에 요약할 오류 입력이다. `status`와 저장 결과의 `inserted`, `updated`, `unchanged`, `failed`는 A 입력에 없으며 저장 단계가 최종 결과로 확정한다. |

`news_article.id`, `news_source.id`, `company.id`, `collect_log.id`는 DB가 생성한다. `content_hash`는 제목과 요약을 기준으로 저장 단계에서 계산하는 필드이며 A 입력 필드가 아니다. `updated_at` 역시 저장 단계의 갱신 시각이다. 현재 A 코드에서는 `Article.source`와 `CollectStats.source`가 모두 `naver_news`이며, `companies`는 설정의 공식 기업명으로 반환되고, 수집·발행 시각은 timezone-aware로 생성된다. 따라서 확인한 입력 규격 차이는 없다. DB에는 전달된 수집원 이름과 기업 공식명이 각각 `news_source.name`, `company.name`으로 사전 등록되어 있어야 한다.

### 시간대와 누락 값

- 모든 시간 컬럼은 `TIMESTAMPTZ`다. 원본에 시간대 정보가 없는 발행 시각은 KST(`Asia/Seoul`)로 해석하고, DB에는 해당 시점을 저장한다.
- 조회 결과를 KST로 확인할 때는 `timestamp_column AT TIME ZONE 'Asia/Seoul'`을 사용한다. `timestamptz`는 절대 시점을 저장하며, PostgreSQL 세션 시간대에 따라 기본 표시가 달라질 수 있다.
- 발행 시각이 없으면 `published_at`에 `collected_at` 시각을 사용한다. 요약이 없으면 `summary`는 NULL이다. 언론사 정보가 없으면 `publisher`도 NULL이다.
- 첫 저장 시 갱신 이력이 없으면 `updated_at`은 NULL이다(현재 SQL 정의). 구체적인 저장·갱신 동작은 후속 티켓에서 구현한다.

저장 모듈, UPSERT, 재시도 및 실행별 저장 로그 기록은 후속 티켓 범위다.


## 설정 (.env)

`data/.env.example`을 `data/.env`로 복사하고 `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`를 설정한다. 실제 `.env`와 접속 정보는 저장소에 커밋하지 않는다. `POSTGRES_HOST`는 로컬 실행 기준 `localhost`, `POSTGRES_PORT` 기본값은 `5432`다. `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, 수집 주기와 로그 수준은 수집 쪽 설정이다.

## 설치 · 실행

Compose 파일과 초기 스키마는 `data/`에 있다. PostgreSQL 컨테이너를 시작하고 Python 의존성을 설치한다.

```bash
cd data
cp .env.example .env
# .env의 POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD를 실제 개발값으로 설정
docker compose up -d
pip install -r requirements.txt
```

`docker compose down`은 컨테이너를 멈추지만 `pgdata` named volume을 보존한다. 기존 데이터를 보존하려면 `docker compose down -v`를 사용하지 않는다. `postgres/init.sql`은 PostgreSQL 데이터 디렉터리가 비어 있을 때만 자동 실행된다. 이미 생성된 DB에는 스키마 변경을 별도로 적용해야 한다.

### 수집원·기업 사전 준비

`Article.source`는 `news_source.name`에 이미 등록되어 있어야 한다. 현재 A의 Naver 어댑터는 `naver_news`를 전달한다. `Article.companies`의 이름도 `company.name`에 등록되어 있어야 매칭 행을 저장한다. 알 수 없는 수집원은 전체 배치를 롤백하고, 등록되지 않은 기업명은 경고를 남기고 해당 연결만 건너뛴다.

DB를 처음 띄운 뒤, 그리고 `config/companies.yaml`을 수정할 때마다 `data/`에서 다음을 실행한다.

```bash
python -m storage.seed
```

- `news_source`: `naver_news`와 `config/rss_feeds.yaml`의 피드를 반영한다 (`common/sources.py`).
- `company`: `config/companies.yaml`의 `name`, `aliases`를 반영한다. 없으면 추가하고, 별칭이 바뀌었으면 갱신한다.
- 여러 번 실행해도 결과가 같다. 실행 결과는 `inserted/updated/unchanged` 건수로 로그에 남는다.
- yaml에서 빠진 기업은 삭제하지 않는다(기사–기업 연결이 함께 지워지므로). 경고 로그만 남긴다.

### 수집 실행 (`main.py`)

```bash
python main.py --once        # 한 번 수집·저장하고 종료
python main.py               # COLLECT_INTERVAL_SECONDS마다 반복
python main.py --interval 60 # 주기 덮어쓰기
python main.py --no-seed     # 시작 시 사전 데이터 동기화 생략
```

- 시작할 때 `storage.seed`를 먼저 실행한다. 실패해도 수집은 계속한다.
- 수집원마다 `collect()` → `save()`를 실행한다. 한 수집원이 실패해도 다음 수집원은 계속 진행하고, 수집 단계 전체가 실패한 경우도 `collect_log`에 `failed`로 남긴다.
- Ctrl+C를 누르면 진행 중인 수집원 처리를 마치고 종료한다. 한 번 더 누르면 즉시 중단한다.
- 실행마다 수집원별 `fetched/valid/skipped`와 `inserted/updated/unchanged/failed`를 로그(`logs/collector.log`)에 남긴다.
- 어느 위치에서 실행해도 `data/` 기준 경로(`config/`, `logs/`)를 사용한다.
- yaml의 `name`이 비었거나 중복이면 DB에 쓰기 전에 오류로 중단한다.

### A → B 입력 예시

저장 호출은 `save(articles, stats)`이며 `Article`과 `CollectStats`는 `common/models.py` 정의를 따른다. 아래 시간은 timezone-aware 예시다.

```python
from datetime import datetime, timezone
from common.models import Article, CollectStats
from storage.repository import save

collected_at = datetime.now(timezone.utc)
articles = [Article(
    url="https://example.com/news/123",  # A가 정규화한 URL
    source="naver_news",
    title="네이버 새 서비스 출시",
    summary=None,
    publisher=None,
    published_at=collected_at,  # 발행 시각을 모를 때 수집 시각으로 대체
    collected_at=collected_at,
    companies=["네이버"],
)]
stats = CollectStats(
    source="naver_news",
    started_at=collected_at,
    finished_at=collected_at,
    fetched=1,
    valid=1,
    skipped=0,
)
result = save(articles, stats)
```

기사 행과 기업 연결은 배치 전체를 하나의 트랜잭션으로 저장한다. URL 중복 시 제목·요약 해시가 달라진 경우에만 제목·요약·해시·`updated_at`을 갱신한다. 같은 내용이면 기사는 변경하지 않되 새 기업 연결을 추가한다. `source_id`, 최초 `collected_at`, `publisher`, `published_at`은 URL 충돌 시 기존 값을 유지한다.

## 시간대 · 누락 값 처리 기준

- DB에는 `timestamptz`(UTC)로 저장한다.
- 원본 날짜에 시간대 정보가 없으면 KST(Asia/Seoul)로 간주한다.
- 화면/조회 표시는 KST로 변환한다.
- `published_at`이 없으면 `collected_at`으로 대체한다.
- `summary`, `publisher`가 없으면 `NULL`로 저장한다.


## 중복 · 변경 처리 정책 (F604)

저장기는 URL을 자체 정규화하지 않고 A가 전달한 정규화 URL을 UNIQUE 기준으로 사용한다. 제목과 nullable 요약의 JSON 표현에 SHA-256을 계산한다. 해시가 바뀔 때만 기사 제목·요약·해시와 `updated_at`을 갱신하고, 같으면 `updated_at`을 유지한다. 같은 URL이 다른 수집원에서 들어오면 최초 `source_id`와 최초 수집 시각을 보존한다. 기업 연결은 매 저장마다 `ON CONFLICT DO NOTHING`으로 추가하므로 기존 연결을 중복 생성하지 않는다.


## 오류 처리 정책 (F605)

저장 배치 도중 오류가 나면 기사와 기업 연결을 모두 롤백한다. DB 연결과 배치 트랜잭션은 각각 최대 3회 시도하되, SQLSTATE상 연결·직렬화·일시 서버 상태 오류만 재시도한다. 제약 위반과 다른 영구 오류는 재시도하지 않는다. 실패 후 별도 연결/트랜잭션으로 `collect_log`를 기록해 롤백의 영향을 받지 않게 한다. 로그에는 최종 `inserted`, `updated`, `unchanged`, `failed`만 반영한다. DB 연결 또는 실패 로그 기록도 불가능하면 애플리케이션 로거에 오류 원인을 남긴다.


## 검증 방법과 결과

테스트 DB에 접속하도록 `.env` 값을 설정한 뒤 `data/`에서 다음 명령으로 실제 PostgreSQL 통합 시나리오를 실행한다. 이 검증은 고유 URL의 합성 데이터와 고유 기업명을 사용하며 기존 기사·기업·볼륨을 삭제하지 않는다.

```bash
python -m scripts.verify_storage
```

검증 쿼리는 [`scripts/verify.sql`](scripts/verify.sql)의 7~9번이다. 기사·기업 연결 및 시간은 KST로 표시하며, URL/연결 중복 쿼리는 결과가 0행이어야 한다.

### PostgreSQL 통합 검증 결과

검증은 PostgreSQL 16에서 기존 Compose/init.sql을 사용해 별도 Compose project `news-storage-ticket-verify`와 별도 named volume `news-storage-ticket-verify_pgdata`로 실행했다. 기본 `pgdata` 볼륨은 사용하거나 삭제하지 않았다. `python -m scripts.verify_storage`는 고유 ID `4790b6f22be34c9595b8cd8c30471bf2`인 합성 샘플을 만들었다.

| 시나리오 | 실제 결과 |
| --- | --- |
| 최초 기사와 기업 연결 저장 | `inserted=1`, `updated=0`, `unchanged=0`, `failed=0`; 처음 전달한 요약·언론사 `None`이 SQL에서 NULL이고, 기사와 기업 연결 1건 확인 |
| 동일 배치 3회 반복 | 매회 `unchanged=1`; 세 번 모두 `updated_at`은 계속 NULL |
| 제목·요약 변경 | `updated=1`; 변경된 두 필드 저장 및 `updated_at=2026-11-06 17:40:25.539327` 확인 |
| 같은 기사에 두 번째 기업 연결 | `unchanged=1`; 기사 1건의 연결 기업 수 2 확인 |
| DB 트리거 강제 오류로 2건 배치 실패 | 반환 `inserted=0`, `updated=0`, `unchanged=0`, `failed=2`; 두 기사 모두 롤백됨. 별도 `collect_log`에는 `status=failed`, `inserted=0`, `updated=0`, `unchanged=0`, `failed=2`와 오류 원인이 기록됨 |
| 중복 확인 SQL | 중복 URL 0건, 중복 기사–기업 연결 0건 |

`scripts/verify.sql` 전체를 검증 DB에서 실행했다. 결과에는 `naver_news` 기사와 두 기업 연결, 발행 시각 `2026-11-06 17:40:25.018540` KST 및 갱신 시각이 표시됐고, 강제 오류 로그가 최상단에 `failed=2`로 나왔다. URL 중복과 기사–기업 연결 중복은 각각 0행이었다. 실행 스크립트의 전체 assertion도 통과했다. Python 테스트 결과: `51 passed` (`python -m pytest -q`).
