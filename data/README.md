# data — 기업 뉴스 수집기

> SSAFY 관통 프로젝트 6회차. 관심 기업의 기업 뉴스를 주기적으로 수집·정제해 PostgreSQL에 저장한다.
> 다음 회차에서 Kafka Producer / Flink 연동으로 확장될 예정이라 수집(collector)과 저장(storage)을 분리된 모듈로 구성한다.

## 활용 목적

TODO

## 수집원 · 주기

TODO: 수집원 목록(네이버 뉴스 검색 API, RSS 등), 기본 수집 주기(COLLECT_INTERVAL_SECONDS)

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

`news_article.id`, `news_source.id`, `company.id`, `collect_log.id`는 DB가 생성한다. `content_hash`는 제목과 요약을 기준으로 저장 단계에서 계산하는 필드이며 A 입력 필드가 아니다. `updated_at` 역시 저장 단계의 갱신 시각이다. A와는 `source` 이름의 `news_source.name` 사전 등록 방식, `companies` 값이 `company.name`과 일치하는 기준, 모든 `datetime`이 timezone-aware인지 확인이 필요하다. `published_at` 누락 시 대체와 `summary` 누락 시 `None` 전달도 이 계약에 맞춰야 한다.

### 시간대와 누락 값

- 모든 시간 컬럼은 `TIMESTAMPTZ`다. 원본에 시간대 정보가 없는 발행 시각은 KST(`Asia/Seoul`)로 해석하고, DB에는 해당 시점을 저장한다.
- 조회 결과를 KST로 확인할 때는 `timestamp_column AT TIME ZONE 'Asia/Seoul'`을 사용한다. `timestamptz`는 절대 시점을 저장하며, PostgreSQL 세션 시간대에 따라 기본 표시가 달라질 수 있다.
- 발행 시각이 없으면 `published_at`에 `collected_at` 시각을 사용한다. 요약이 없으면 `summary`는 NULL이다. 언론사 정보가 없으면 `publisher`도 NULL이다.
- 첫 저장 시 갱신 이력이 없으면 `updated_at`은 NULL이다(현재 SQL 정의). 구체적인 저장·갱신 동작은 후속 티켓에서 구현한다.

저장 모듈, UPSERT, 재시도 및 실행별 저장 로그 기록은 후속 티켓 범위다.


## 설정 (.env)

TODO: `.env.example` 항목별 설명

## 설치 · 실행

TODO

```bash
docker compose up -d
pip install -r requirements.txt
python -m collector.collect --source naver_news --dry-run
python main.py --once
```

## 시간대 · 누락 값 처리 기준

- DB에는 `timestamptz`(UTC)로 저장한다.
- 원본 날짜에 시간대 정보가 없으면 KST(Asia/Seoul)로 간주한다.
- 화면/조회 표시는 KST로 변환한다.
- `published_at`이 없으면 `collected_at`으로 대체한다.
- `summary`, `publisher`가 없으면 `NULL`로 저장한다.


## 중복 · 변경 처리 정책 (F604)

TODO: `url` 정규화 기준, `content_hash` 기반 갱신 조건, 여러 수집원에서 같은 URL이 들어올 때 처리 방식


## 오류 처리 정책 (F605)

TODO: 수집/저장 각각의 재시도·건너뛰기 정책, `collect_log` 기록 방식


## 검증 방법과 결과

TODO: `docs/verification.md` 요약 (통합 단계에서 작성)
