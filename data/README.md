# data — WeKey 데이터 파이프라인

> WeKey 서비스가 쓰는 데이터를 수집·가공하는 모듈이다. 6회차 기업 뉴스 수집기에서 시작해 Kafka · Flink 스트림, Airflow · Spark 배치, 채용 공고, Bluesky · GitHub 트렌드로 확장했다.
> 이 문서는 기업 뉴스 파이프라인을 중심으로 설명하고, 다른 파이프라인은 아래 링크에 정리했다.

| 파이프라인 | 문서 |
| --- | --- |
| 기업 뉴스 수집 · 저장 (6회차) | 이 문서 처음부터 [검증 방법과 결과](#검증-방법과-결과)까지 |
| 뉴스 스트림 처리 · 임베딩 (7회차, Kafka → Flink → pgvector) | [Kafka · Flink 실행 (B-01)](#kafka-flink-실행-b-01), [B-06 통합 검증](#b-06-통합-검증-및-유사-기사-조회), [`docs/stream-contract.md`](docs/stream-contract.md) |
| 기업 뉴스 수집 DAG (Airflow → HDFS · Kafka) | [기업 뉴스 수집 DAG](#기업-뉴스-수집-dag-airflow-hdfs-kafka) |
| 일별 뉴스 배치 · PDF 리포트 (8회차, Airflow + Spark) | [8회차 일별 뉴스 배치](#8회차-일별-뉴스-배치-airflow-spark), [`docs/batch-contract.md`](docs/batch-contract.md) |
| 관련 뉴스 추천 (9회차) | [`docs/recommendation-contract.md`](docs/recommendation-contract.md) |
| 채용 공고 (합성 Raw · Wanted 실제 데이터) | [합성 채용 공고 Raw 파이프라인](#합성-채용-공고-raw-파이프라인), [`docs/jobs-wanted-pipeline.md`](docs/jobs-wanted-pipeline.md) |
| Bluesky 실시간 기술 트렌드 | [Bluesky 트렌드 파이프라인](#bluesky-트렌드-파이프라인) |
| GitHub 공개 활동 (GH Archive) | [`GHARCHIVE.md`](GHARCHIVE.md) |

## 활용 목적

이 모듈은 취업 준비 서비스 "남의 WeKey"의 **기업 뉴스** 데이터를 만든다. 지원자가 관심 기업의 최근 행보를 빠르게 파악해 지원 동기·기업 분석·면접 준비에 쓸 수 있도록, 기업별 최신 뉴스를 한곳에 모아 둔다.

- **서비스에서의 쓰임:** 사용자가 채용 공고나 관심 기업을 열면 그 기업에 연결된 최근 기사(`article_company`)를 조회해 요약·정리해 보여준다.
- **관심 기업 범위:** `config/companies.yaml`의 IT 서비스·플랫폼, 금융 IT, 대기업 IT·SI, 모빌리티·제조 IT, 방산, 게임 기업 31곳. 별칭(영문명, 옛 사명 등)까지 매칭한다.
- **데이터 품질 기준:** 같은 기사는 URL 기준 1건만 저장하고, 기사 하나에 언급된 기업은 모두 연결한다. 내용이 바뀐 기사만 갱신해 최신 상태를 유지하고, 실행마다 수집·저장 결과를 `collect_log`에 남겨 수집이 멈추거나 실패한 것을 확인할 수 있게 한다.
- **현재 구조:** 수집(`collector`)과 저장(`storage`)을 분리해 두었다. `main.py`는 수집 결과를 DB에 바로 저장하고, `producer/`와 `news_collect` DAG는 같은 수집 결과를 Kafka `news.raw`로 보낸다. Flink Job(`consumer/job.py`)이 이 메시지를 분류·임베딩해 PostgreSQL(pgvector)에 저장한다.

## 수집원 · 주기

| 수집원 | 방식 | 수집 범위 |
| --- | --- | --- |
| `naver_news` | NAVER API HUB 뉴스 검색 (`sort=date`) | `config/companies.yaml`의 기업마다 최신 기사 20건 |
| `rss_etnews` | 전자신문 RSS (`Section901`) | 최신 기사 30건 중 관심 기업이 언급된 기사 |
| `rss_zdnet` | ZDNet Korea RSS | 최신 기사 30건 중 관심 기업이 언급된 기사 |
| `rss_yna_industry` | 연합뉴스 산업 RSS | 최신 기사 120건 중 관심 기업이 언급된 기사 |

- 기본 수집 주기: `COLLECT_INTERVAL_SECONDS` (기본 600초). `python main.py --interval N`으로 덮어쓸 수 있다.
- Airflow로 돌릴 때는 `news_collect` DAG가 10분마다 수집해 HDFS `/raw/news`에 원본을 남기고 Kafka `news.raw`로 보낸다 ([기업 뉴스 수집 DAG](#기업-뉴스-수집-dag-airflow-hdfs-kafka)).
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

```txt
data/
├── main.py                       # 뉴스 수집 진입점: seed → 수집원마다 collect() → save(), 주기 반복
├── requirements.txt
├── .env.example                  # 환경 변수 예시
├── docker-compose.yml            # pgvector/PostgreSQL 16 (+ init.sql 자동 실행)
├── docker-compose-kafka.yml      # ZooKeeper · Kafka · 토픽 생성(kafka-init)
├── docker-compose-flink.yml      # 뉴스 스트림용 Flink JobManager · TaskManager
├── docker-compose-hdfs.yml       # HDFS NameNode · DataNode
├── docker-compose-batch.yml      # Airflow(webserver · scheduler · metadata DB) + Spark master · worker
├── docker-compose-elasticsearch.yml  # 로컬 Elasticsearch(nori) · Kibana
├── docker-compose.gharchive.yml  # GH Archive 배치용 Airflow 설정 추가
├── docker-compose-verify.yml     # 격리 검증용 네트워크 · 볼륨 이름 override
├── docker-compose-no-gms.yml     # 검증용: TaskManager의 GMS 키만 비움
├── config/                       # 관심 기업 · RSS 피드 · 카테고리 · 스킬 사전(skills.yaml) · 기업 위키 시드
├── common/                       # 공통 데이터 계약 · 설정 · 메시지 검증 · 채용 공고 정규화 · 스킬 사전 검증
├── collector/                    # 수집: 뉴스(네이버 · RSS), 채용 공고(Work24 · Fixture · CSV), Bluesky Jetstream
├── storage/                      # PostgreSQL 저장(upsert · collect_log) · 사전 데이터 seed · HDFS 업로드
├── producer/                     # Kafka 발행: 뉴스(news.raw) · Bluesky(bluesky.raw)
├── consumer/                     # PyFlink Job: 뉴스 가공 · 임베딩 · Sink, Bluesky 집계, 채팅 활동 집계
├── airflow/                      # Airflow 이미지와 DAG (뉴스 수집 · 일별 배치 · 관련 뉴스 · 채용 공고 · GH Archive)
├── spark/                        # Spark Job(뉴스 일별 집계 · 채용 공고 정제 · 직군 추론)과 ML 전처리
├── report/                       # news_stat_daily → PDF 리포트, 기간 비교, AI 해설
├── recommendation/               # 관련 뉴스 추천 계산과 결과 저장
├── gharchive/                    # GH Archive 서버 단독 갱신용 이미지 · 실행 스크립트
├── elasticsearch/                # ES 이미지(nori)와 Bluesky 인덱스 템플릿
├── kibana/                       # 반 활동 대시보드 정의와 등록 스크립트
├── datasets/jobs/raw/            # 채용 공고 원본 관리 파일(원본 CSV는 Git 제외)
├── postgres/
│   ├── init.sql                  # 새 DB 스키마
│   ├── migrations/               # 기존 DB용 002 enrichment · 003 news_stat_daily · 004/005 related_news · 006 Bluesky(이전 방식)
│   └── fixtures/                 # 검증 · 개발용 SQL
├── scripts/                      # 토픽 생성, 테스트 메시지 발행, 임베딩 백필, 검증 SQL
├── tests/                        # pytest (DB 통합 테스트는 RUN_DB_TESTS=1일 때만), batch/ 컨테이너 통합 검증
└── docs/                         # 스트림 · 배치 · 추천 · 채용 공고 계약과 검증 기록
```

## 테이블 정의

`postgres/init.sql`은 테이블 8개를 만든다. 수집·저장용 다섯 테이블은 팀 ERD를 다음과 같이 구현한다.

| 테이블 | 주요 컬럼과 키 | 역할 |
| --- | --- | --- |
| `news_source` | `id` PK, `name` UNIQUE, `type`, `base_url` | 수집원 사전. 기사 입력의 수집원 이름을 이 테이블에서 찾아 `news_article.source_id`로 참조한다. |
| `news_article` | `id` PK, `url` UNIQUE, `source_id` FK → `news_source.id` | 기사 본문 메타데이터. 정규화 URL이 중복 판별 키다. |
| `company` | `id` PK, `name` UNIQUE, `aliases` | 관심 기업 사전. 별칭은 `TEXT[]`로 보관한다. |
| `article_company` | `article_id` FK → `news_article.id`, `company_id` FK → `company.id`, 두 컬럼 복합 PK | 기사와 매칭된 기업의 다대다 연결. 참조 대상 삭제 시 연결 행도 삭제한다(`ON DELETE CASCADE`). |
| `collect_log` | `id` PK, `source` TEXT | 수집 실행별 시작·종료 시각, 수집/저장 건수, 상태와 오류 요약을 기록한다. `source`는 수집원 이름을 담는 TEXT다. |

나머지 세 테이블은 배치와 추천 결과를 저장한다.

| 테이블 | 주요 컬럼과 키 | 역할 |
| --- | --- | --- |
| `news_stat_daily` | `id` PK, (`stat_date`, `company_id`) UNIQUE | 8회차 일별 배치 결과. `company_id`가 NULL인 행이 그날 전체 합계다. |
| `related_news_run` | (`base_article_id`, `evaluated_at`) PK | 관련 뉴스 추천 실행 기록. 결과가 0건이거나 입력 오류여도 한 행을 남긴다. |
| `related_news` | (`base_article_id`, `evaluated_at`, `rank`) PK | 관련 뉴스 추천 결과와 항목별 점수. 실행 기록이 지워지면 함께 지워진다. |

`news_article`의 나머지 컬럼은 `title`, nullable `summary`, nullable `publisher`, `published_at`, `collected_at`, nullable `updated_at`, `content_hash`와 7회차 가공 결과인 `category`(기본 `기타`), `keywords`(`TEXT[]`), `embedding`(`vector(1536)`, nullable), nullable `embedding_model`, `embedding_status`(`done`·`failed`·`pending`, 기본 `pending`)다. `news_source.type`에는 현재 `api` 또는 `rss` CHECK 제약이 있고, `updated_at`은 NULL을 허용한다. 두 세부 규칙은 팀 ERD에 명시되어 있지 않아 기존 SQL 동작을 유지하며, 팀과 검토할 항목이다.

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

`news_article.id`, `news_source.id`, `company.id`, `collect_log.id`는 DB가 생성한다. `content_hash`는 제목과 요약을 기준으로 저장 단계에서 계산하는 필드이며 A 입력 필드가 아니다. `updated_at` 역시 저장 단계의 갱신 시각이다. 현재 A 코드에서는 `Article.source`와 `CollectStats.source`가 같은 수집원 이름(`naver_news` 또는 `rss_*`)이며, `companies`는 설정의 공식 기업명으로 반환되고, 수집·발행 시각은 timezone-aware로 생성된다. 따라서 확인한 입력 규격 차이는 없다. DB에는 전달된 수집원 이름과 기업 공식명이 각각 `news_source.name`, `company.name`으로 사전 등록되어 있어야 한다.

### 시간대와 누락 값

- 모든 시간 컬럼은 `TIMESTAMPTZ`다. 원본에 시간대 정보가 없는 발행 시각은 KST(`Asia/Seoul`)로 해석하고, DB에는 해당 시점을 저장한다.
- 조회 결과를 KST로 확인할 때는 `timestamp_column AT TIME ZONE 'Asia/Seoul'`을 사용한다. `timestamptz`는 절대 시점을 저장하며, PostgreSQL 세션 시간대에 따라 기본 표시가 달라질 수 있다.
- 발행 시각이 없으면 `published_at`에 `collected_at` 시각을 사용한다. 요약이 없으면 `summary`는 NULL이다. 언론사 정보가 없으면 `publisher`도 NULL이다.
- 첫 저장 시 갱신 이력이 없으면 `updated_at`은 NULL이다. 이후 내용(제목·요약)이 바뀌어 갱신될 때 갱신 시각이 기록된다.

저장·갱신, 재시도, 실행별 저장 로그 기록의 구체적인 동작은 아래 "중복 · 변경 처리 정책"과 "오류 처리 정책"에 정리했다.


## 설정 (.env)

`data/.env.example`을 `data/.env`로 복사하고 값을 채운다. 실제 `.env`와 접속 정보는 저장소에 커밋하지 않는다(`.gitignore`에 포함).

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` | 없음 | NAVER API HUB 키. 없으면 `naver_news` 수집이 기업마다 실패로 기록되고, RSS 수집원은 영향 없이 진행된다 |
| `COLLECT_INTERVAL_SECONDS` | `600` | `main.py` 반복 주기(초) |
| `LOG_LEVEL` | `INFO` | 로그 수준 |
| `POSTGRES_HOST` | `localhost` | DB 호스트 |
| `POSTGRES_PORT` | `5432` | DB 포트. `docker-compose.yml`의 외부 포트에도 쓰인다 |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | 없음 | 필수. 비어 있으면 DB 연결 시 오류로 중단한다 |

- `.env`는 실행 위치에서 상위 폴더 방향으로 처음 찾은 파일을 읽는다. 레포 루트에 `.env`를 두어도 동작하지만, 팀 기준 위치는 `data/.env`다.
- 이미 설정된 OS 환경 변수가 `.env`보다 우선한다. 테스트 DB에 접속할 때 환경 변수로 덮어쓸 수 있다.

## 설치 · 실행

Compose 파일과 초기 스키마는 `data/`에 있다. PostgreSQL 컨테이너를 시작하고 Python 의존성을 설치한다.

```bash
cd data
cp .env.example .env
# .env의 POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, NAVER_CLIENT_ID, NAVER_CLIENT_SECRET 설정
docker compose up -d
pip install -r requirements.txt
python main.py --once   # 사전 데이터 동기화 → 수집 → 저장을 한 번 실행
```

`docker compose down`은 컨테이너를 멈추지만 `pgdata` named volume을 보존한다. 기존 데이터를 보존하려면 `docker compose down -v`를 사용하지 않는다. `postgres/init.sql`은 PostgreSQL 데이터 디렉터리가 비어 있을 때만 자동 실행된다. 이미 생성된 DB에는 스키마 변경을 별도로 적용해야 한다.

### Kafka · Flink 실행 (B-01)

Kafka와 Flink 설정도 `data/` 기준 상대 경로를 사용한다. 먼저 `data/.env.example`을 `data/.env`로 복사하고 PostgreSQL 접속 값을 채운 뒤, 저장소 루트가 아닌 `data/`에서 아래처럼 전체 스택을 시작한다.

```bash
cd data
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml ps
```

Compose 서비스명은 `postgres`, `zookeeper`, `kafka`, `kafka-init`, `jobmanager`, `taskmanager`다. 세 Compose 파일은 `news-pipeline` 네트워크를 공유하고 PostgreSQL 데이터는 기본 Compose의 `pgdata` named volume에 남는다. Flink JobManager는 Kafka healthcheck와 토픽 생성 서비스, PostgreSQL healthcheck가 끝난 뒤 시작한다. 컨테이너 간 접속은 Kafka `kafka:29092`, PostgreSQL `postgres:5432`를 사용하며 호스트에서 접속할 때는 Kafka `localhost:9092`, PostgreSQL `localhost:5432`다. Flink UI는 [http://localhost:8081](http://localhost:8081)에서 확인한다 (`FLINK_UI_PORT`로 호스트 포트를 바꿀 수 있다).

Job 진입점은 `consumer/job.py`다. 입력은 `KAFKA_TOPIC_NEWS`(기본 `news.raw`), DLQ는 `KAFKA_TOPIC_DLQ`(기본 `news.dlq`)를 사용한다. 새 consumer group은 최초 시작 때 기존 offset이 없으면 `latest`부터 읽고, 이후에는 checkpoint offset부터 이어 읽는다. `common.message.parse_message()`가 `MessageParseError`를 내면 `error_type=parse`, `MessageSchemaError`면 `error_type=schema`로 분류해 `common.message.dlq_message()` 형식의 JSON을 DLQ로 전송한다. 정상 메시지는 원문 JSON을 유지해 URL별 변경 감지·가공 단계로 넘긴다.

```bash
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml exec jobmanager /opt/flink/bin/flink run -py /opt/flink/usrlib/consumer/job.py
```

Job을 제출한 뒤 Flink UI에서 Job 상태가 `RUNNING`이고 TaskManager가 등록된 것을 확인한 다음 별도 터미널에서 아래 순서로 parse 오류, 계약 오류, 정상 기사를 보낸다. `run-id` 값은 DLQ 조회와 TaskManager 로그를 구분하기 위해 매 실행마다 바꾼다. 새 consumer group은 `latest`부터 읽으므로 Job이 준비되기 전에 보내면 안 된다.

```bash
python -m scripts.send_test_messages --b02-smoke --run-id demo-001
python -m scripts.send_test_messages --b03-state-smoke --run-id demo-state-001
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml logs --since 2m taskmanager
```

TaskManager 로그에서 B-03 결과 `created`, `unchanged`, `unchanged`, `content_updated`, `companies_added`와 기사 `article_id`/URL을 확인한다. GMS 설정이 없거나 API 요청이 실패하면 `embedding_status=failed`가 결과에 남지만 Job은 계속 처리한다. 다음 명령은 DLQ 전체에서 B-02 실행 marker가 든 두 오류 레코드를 보여준다(Windows PowerShell 기준).

```powershell
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml exec -T kafka kafka-console-consumer --bootstrap-server kafka:29092 --topic news.dlq --from-beginning | Select-String 'b02-smoke-demo-001'
```

DLQ 토픽은 기존 `.env.example` 및 `scripts/create_topics.sh` 설정을 재사용한다. `summary`와 `publisher`의 null 허용 등 상세 검사 기준은 `common.message.parse_message()` 그대로다. PostgreSQL 저장은 아래 [B-04 Sink](#postgresql-pgvector-sink-b-04)가 맡는다. Compose의 PostgreSQL healthcheck는 컨테이너의 `pg_isready`만 확인하므로 Flink에서 DB 인증·쿼리까지 성공하는 결과와는 구분한다. Flink 서비스를 중지할 때 `down`에 `-v`를 붙이지 않는다.

### URL별 변경 감지 · 가공 (B-03)

`common.message.parse_message()`로 검증된 정상 JSON을 다시 파싱한 뒤 Producer가 보낸 정규화 `url`로 `key_by`한다. `consumer/flink_state.py`의 `ValueState`에는 URL별 제목·요약 해시, 기업명 목록, 직전 카테고리·키워드를 저장한다. 해시는 저장 모듈과 동일하게 JSON `[title, summary]`의 SHA-256이다.

| 결과 `change_type` | 판정 | 가공·임베딩 | `save_required` |
| --- | --- | --- | --- |
| `created` | 해당 URL 상태 없음 | enrich + embedding | true |
| `content_updated` | 제목 또는 요약 해시 변경 | enrich + embedding | true |
| `companies_added` | 내용 해시는 같고 기업 연결 추가 | enrich의 키워드만 갱신, embedding 보존 | true |
| `companies_changed` | 내용 해시는 같고 기업 연결 제거 또는 추가·제거 혼합 | enrich의 키워드만 갱신, embedding 보존 | true |
| `unchanged` | 내용 해시·기업 집합 모두 같음 | 재가공하지 않음 | false |

`enrich()` 실제 규칙은 카테고리 점수를 제목·요약으로만 계산하고, 키워드에는 입력 `companies`를 포함한다. 따라서 기업 연결만 바뀌면 기존 카테고리를 보존하고 키워드만 새 계산 결과로 교체한다. 수집 시각만 달라진 메시지는 제목·요약 해시가 같아 재임베딩하지 않는다. 임베딩은 A 모듈의 `embedding_text(title, summary)`와 `embed([text])`를 호출한다. 요약이 null이면 제목만 입력한다. `EmbeddingError`는 처리 결과의 `embedding_status=failed`, `embedding_error`에 남기며 Job을 중단하지 않는다.

현재 A/B JSON 계약에는 별도 본문 필드가 없고 `summary`는 null을 허용한다. 따라서 이번 처리는 수신된 제목·요약만 사용하며, 요약이 없으면 임베딩에 제목만 넣는다. 과제 명세서(PDF)만으로는 본문·요약이 필수인지 확인할 수 없었다. 계약이 달라져 본문 필수 조건이 확정되면 메시지 계약을 팀과 먼저 맞춰야 한다.

B-04 Sink에 전달할 값은 JSON 문자열이다. 공통 필드(`article_id`, `url`, `source`, `title`, `summary`, `publisher`, `published_at`, `collected_at`, `companies`)에 `change_type`, `save_required`, `content_hash`, `added_companies`, `removed_companies`, `category`, `keywords`, `embedding`, `embedding_model`, `embedding_status`, `embedding_action`, `embedding_error`를 더한다. `embedding_action=replace`면 벡터/상태를 반영하고, `preserve`면 기존 벡터를 건드리지 않는다. Sink는 `save_required=true`만 저장해야 한다. `unchanged`도 관찰용 결과 스트림에는 나오지만 저장 대상은 아니다.

Flink 상태 갱신은 PostgreSQL 저장 성공을 보장하지 않는다. B-04 Sink는 일시 DB 오류를 재시도하고 최종 실패를 체크포인트 실패로 전파한다. DB 반영 후 체크포인트 전에 재시작하면 같은 이벤트가 재전달될 수 있으므로 URL 기준 idempotent upsert와 기업 연결 `ON CONFLICT DO NOTHING`으로 중복을 막는다. `EmbeddingError` 결과는 벡터 없이 `embedding_status=failed`로 저장해 후속 backfill 대상에 남긴다.

로컬 분기 검증:

```bash
python -m pytest -q tests/test_flink_job.py tests/test_flink_state.py
python -m scripts.send_test_messages --dry-run --b03-state-smoke --run-id local-check
```

### PostgreSQL pgvector Sink (B-04)

PostgreSQL 이미지는 `pgvector/pgvector:pg16`이며 기존 `pgdata` named volume은 그대로 쓴다. 새 DB에서는 `postgres/init.sql`이 자동 실행되어 `vector` 확장, 가공 컬럼, cosine HNSW 인덱스를 만든다. 임베딩 계약은 `text-embedding-3-small`, 1536차원이다(`common.config` 기본값과 `consumer.embedding`). Compose는 같은 `EMBEDDING_MODEL`, `EMBEDDING_DIM`을 Flink에 넘긴다. Sink는 차원이 1536이 아니거나 숫자가 아닌 값·무한대가 든 벡터를 거부한다.

기존 DB는 pgvector 이미지로 PostgreSQL 서비스를 먼저 시작한 뒤 여러 번 실행해도 안전한 migration을 적용한다. DB 볼륨을 다시 만들거나 비우지 않는다.

```powershell
cd data
docker compose -f docker-compose.yml up -d postgres
Get-Content -Raw postgres/migrations/002_enrichment.sql | docker compose -f docker-compose.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

migration 후 전체 스택을 시작하고 B-03/B-04 Job을 제출한다.

```powershell
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml exec jobmanager /opt/flink/bin/flink run -py /opt/flink/usrlib/consumer/job.py
```

Sink는 `save_required=true`인 결과만 저장한다. 레코드마다 기사 UPSERT, 가공 필드, 임베딩 상태, 기업 연결 추가를 PostgreSQL 트랜잭션 하나로 커밋한다. `companies_changed` 이벤트도 기존 연결을 지우지 않는다. 연결을 `ON CONFLICT DO NOTHING`으로 추가만 하는 `storage.repository.save()`와 같은 방식이다. 등록되지 않은 기업명도 같은 방식으로 로그만 남기고 건너뛴다. 이미 커밋된 이벤트가 다시 들어와도 정규화 URL UNIQUE와 `(article_id, company_id)` PK 때문에 결과가 같다.

`embedding_action=preserve`는 기존 벡터·모델·상태를 건드리지 않는다. 새 행이면 벡터 NULL, 상태 `pending`으로 저장해 B-05 백필 대상이 되게 한다. 성공한 `replace`는 검증한 벡터, 모델, `done`을 저장한다. 실패한 `replace`는 `failed`를 저장하고, 내용 해시가 바뀌었으면 이전 벡터를 지운다. 같은 내용의 실패 결과가 재전달됐고 유효한 `done` 벡터가 이미 있으면 UPSERT가 그 벡터·모델·상태를 유지한다.

저장은 동기 map 연산자에서 하며, 연산자는 커밋을 마친 뒤 반환한다. Flink checkpoint에는 source offset과 keyed state가 들어가지만 DB 커밋이 checkpoint 커밋은 아니다. DB 쓰기가 실패하면 예외가 Python map 연산자 밖으로 나가 task/Job이 실패하고, 직전 checkpoint의 URL 상태에서 다시 처리한다. checkpoint가 끝나기 전에 DB 커밋이 성공했다면 복구 때 같은 이벤트가 다시 처리될 수 있지만, URL UPSERT와 기업 연결 UNIQUE 때문에 안전하다. checkpoint 디렉터리는 `flink-checkpoints` 볼륨에 마운트한다. PyFlink 1.19의 `SinkFunction`은 Java 래퍼라 Python에서 상속할 수 없어 map 연산자를 쓴다. 2단계 커밋이 없으므로 시스템 간 원자적 커밋이 아니라 멱등한 DB 쓰기와 재처리로 정합성을 맞춘다.

migration과 스모크 실행 뒤 확인할 쿼리:

```sql
SELECT extname FROM pg_extension WHERE extname = 'vector';
SELECT column_name, data_type, udt_name
FROM information_schema.columns
WHERE table_name = 'news_article'
  AND column_name IN ('category', 'keywords', 'embedding', 'embedding_model', 'embedding_status')
ORDER BY column_name;
SELECT url, content_hash, category, keywords, embedding_model, embedding_status,
       vector_dims(embedding) AS embedding_dim
FROM news_article
ORDER BY id DESC LIMIT 10;
SELECT url, count(*) FROM news_article GROUP BY url HAVING count(*) > 1;
SELECT article_id, company_id, count(*) FROM article_company
GROUP BY article_id, company_id HAVING count(*) > 1;
```

기대 결과: 확장이 있고, embedding 컬럼은 `vector(1536)`이다. 성공 행은 `embedding_status='done'`, `embedding_dim=1536`이고, 실패 행은 embedding NULL과 `failed`다. 두 중복 쿼리는 0행이어야 한다. `pg_isready`는 서버 준비 상태만 확인한다. 인증과 SQL 실행은 `psql` migration·쿼리 성공과 Flink Sink 쓰기로 따로 확인한다.

### 임베딩 백필 (B-05)

`scripts.backfill_embeddings`는 현재 DB에서 `embedding IS NULL OR embedding_status IN ('pending', 'failed')` 대상 수와 최대 ID를 시작 시점에 확인하고, 그 ID까지 keyset 순회한다. 실행 중 실패한 행은 이미 지나간 ID라 같은 실행에서 다시 선택되지 않는다. 각 배치에서 `id`, `url`, `title`, `summary`, `content_hash`만 읽고 조회 연결을 닫은 후 A의 `embedding_text(title, summary)`와 `embed(texts)`를 호출한다. 쓰기는 별도 트랜잭션에서 `id`, 읽은 `content_hash`, 현재 대상 조건이 모두 맞는 행에만 한다. 따라서 API 호출 중 DB 트랜잭션은 열려 있지 않고, Flink가 내용을 바꾸거나 다른 작업이 완료한 행은 조건부 UPDATE 0건으로 집계한다. 실패 행은 `failed`로 남겨 다음 명령 실행에서 재시도할 수 있다.

기존 DB 마이그레이션이 아직 적용되지 않았다면 먼저 위 B-04의 `002_enrichment.sql` 명령을 적용한다. 실제 `pgdata`를 백필하기 전에 별도 Compose 프로젝트의 검증 DB에서 연결·쿼리 동작을 확인할 수 있다. 별도 프로젝트명은 별도 named volume을 만들며 기본 `pgdata`는 건드리지 않는다. 아래 예시는 호스트 포트 55432를 사용한다.

```powershell
cd data
$env:POSTGRES_PORT = '55432'
docker compose -p news-backfill-verify -f docker-compose.yml up -d postgres
Get-Content -Raw postgres/migrations/002_enrichment.sql | docker compose -p news-backfill-verify -f docker-compose.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

**대상 확인 → 소량 실행 → 전체 실행 → 잔여 확인** 순서로 진행한다. Python 명령은 `.env`의 PostgreSQL/GMS 설정을 읽는다. 검증 DB에 접속하려면 같은 PowerShell에서 `POSTGRES_HOST=localhost`, `POSTGRES_PORT=55432`를 설정하고, Compose의 `POSTGRES_DB`·`POSTGRES_USER`·`POSTGRES_PASSWORD`와 동일한 값으로 `.env`를 준비한다. 비밀값은 콘솔에 출력하지 않는다.

```powershell
# 1. 마이그레이션 후 실제 대상 수 확인 (DB 읽기만 수행)
docker compose -p news-backfill-verify -f docker-compose.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) AS remaining FROM news_article WHERE embedding IS NULL OR embedding_status IN (''pending'', ''failed'');"'

# 2. API 호출과 DB 쓰기 없는 백필 dry-run
python -m scripts.backfill_embeddings --dry-run

# 3. GMS 연결과 조건부 저장을 소량으로 확인
python -m scripts.backfill_embeddings --limit 5

# 4. 확인 후 전체 대상 수동 실행 (실행 자체가 자동으로 시작되지는 않음)
python -m scripts.backfill_embeddings

# 5. 최종 잔여 대상 수와 상태 확인
docker compose -p news-backfill-verify -f docker-compose.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) AS remaining FROM news_article WHERE embedding IS NULL OR embedding_status IN (''pending'', ''failed'');"'
docker compose -p news-backfill-verify -f docker-compose.yml exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT embedding_status, count(*) FROM news_article GROUP BY embedding_status ORDER BY embedding_status;"'
```

다른 PowerShell 세션에서 별도 검증 DB 접속값을 지정하는 예:

```powershell
$env:POSTGRES_HOST = 'localhost'
$env:POSTGRES_PORT = '55432'
python -m scripts.backfill_embeddings --dry-run
```

각 실행은 JSON으로 `target_at_start`, `scheduled`, `succeeded`, `failed`, `skipped`, `remaining`을 출력한다. `target_at_start`와 `remaining`은 매번 DB에서 집계하며 고정값을 사용하지 않는다. `--limit`은 시작 시 대상 중 낮은 ID부터 처리할 최대 행 수이고, `--batch-size`는 GMS 호출 묶음 크기다. 성공 시 `embedding`, `embedding_model`, `embedding_status='done'`을 함께 저장하며 기사 내용·카테고리·키워드·기업 연결은 변경하지 않는다. UPDATE 0건은 내용 해시가 바뀌었거나 다른 작업이 임베딩을 채운 경우로 `skipped`에 포함된다.

검증 SQL:

```sql
SELECT count(*) AS remaining
FROM news_article
WHERE embedding IS NULL OR embedding_status IN ('pending', 'failed');

SELECT embedding_status, count(*)
FROM news_article
GROUP BY embedding_status
ORDER BY embedding_status;

SELECT id, url, content_hash, embedding_model, embedding_status,
       vector_dims(embedding) AS embedding_dim
FROM news_article
WHERE embedding IS NOT NULL
ORDER BY id DESC
LIMIT 10;
```

기대 결과는 성공 행의 상태가 `done`, 모델이 스트림과 같은 `text-embedding-3-small`, 차원이 1536인 것이다. 실패 행은 `failed` 대상으로 남고, 동시 변경/완료 행은 기존 최신 값을 보존한다. 전체 백필은 이번 카드에서 실행하지 않았으며 운영자가 dry-run·소량 결과를 확인한 뒤 별도로 시작한다. 검증 DB 컨테이너를 중지할 때 `down -v`는 사용하지 않는다.

### 수집원·기업 사전 준비

`Article.source`는 `news_source.name`에 이미 등록되어 있어야 한다. 수집원 이름은 `naver_news`와 `config/rss_feeds.yaml`의 `rss_*`다. `Article.companies`의 이름도 `company.name`에 등록되어 있어야 매칭 행을 저장한다. 알 수 없는 수집원은 전체 배치를 롤백하고, 등록되지 않은 기업명은 경고를 남기고 해당 연결만 건너뛴다.

DB를 처음 띄운 뒤, 그리고 `config/companies.yaml`을 수정할 때마다 `data/`에서 다음을 실행한다.

```bash
python -m storage.seed
```

- `news_source`: `naver_news`와 `config/rss_feeds.yaml`의 피드를 반영한다 (`common/sources.py`).
- `company`: `config/companies.yaml`의 `name`, `aliases`를 반영한다. 없으면 추가하고, 별칭이 바뀌었으면 갱신한다.
- 여러 번 실행해도 결과가 같다. 실행 결과는 `inserted/updated/unchanged` 건수로 로그에 남는다.
- yaml에서 빠진 기업은 삭제하지 않는다(기사–기업 연결이 함께 지워지므로). 경고 로그만 남긴다.
- yaml의 `name`이 비었거나 중복이면 DB에 쓰기 전에 오류로 중단한다.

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
- `--source naver_news --source rss_zdnet`처럼 수집원을 골라 실행할 수 있다.

수집 결과만 확인하고 DB에 저장하지 않으려면 `python -m collector.collect --source naver_news --dry-run`을 실행한다. 결과는 `output/{source}_{timestamp}.json`에 저장된다.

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

## 중복 · 변경 처리 정책 (F604)

저장기는 URL을 자체 정규화하지 않고 A가 전달한 정규화 URL을 UNIQUE 기준으로 사용한다. 제목과 nullable 요약의 JSON 표현에 SHA-256을 계산한다. 해시가 바뀔 때만 기사 제목·요약·해시와 `updated_at`을 갱신하고, 같으면 `updated_at`을 유지한다. 같은 URL이 다른 수집원에서 들어오면 최초 `source_id`와 최초 수집 시각을 보존한다. 기업 연결은 매 저장마다 `ON CONFLICT DO NOTHING`으로 추가하므로 기존 연결을 중복 생성하지 않는다.


## 오류 처리 정책 (F605)

**수집 쪽**

- HTTP 요청은 timeout 10초, 실패 시 1초·2초 간격을 두고 최대 3회 시도한다(네이버·RSS 동일).
- 그래도 실패하면 해당 기업(네이버) 또는 피드(RSS)만 건너뛰고 `CollectStats.errors`에 사유를 남긴다. 나머지 기업·피드는 계속 수집한다.
- RSS 본문이 피드 형식이 아니면 재시도하지 않고 오류로 기록한다.
- URL이나 제목이 없는 항목은 `skipped`로 세고 건너뛴다. 날짜를 해석할 수 없으면 `published_at`을 `collected_at`으로 대체한다.
- `main.py`는 한 수집원이 실패해도 다음 수집원을 실행하고, 설정 파일 누락처럼 수집 단계 전체가 실패한 경우에도 빈 배치로 저장 단계를 호출해 `collect_log`에 `failed`를 남긴다.

**저장 쪽**

저장 배치 도중 오류가 나면 기사와 기업 연결을 모두 롤백한다. DB 연결과 배치 트랜잭션은 각각 최대 3회 시도하되, SQLSTATE상 연결·직렬화·일시 서버 상태 오류만 재시도한다. 제약 위반과 다른 영구 오류는 재시도하지 않는다. 실패 후 별도 연결/트랜잭션으로 `collect_log`를 기록해 롤백의 영향을 받지 않게 한다. 로그에는 최종 `inserted`, `updated`, `unchanged`, `failed`만 반영한다. DB 연결 또는 실패 로그 기록도 불가능하면 애플리케이션 로거에 오류 원인을 남긴다.


## 검증 방법과 결과

### 테스트 실행

`data/`에서 실행한다.

```bash
python -m pytest -q                                   # 단위 테스트 (DB 불필요)
RUN_DB_TESTS=1 python -m pytest -q                    # DB 통합 테스트 포함 (.env의 DB 사용)
```

DB 통합 테스트(`tests/test_repository_integration.py`, `tests/test_seed.py`)는 실행마다 고유한 이름의 수집원·기업·URL을 만들고 끝나면 자신이 만든 행만 지우거나 롤백한다. 기존 데이터는 건드리지 않는다.

| 실행 | 결과 (2026-11-13) |
| --- | --- |
| `python -m pytest -q` | 103 passed, 16 skipped |
| `RUN_DB_TESTS=1 python -m pytest -q` (PostgreSQL 16) | 119 passed |

### 전체 실행 결과

별도 Compose project의 PostgreSQL 16에서 `python main.py --once`를 두 번 실행한 결과(2026-11-13)다.

| 수집원 | fetched | valid | 1회차 | 2회차 | status |
| --- | --- | --- | --- | --- | --- |
| `naver_news` | 620 | 536 | inserted 536 | unchanged 536 | success |
| `rss_etnews` | 30 | 4 | inserted 4 | unchanged 4 | success |
| `rss_zdnet` | 30 | 6 | inserted 6 | unchanged 6 | success |
| `rss_yna_industry` | 120 | 12 | inserted 12 | unchanged 12 | success |

- `naver_news`는 여러 기업 검색에 같은 기사가 걸린 84건을 1건씩으로 합쳤다(`fetched - valid`).
- RSS는 관심 기업이 언급되지 않은 기사를 저장하지 않아 `fetched`보다 `valid`가 작다.
- 저장된 기사 558건의 URL은 모두 달랐고(중복 0건), 2회차에는 새로 저장되거나 갱신된 기사가 없었다.
- 실행 시점에 네이버와 RSS에서 같은 기사가 겹친 사례는 없었다. 수집원이 달라도 같은 URL이면 1행으로 저장되고 최초 수집원이 유지되는 동작은 DB 통합 테스트로 확인했다.

### 저장 모듈 통합 검증 (`verify_storage`)

테스트 DB에 접속하도록 `.env` 값을 설정한 뒤 `data/`에서 다음 명령으로 실제 PostgreSQL 통합 시나리오를 실행한다. 이 검증은 고유 URL의 합성 데이터와 고유 기업명을 사용하며 기존 기사·기업·볼륨을 삭제하지 않는다.

```bash
python -m scripts.verify_storage
```

검증 쿼리는 [`scripts/verify.sql`](scripts/verify.sql)의 7~9번이다. 기사·기업 연결 및 시간은 KST로 표시하며, URL/연결 중복 쿼리는 결과가 0행이어야 한다.

#### 최초 검증 기록 (2026-11-06)

검증은 PostgreSQL 16에서 기존 Compose/init.sql을 사용해 별도 Compose project `news-storage-ticket-verify`와 별도 named volume `news-storage-ticket-verify_pgdata`로 실행했다. 기본 `pgdata` 볼륨은 사용하거나 삭제하지 않았다. `python -m scripts.verify_storage`는 고유 ID `4790b6f22be34c9595b8cd8c30471bf2`인 합성 샘플을 만들었다.

| 시나리오 | 실제 결과 |
| --- | --- |
| 최초 기사와 기업 연결 저장 | `inserted=1`, `updated=0`, `unchanged=0`, `failed=0`; 처음 전달한 요약·언론사 `None`이 SQL에서 NULL이고, 기사와 기업 연결 1건 확인 |
| 동일 배치 3회 반복 | 매회 `unchanged=1`; 세 번 모두 `updated_at`은 계속 NULL |
| 제목·요약 변경 | `updated=1`; 변경된 두 필드 저장 및 `updated_at=2026-11-06 17:40:25.539327` 확인 |
| 같은 기사에 두 번째 기업 연결 | `unchanged=1`; 기사 1건의 연결 기업 수 2 확인 |
| DB 트리거 강제 오류로 2건 배치 실패 | 반환 `inserted=0`, `updated=0`, `unchanged=0`, `failed=2`; 두 기사 모두 롤백됨. 별도 `collect_log`에는 `status=failed`, `inserted=0`, `updated=0`, `unchanged=0`, `failed=2`와 오류 원인이 기록됨 |
| 중복 확인 SQL | 중복 URL 0건, 중복 기사–기업 연결 0건 |

`scripts/verify.sql` 전체를 검증 DB에서 실행했다. 결과에는 `naver_news` 기사와 두 기업 연결, 발행 시각 `2026-11-06 17:40:25.018540` KST 및 갱신 시각이 표시됐고, 강제 오류 로그가 최상단에 `failed=2`로 나왔다. URL 중복과 기사–기업 연결 중복은 각각 0행이었다. 실행 스크립트의 전체 assertion도 통과했다. 당시 Python 테스트 결과는 `51 passed`였다. 2026-11-13 저장 모듈 upsert·`collect_log` 구현 후 다시 실행했을 때도 `verify_storage`의 21개 확인 항목이 모두 통과했다.

## B-06 통합 검증 및 유사 기사 조회

### 격리된 환경과 기존 스키마 migration

검증은 별도 Compose 프로젝트 `news-b06-verify`에서 한다. `docker-compose-verify.yml`은 운영 네트워크와 분리된 `news-b06-verify-network`를 쓰고, PostgreSQL 볼륨 이름을 `B06_PGDATA_VOLUME`(기본 `news-b06-verify_pgdata`)으로 정한다. 프로젝트명을 따로 지정하면 `news-b06-verify_pgdata`처럼 별도 named volume이 생기므로 기본 `pgdata`는 건드리지 않는다. 2026-11-13 검증은 이전 스키마 전용 볼륨 `news-b06-verify_legacy_pgdata`를 썼고, 아래 명령도 같은 값을 지정한다.

`POSTGRES_INIT_SQL`에 `postgres/fixtures/pre_b04_init.sql`을 지정해 B-04 이전 스키마로 새 검증 볼륨을 초기화하고, `postgres/fixtures/b06_legacy_row.sql`로 migration 전 보존 확인용 기사 한 건을 넣는다.

검증 전용 `data/.env`를 준비하고 DB 자격 증명은 검증 DB 값으로 설정한다. 다음 명령은 호스트 포트와 초기화 SQL을 지정하고, 컨테이너를 만들기 전에 해석된 DB volume·network 이름을 출력한다. 출력 이름이 `news-b06-verify`로 시작하는지 확인한 뒤 진행한다.

```powershell
cd data
$env:POSTGRES_PORT = '55432'
$env:KAFKA_HOST_PORT = '19092'
$env:FLINK_UI_PORT = '18081'
$env:POSTGRES_HOST = 'localhost'
$env:KAFKA_BOOTSTRAP_SERVERS = 'localhost:19092'
$env:POSTGRES_INIT_SQL = './postgres/fixtures/pre_b04_init.sql'
$env:B06_PGDATA_VOLUME = 'news-b06-verify_legacy_pgdata'
$compose = @('-p', 'news-b06-verify', '--env-file', '.env', '-f', 'docker-compose.yml', '-f', 'docker-compose-kafka.yml', '-f', 'docker-compose-flink.yml', '-f', 'docker-compose-verify.yml')
$resolved = docker compose @compose config --format json | ConvertFrom-Json
$resolved.volumes.pgdata.name
$resolved.networks.news-pipeline.name
docker compose @compose up -d postgres
Get-Content -Raw postgres/fixtures/b06_legacy_row.sql | docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
Get-Content -Raw postgres/migrations/002_enrichment.sql | docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
# 멱등성 확인: 같은 migration을 다시 적용한다.
Get-Content -Raw postgres/migrations/002_enrichment.sql | docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT url, embedding_status, embedding IS NULL AS vector_is_null FROM news_article WHERE url = ''https://pipeline-test.invalid/b06/migration-survivor'';"'
```

migration 전 스키마로 만든 survivor 행이 남아 있고, migration 후 `embedding_status=pending`, 벡터 NULL이어야 한다. 이것은 기존 스키마 migration 확인이다. 새 DB의 `postgres/init.sql` 자동 초기화는 별도 빈 볼륨에서 검증해야 하며 두 결과를 구분해 기록한다.

### Flink/Kafka/PostgreSQL 시나리오

migration 후 시드, 전체 검증 스택 시작, Job 제출, RUNNING 확인 순서로 진행한다. Job의 Kafka source는 처음에 `latest`부터 읽으므로 RUNNING 전에는 테스트 메시지를 발행하지 않는다.

```powershell
python -m storage.seed
docker compose @compose up -d --build
docker compose @compose exec jobmanager /opt/flink/bin/flink run -d -py /opt/flink/usrlib/consumer/job.py
do { $overview = Invoke-RestMethod http://localhost:18081/jobs/overview; Start-Sleep -Seconds 2 } until (($overview.jobs | Where-Object state -eq 'RUNNING').Count -gt 0)
$overview.jobs | Select-Object name, state, jid
$jobId = ($overview.jobs | Where-Object state -eq 'RUNNING' | Select-Object -First 1).jid
do { $checkpoints = Invoke-RestMethod "http://localhost:18081/jobs/$jobId/checkpoints"; if ($checkpoints.counts.completed -lt 1) { Start-Sleep -Seconds 2 } } until ($checkpoints.counts.completed -gt 0)
$checkpoints.counts
python -m scripts.send_test_messages --b06-phase baseline --run-id verify-001
docker compose @compose exec -T kafka kafka-console-consumer --bootstrap-server kafka:29092 --topic news.dlq --from-beginning --timeout-ms 5000 | Select-String 'b06-verify-001'
docker compose @compose logs --since 3m taskmanager | Select-String 'pipeline-test.invalid/b06/verify-001|article_id'
```

baseline은 깨진 JSON, 필수 `title` 누락, 정상 기사, 같은 URL·내용 반복을 보낸다. DLQ에서 parse/schema 오류 원본이 각각 확인되고 정상 기사는 한 행이어야 한다. `scripts/verify.sql`로 baseline `embedding_fingerprint`를 기록한 다음 기업 추가를 실행한다. 삼성전자·카카오 연결이 각각 한 건이고, 성공한 임베딩 fingerprint는 유지되어야 한다. 유사도 후보 6개도 보낸다.

```powershell
python -m scripts.send_test_messages --b06-phase company-add --run-id verify-001
python -m scripts.send_test_messages --b06-phase similarity-candidates --run-id verify-001
```

임베딩 실패 분기는 baseline에서 실제 GMS 임베딩이 성공해 벡터가 있을 때 확인한다. `docker-compose-no-gms.yml`은 검증 TaskManager의 GMS 키만 비우는 override다. 이를 적용해 TaskManager를 다시 만들고 Job이 복구된 뒤 내용 변경을 보낸다. 기사 내용은 갱신되고 이전 vector/model은 NULL, 상태는 `failed`여야 한다. 확인 후 기본 Compose 설정으로 TaskManager를 되돌린다.

```powershell
$composeNoGms = $compose + @('-f', 'docker-compose-no-gms.yml')
docker compose @composeNoGms up -d --force-recreate taskmanager
do { $overview = Invoke-RestMethod http://localhost:18081/jobs/overview; Start-Sleep -Seconds 2 } until (($overview.jobs | Where-Object state -eq 'RUNNING').Count -gt 0)
python -m scripts.send_test_messages --b06-phase content-update --run-id verify-001
docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT title, embedding_status, embedding IS NULL AS vector_is_null, embedding_model FROM news_article WHERE url = ''https://pipeline-test.invalid/b06/verify-001/state'';"'
docker compose @compose up -d --force-recreate taskmanager
```

DB 복구 분기는 테스트 URL에서만 SQLSTATE `40001`을 일으키는 `scripts/b06_install_transient_failure.sql`을 쓴다. 메시지를 보내기 전에 Flink REST checkpoint 통계에서 완료 checkpoint를 확인한다. db-recovery 메시지를 보내고 로그에서 transient failure와 재시작을 확인하면 바로 trigger를 제거한다. Job이 RUNNING으로 돌아온 뒤, 메시지를 다시 보내지 않아도 URL 행 하나가 저장됐는지 확인한다.

```powershell
Get-Content -Raw scripts/b06_install_transient_failure.sql | docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
python -m scripts.send_test_messages --b06-phase db-recovery --run-id verify-001
docker compose @compose logs --since 2m taskmanager | Select-String 'B-06 temporary sink failure|Restarting|checkpoint'
Get-Content -Raw scripts/b06_remove_transient_failure.sql | docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose @compose exec jobmanager sh -c 'curl -fsS http://localhost:8081/jobs/overview'
```

검증 DB 백필은 전체 실행하지 않는다. dry-run으로 실제 대상 수를 확인하고, GMS가 준비된 경우에만 `--limit 5`를 실행한다. GMS가 없으면 DB dry-run과 fake-client 단위 테스트를 구분해 기록한다. 잔여 수는 `scripts/verify.sql`로 확인한다. 유사 기사 SQL은 기준 기사를 제외하고, 같은 `embedding_model`이면서 `embedding_status=done`인 기사 중 `embedding <=> 기준.embedding` 오름차순 상위 5개를 조회한다. 후보가 부족하면 실제 반환 건수를 기록한다.

```powershell
python -m scripts.backfill_embeddings --dry-run
python -m scripts.backfill_embeddings --limit 5
# scripts/verify.sql에서 B-06 run id로 바꿔 잔여 수와 유사 기사 SQL을 실행한다.
```

### 실행 결과와 F701~F705

실제 격리 통합 실행 결과는 아래 두 절에 정리했다. 요구사항별 최종 판정은 F701·F702가 [2026-11-13 실제 격리 통합 실행 결과](#2026-11-13-실제-격리-통합-실행-결과), F703~F705가 [2026-11-13 GMS 임베딩 검증 결과](#2026-11-13-gms-임베딩-검증-결과)의 표다.

명세(PDF)에서 본문이 필수인지는 확인하지 못했고, A 계약은 summary null을 허용한다. 이 차이와 임베딩 실패 처리 방식(failed 후 backfill)을 팀과 맞춰야 한다.

Docker 실행 전에 로컬에서 확인한 결과:

- 관련 pytest 55개 통과 (backfill, B-04 Sink, embedding, B-02 routing, B-03 state).
- B-06 baseline/company-add/similarity-candidates/content-update/db-recovery 메시지 생성기를 각각 dry-run으로 실행해 parse/schema/정상 분류를 확인했다.
- 격리 Compose 설정 검사(`docker compose config`)는 exit 0이었다.

### 2026-11-13 실제 격리 통합 실행 결과

Compose 프로젝트는 `news-b06-verify`, 전용 네트워크는 `news-b06-verify-network`, PostgreSQL 호스트 포트는 `55432`, Flink UI는 `18081`, Kafka 호스트 포트는 `19092`였다. PostgreSQL은 `B06_PGDATA_VOLUME`으로 지정한 전용 볼륨 `news-b06-verify_legacy_pgdata`를 사용했다. 기존 저장소 `pgdata`는 보존했다. 이전 시도에서 만들어진 `news-b06-verify_pgdata` 볼륨은 쓰지 않고 삭제하지도 않았다. 테스트 `.env`의 비밀값은 출력하지 않았다.

이전 스키마 DB에서 migration-survivor fixture 1행을 확인하고 `002_enrichment.sql`을 두 번 적용했다. 두 번 모두 성공했고, 두 번째 실행은 기존 vector 확장·컬럼·인덱스를 건너뛰었다. fixture 행은 계속 존재하고 `embedding_status=pending`, vector NULL이었다. Flink 컨테이너에서 PostgreSQL 인증과 `current_database()`, 사용자, vector 확장 조회도 성공했다. 이는 신규 DB init 성공과 구분되는 기존 스키마 migration 결과다.

Flink 최초 Job 제출은 전용 checkpoint volume의 소유권 문제로 실패했다. 격리 volume의 소유권을 Flink 사용자로 맞춘 뒤 Job `d2cdce86349912bacdba2ed9ecf693f5`를 제출해 `RUNNING`과 첫 완료 checkpoint를 확인했다. B-06 Job은 PyFlink `SinkFunction` 하위 클래스 대신 DB 저장을 실행하는 동기 map 연산자를 사용한다. PostgreSQL 저장 오류는 연산자 밖으로 전파되어 Flink 재시작을 일으킨다.

| 단계 | 실제 결과 |
| --- | --- |
| baseline, `verify-001` | 깨진 JSON은 `error_type=parse`, title 누락은 `error_type=schema`로 DLQ에 도착했다. 정상 기사는 DB에 저장됐다. PowerShell base64 파이프 시험이 일부 입력을 중복 발행해 DLQ 각 유형은 2개씩 관찰됐지만, 정상 URL은 단일 행이다. |
| duplicate/company-add | 동일 URL 기사 1행을 유지했고 기업 연결은 삼성전자·카카오 2개였다. 전체 URL 중복 및 기사-기업 중복 연결은 각각 0개였다. GMS가 없어 유효 벡터 지문 보존은 확인하지 못했다. |
| content-update | 최신 제목·요약이 저장되고 상태는 `failed`, vector는 NULL이었다. 이전에도 vector가 NULL이었으므로 기존 벡터 제거 동작은 미검증이다. |
| DB 일시 오류 | 완료 checkpoint 이후 테스트 URL만 SQLSTATE `40001`을 발생시키는 trigger를 설치했다. TaskManager에서 DB 재시도 3회와 task 실패/재시작을 확인하고 trigger를 제거했다. 메시지를 다시 발행하지 않았는데 recovery URL 행 1개가 저장됐다. Job은 `RUNNING`; checkpoint API는 `restored=3`, `completed=37`을 보고했다. |

최종 SQL에서 state URL 1행, recovery URL 1행, 전체 중복 URL 0개, 중복 기업 연결 0개를 확인했다. GMS 키가 없어서 두 기사 모두 `failed`와 NULL vector였다. 컨테이너에서 `python -m scripts.backfill_embeddings --dry-run` 결과는 `target_at_start=3`, `scheduled=3`, `remaining=3`이었다. API 호출을 피하려고 `--limit 5`는 실행하지 않았다. 완료 벡터는 0개였고 동일 모델 cosine 거리 쿼리는 기준 vector가 없어 실제 반환 0행이었다. 따라서 실제 임베딩 생성, 기존 vector 유지·초기화, 백필 저장, 유사도 순위는 미검증이다. SQL 재현 파일은 `scripts/b06_actual_results.sql`이다.

재현 메시지는 PowerShell 문자열 파이프의 재인코딩을 피하도록 `scripts/publish_b06_phase.py`가 원시 bytes를 Docker stdin으로 보낸다. 검증 환경을 다시 구성한 뒤 같은 PowerShell 세션(`$compose` 정의 후)에서 다음 명령을 사용한다.

```powershell
python -m scripts.publish_b06_phase --phase baseline --run-id verify-001
python -m scripts.publish_b06_phase --phase company-add --run-id verify-001
python -m scripts.publish_b06_phase --phase content-update --run-id verify-001
python -m scripts.publish_b06_phase --phase db-recovery --run-id verify-001
Get-Content -Raw scripts/b06_actual_results.sql | docker compose @compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

| 요구사항 | 최종 판정 |
| --- | --- |
| F701 | 충족: 격리 Kafka에 테스트 메시지를 발행하고 DLQ 결과를 확인했다. |
| F702 | 충족: Flink RUNNING, parse/schema DLQ, 정상 DB 저장, URL UPSERT, 회사 연결, checkpoint 복구를 확인했다. |

이 실행에는 GMS 키가 없어 F703~F705는 확인하지 못했다. 이 세 항목의 최종 판정은 아래 GMS 임베딩 검증 결과의 표다.

재현 가능한 런타임 문제도 해결했다. Flink 이미지에 `python-is-python3`를 추가해 `python` 명령을 제공했고, 오래된 pip에서 지원하지 않는 pip 옵션을 제거했다. checkpoint 오류는 검증 volume의 소유권을 Flink UID로 조정해 해결했다. 기존 pgdata와 다른 Compose 프로젝트는 수정하지 않았다.

### 2026-11-13 GMS 임베딩 검증 결과

기존 격리 프로젝트 `news-b06-verify`를 재사용했다. Compose 해석 및 컨테이너 inspect에서 PostgreSQL 대상은 `news_b06_verify`/`b06_verify`, 마운트는 `news-b06-verify_legacy_pgdata -> /var/lib/postgresql/data`, 호스트 포트는 `55432`로 확인했다. 기본 `pgdata`는 사용하거나 초기화하지 않았다. `GMS_API_KEY`, `GMS_BASE_URL` 값은 출력하지 않고 `.env`, Compose 유효 설정, 컨테이너 전달 여부만 확인했다.

먼저 no-GMS override 없이 JobManager와 TaskManager를 재생성했다. 새 Job `88b88fcae0d310c7bcefddcdbb74002f`를 제출해 `RUNNING`과 첫 완료 checkpoint를 확인한 후에만 새 run id `gms-verify-001` 메시지를 보냈다.

| 검증 | 실제 결과 |
| --- | --- |
| 최초 정상 기사 | `embedding_status=done`, `vector_dims=1536`, model `text-embedding-3-small`; 지문 `6d35d06a179af7e91dc5564c79c8bf67`. |
| 기업만 추가 | `삼성전자`, `카카오` 연결 2개. 추가 전후 vector 지문이 모두 `6d35d06a179af7e91dc5564c79c8bf67`로 동일했다. |
| no-GMS 내용 변경 | TaskManager에만 `docker-compose-no-gms.yml`을 적용. 변경 제목·요약이 저장되고 상태 `failed`, vector NULL, model NULL이었다. 이로써 기존 유효 vector 제거를 실제 확인했다. |
| GMS 복구 및 backfill | 정상 Compose로 JobManager·TaskManager를 재생성하고 Job을 다시 제출했다. dry-run: 시작 대상 4, 예약 4, 잔여 4. `--limit 5`: 시작 대상 4, 성공 4, 실패 0, 동시 변경 건너뜀 0, 종료 잔여 0. 변경 기사는 `done`, vector 1536차원, model `text-embedding-3-small`로 복구됐다. 최종 지문은 `2a90a936a358e3eb9418571c327c2bd8`이다. |
| 유사 기사 | 검증용 후보 6건이 같은 model의 완료 vector로 저장됐다. 기준 기사 자신을 제외한 cosine distance 오름차순 상위 5건은 `verify-001/state` 0.0473528358, `verify-001/db-recovery` 0.5077263741, `similarity/6` 0.5134834075, `similarity/1` 0.5174708709, `similarity/2` 0.5322014430이었다. 실제 5행을 반환했다. |

실제 SQL 재현 파일은 `scripts/b06_actual_results.sql`이다. 백필은 시작 시점의 실제 대상 4건만 처리했으며 기존 기사 전체 백필은 실행하지 않았다. 후보 추가 후 전체 완료 vector는 같은 모델 10건, 잔여 대상은 0건이었다.

요약이 없는 기사에 대한 명세 해석은 임베딩 성공 결과와 별도로 둔다. 현재 A 계약에는 별도 본문 필드가 없고 `summary=null`을 허용한다. 따라서 본문이 없는 메시지를 파싱·처리할 수 있으며 `embedding_text(title, summary)`는 제목을 대체 입력으로 사용한다. 과제 명세서(PDF)만으로는 본문·요약이 필수인지 확인할 수 없었다는 판단은 그대로다. 이번 GMS 검증 메시지는 요약이 있는 기사였으므로 제목 대체 임베딩 자체를 실측한 것은 아니다.

| 요구사항 | 갱신 판정 |
| --- | --- |
| F703 검증·가공·임베딩 | 충족: 성공 vector, 기업 추가 시 지문 유지, no-GMS 변경 실패 시 이전 vector 제거, backfill 복구까지 확인. |
| F704 PostgreSQL/pgvector 저장 | 충족: 1536차원 vector/model/status 저장, 기사와 기업 연결, 실패 후 backfill 반영을 검증했다. |
| F705 통합 검증·유사 기사 | 충족: 격리 Kafka/Flink/PostgreSQL, checkpoint 준비, 정상·no-GMS 전환, backfill, 동일 모델 cosine top-5를 확인했다. |

최종 상태: no-GMS override 없이 Compose를 적용했고 Job `88b88fcae0d310c7bcefddcdbb74002f`는 `RUNNING`, 완료 checkpoint 1개 이상이다. 검증용 서비스는 그대로 두었다.

## 기업 뉴스 수집 DAG (Airflow → HDFS · Kafka)

`news_collect` DAG가 주기적으로 기사를 한 번 수집해, 같은 메시지를 두 곳에 쓴다. DB 저장은 Kafka를 읽는 Flink Job이 맡는다.

```txt
Airflow news_collect (10분마다)
  └─ producer.news_batch.run_news_batch()
       ├─ Kafka 연결 · news.raw 토픽 확인   (없으면 수집 전에 실패)
       ├─ 같은 실행의 HDFS 원본이 이미 있으면 (재시도) 수집하지 않고 그 원본을 그대로 Kafka로 다시 보냄
       ├─ collector.collect()               수집원마다 한 번 (네이버 뉴스 · RSS)
       ├─ HDFS /raw/news/dt=YYYY-MM-DD/news_HHMMSS.jsonl   원본 (한 줄에 news.raw 메시지 하나)
       │    (같은 폴더 임시 파일 .news_HHMMSS.jsonl.tmp-* 에 다 쓴 뒤 rename)
       └─ Kafka news.raw                     → Flink Job → PostgreSQL
```

| 항목 | 위치 · 값 |
| --- | --- |
| DAG | `airflow/dags/news_collect_dag.py` (`news_collect`, 태스크 `collect_news`) |
| 실제 처리 | `producer/news_batch.py` (`python -m producer.news_batch`로 단독 실행 가능) |
| 주기 | `NEWS_COLLECT_SCHEDULE` (기본 `*/10 * * * *`, `none`이면 수동 실행만) |
| HDFS 경로 | `RAW_NEWS_ROOT` (기본 `/raw/news`) 아래 날짜 폴더, 파일 이름은 실행 구간 끝 시각 (한국 시간) |
| Kafka | `NEWS_BATCH_KAFKA_BOOTSTRAP` (기본 `kafka:29092`), 토픽 `KAFKA_TOPIC_NEWS` (기본 `news.raw`) |
| 네이버 키 | `.env`의 `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` (없으면 RSS만 수집) |

- 수집원 일부만 실패하면 나머지는 저장 · 전송하고, 결과(XCom)에 수집원별 건수와 오류를 남긴다.
- 모든 수집원 실패, HDFS 저장 실패, Kafka 연결 · 전송 실패는 태스크 실패로 끝나고 2분 뒤 최대 2번 재시도한다.
- 재시도는 다시 수집하지 않는다. 같은 실행 시각의 HDFS 원본이 있으면 그 파일의 줄을 그대로 다시 보내므로, 한 실행에서 Kafka로 나간 메시지는 항상 HDFS 원본과 같다 (XCom `reused_raw: true`). 원본이 깨져 있으면 덮어쓰지 않고 실패한다.
- 원본은 같은 폴더의 임시 파일(`.news_HHMMSS.jsonl.tmp-*`)에 다 쓴 뒤 최종 경로로 rename한다. WebHDFS 업로드가 중간에 끊기면 그때까지 받은 내용으로 파일이 닫혀 남을 수 있는데, 이 파일은 임시 경로에만 남는다. 그래서 재시도가 잘린 원본을 완성본으로 알고 재사용하지 않고, 원본이 없으니 새로 수집한다. 실패한 임시 파일은 지우고, 지우지 못해도 점으로 시작해 읽히지 않는다. rename 때 최종 경로에 이미 파일이 있으면 덮어쓰지 않고 실패한다 (다음 재시도가 그 파일을 재사용).
- 전송은 at-least-once다. 재시도하면 이미 전달된 메시지도 다시 보낸다. 메시지 key가 `article_id`이고 Flink Sink가 URL 기준 upsert · 기업 연결 `ON CONFLICT DO NOTHING`으로 저장해서 DB에 중복이 생기지 않는다 ([B-04 Sink](#postgresql-pgvector-sink-b-04)).
- 운영 서버의 `news-collector`(루트 compose `news` 프로필, DB 직접 저장)와 같은 네이버 키로 함께 켜면 네이버 호출량이 두 배가 된다.

**실행 순서.** 아래 8회차 배치의 [실행 순서](#실행-순서) 1~4단계(`.env` · 뉴스 DB · 네트워크 · Airflow 시작)에 더해 HDFS와 Kafka를 띄운다.

```bash
docker compose -f docker-compose-hdfs.yml up -d
docker compose -f docker-compose-kafka.yml up -d kafka
docker compose -f docker-compose-kafka.yml run --rm kafka-init    # news.raw · news.dlq 토픽 생성
docker compose -f docker-compose-batch.yml up -d --build          # Airflow 이미지에 confluent-kafka · feedparser 추가됨

B="docker compose -f docker-compose-batch.yml exec airflow-scheduler"
$B airflow dags unpause news_collect                 # 10분마다 실행
$B airflow dags trigger news_collect                 # 바로 한 번
$B airflow dags list-runs -d news_collect            # state가 success인지 확인
docker compose -f docker-compose-hdfs.yml exec namenode hdfs dfs -ls -R /raw/news
```

## 8회차 일별 뉴스 배치 (Airflow + Spark)

입출력 형식, 집계 규칙, 재실행 정책은 [`docs/batch-contract.md`](docs/batch-contract.md)를 기준으로 한다. 이 절은 기획, 실행 방법, 검증 결과만 정리한다.

### 기획

6·7회차 파이프라인은 기사를 실시간으로 쌓기만 하므로, 하루 동안 어떤 기업이 어떤 주제로 뉴스에 많이 나왔는지는 한눈에 보이지 않는다. 8회차 배치는 이 데이터를 **하루 단위로 집계해 결과 테이블과 PDF 리포트**로 남긴다.

- **서비스에서의 쓰임:** 기업 페이지에 보여 줄 "최근 뉴스 동향"(기사 수, 카테고리 비중, 자주 나온 키워드)의 원천 데이터다. 지원자는 관심 기업이 요즘 실적·채용·투자 중 어떤 이유로 기사에 나오는지를 숫자로 확인할 수 있다.
- **집계 결과:** `news_stat_daily` 한 테이블. 날짜마다 전체 합계 1행(`company_id` NULL)과 기사가 있는 기업마다 1행을 저장한다. 값은 기사 수, 카테고리별 기사 수, 반복 키워드 상위 10개, 스킬 언급 상위 10개다.
- **리포트:** 날짜별 PDF 한 개. 앞부분은 그날 집계(표 + 차트)와 입력·결과 대조이고, 새 쪽에서 시작하는 뒷부분은 전날·전주 비교와 GMS AI 해설이다(F806). 전체 쪽 수는 내용 양에 따라 달라진다.
- **범위:** 입력 테이블(`news_article`, `article_company`, `company`)은 읽기만 한다. 배치는 기사 데이터를 고치거나 지우지 않는다.

### 처리 흐름

```txt
Airflow DAG news_stat_daily (매일 01:00 KST, 전날 하루 처리)
  1. check_input          처리일 → KST 00:00~24:00(UTC 범위) 계산, 입력 건수 로그
  2. aggregate_and_save   spark-submit news_daily.py → news_stat_daily 날짜 단위 교체 (한 트랜잭션)
  3. report               python -m report.daily_report --run-date <처리일> → PDF
```

| 작업 | 실패하면 | 재시도 |
| --- | --- | --- |
| `check_input` | 날짜 형식 오류는 바로 실패, DB 접속 오류는 재시도 | 5분 간격 2번 (총 3번 시도) |
| `aggregate_and_save` | 트랜잭션 rollback으로 이전 결과가 그대로 남음 | 같음 |
| `report` | 합계 행이 없으면 exit 1. 이전 PDF는 교체 전이라 그대로 남음 | 같음. DB 결과는 다시 계산하지 않음 |

- 스케줄 실행은 `data_interval_end`(KST) 전날을 처리하므로, 재시도하거나 늦게 시작해도 처리일이 바뀌지 않는다. `catchup=False`, `max_active_runs=1`, 실행 시간 상한은 60분이다.
- 수동 실행은 `--conf '{"stat_date": "YYYY-MM-DD"}'`가 필수다.
- 같은 날짜를 다시 실행하면 그 날짜 행을 지우고 다시 넣는다(DELETE + INSERT, 한 트랜잭션). PDF는 `.tmp`에 쓴 뒤 교체한다.

### 폴더 구성

과제 예시는 배치 코드를 `batch/` 폴더 하나에 모으지만, 이 레포는 기존 `data/` 모듈 구조에 맞춰 역할별로 나눴다.

| 역할 | 위치 |
| --- | --- |
| 실행 환경 (compose · 이미지) | `docker-compose-batch.yml`, `airflow/Dockerfile`, `airflow/requirements.txt` |
| DAG | `airflow/dags/news_stat_daily.py` |
| Spark Job | `spark/jobs/news_daily.py`, `spark/jobs/news_daily_db.py` |
| 결과 테이블 DDL | `postgres/init.sql`(새 DB), `postgres/migrations/003_news_stat_daily.sql`(기존 DB) |
| 리포트 · 기간 비교 · AI 해설 | `report/` |
| 계약 문서 | `docs/batch-contract.md` |
| 통합 검증 | `tests/batch/` (인수 기준, 결과, 컨테이너 안 검증 스크립트, 격리 fixture compose) |

컨테이너에서는 `report/`, `common/`, `storage/`, `config/categories.yaml` 등 배치에 필요한 주요 모듈을 `/opt/news-batch/data` 아래에 읽기 전용으로 마운트한다. 전체 목록은 `docker-compose-batch.yml`의 `volumes`에 있다. PDF는 named volume `batch-reports`(`/opt/airflow/reports`)에 저장한다.

### 실행 순서

`data/`에서 실행한다. 아래 명령은 Git Bash 기준이다.

**1. `.env` 준비.** `.env.example`의 `batch (8회차)` 항목을 참고한다. 뉴스 DB 접속값(`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`)과 `NEWS_BATCH_METADATA_PASSWORD`, `NEWS_BATCH_WEBSERVER_SECRET_KEY`는 필수이고, 비어 있으면 compose가 시작 전에 중단한다. 컨테이너는 뉴스 DB에 `postgres:5432`로 접속하며, `.env`의 `POSTGRES_HOST`(호스트용 `localhost`)는 쓰지 않는다.

**2. 뉴스 DB와 결과 테이블.** 새 DB는 `init.sql`이 `news_stat_daily`까지 만든다. 이미 데이터가 있는 DB에는 migration 003을 한 번 적용한다(여러 번 실행해도 안전).

```bash
docker compose up -d postgres
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < postgres/migrations/003_news_stat_daily.sql
```

**3. 네트워크.** 배치 compose는 외부 네트워크 두 개를 쓴다. `news-pipeline`은 기본 `docker-compose.yml`이 만들고, Spark 통신용 `wekey-net`은 없으면 한 번 만든다.

```bash
docker network inspect wekey-net >/dev/null 2>&1 || docker network create wekey-net
```

**4. Airflow · Spark 시작.**

```bash
docker compose -f docker-compose-batch.yml up -d --build
docker compose -f docker-compose-batch.yml ps     # webserver · scheduler · spark-master · spark-worker가 healthy
```

| 화면 | 주소 |
| --- | --- |
| Airflow | http://localhost:8080 (`NEWS_BATCH_AIRFLOW_PORT`) |
| Spark master | http://localhost:8082 (`NEWS_BATCH_SPARK_MASTER_PORT`) |
| Spark worker | http://localhost:8083 (`NEWS_BATCH_SPARK_WORKER_PORT`) |

Airflow 화면에 로그인하려면 계정을 한 번 만든다(`airflow users create --role Admin ...`). 아래 CLI 실행에는 계정이 필요 없다.

**5. 실행.** DAG는 일시정지 상태로 등록된다. unpause하면 01:00 KST 스케줄로 돌고, 특정 날짜는 수동으로 실행한다.

```bash
B="docker compose -f docker-compose-batch.yml exec airflow-scheduler"
$B airflow dags unpause news_stat_daily
$B airflow dags trigger news_stat_daily --conf '{"stat_date": "2026-11-26"}'
$B airflow dags list-runs -d news_stat_daily       # state가 success인지 확인
```

**6. PDF 꺼내기.**

```bash
mkdir -p output/reports
docker compose -f docker-compose-batch.yml cp \
  airflow-scheduler:/opt/airflow/reports/daily_report_20261126.pdf output/reports/
```

중지할 때는 `docker compose -f docker-compose-batch.yml down`을 쓴다. `-v`를 붙이면 Airflow 실행 기록과 PDF volume이 지워진다.

### 리포트 단독 실행

Airflow 없이 호스트에서 `news_stat_daily`만으로 PDF를 만들 수 있다. 리포트 코드를 고치거나 기간 비교를 확인할 때 쓴다.

```bash
pip install -r requirements.txt
python -m report.daily_report --run-date 2026-11-20   # 빼면 전날(KST)
# → output/reports/daily_report_20261120.pdf
```

배치를 돌리지 않고 확인하려면 개발용 샘플 행을 넣는다. 두 파일 모두 날짜 단위로 지우고 다시 넣으므로 여러 번 실행해도 된다. `python -m storage.seed`로 기업 시드를 먼저 넣어야 기업별 행이 들어간다.

```bash
for f in news_stat_daily_sample news_stat_daily_period_sample; do
  docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    < postgres/fixtures/$f.sql
done
```

| 샘플 | 날짜 | 확인할 것 |
| --- | --- | --- |
| `news_stat_daily_sample.sql` | 11/20 정상, 11/21 빈 입력 | 그날 집계 표 · 차트, "수집된 기사가 없습니다" |
| `news_stat_daily_period_sample.sql` | 11/07~11/19, 11/12 없음 | 기간 비교의 전날 · 전주 비교, 11/12가 "데이터 없는 날"로 빠지는지 |

### 리포트 구성

| 부분 | 내용 |
| --- | --- |
| 그날 집계 (첫 쪽부터) | 처리 기간, 요약, 입력·결과 대조(일치/불일치), 카테고리별 기사 수, 기업별 상위 10곳, 반복 키워드, 스킬 언급 |
| 기간 비교 (새 쪽부터) | 14일 기사 수 추이, 전날 대비(전체 · 카테고리), 전주 대비 하루 평균(전체 · 카테고리 · 변화 큰 기업 5곳), 키워드 순위 진입 · 이탈, AI 해설 |

- 배치가 돌지 않은 날(합계 행 없음)은 0으로 치지 않고 평균에서 뺀다. 기사가 0건인 날은 0으로 센다.
- 대조가 맞지 않으면 PDF에 빨간색 "불일치"로 표시하고 경고 로그를 남긴다. 작업 자체는 성공으로 끝난다.

### AI 해설 설정 (F806)

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `GMS_API_KEY` | 없음 | 임베딩과 같은 키. 없으면 해설 없이 PDF만 만든다 |
| `GMS_BASE_URL` | `https://gms.ssafy.io/gmsapi/api.openai.com/v1` | `/responses`는 코드가 붙인다. 끝에 `/responses`를 넣지 않는다 |
| `GMS_CHAT_MODEL` | `gpt-6-luna` | Responses API 모델 |
| `REPORT_COMMENTARY` | `on` | `off`면 GMS를 호출하지 않는다 |
| `REPORT_DIR` | `output/reports` | PDF 폴더. 컨테이너에서는 `/opt/airflow/reports` |
| `REPORT_FONT_PATH` | 자동 탐색 | 한글 TTF. 비우면 NanumGothic(Linux) → Windows 나눔고딕 · 맑은고딕 순. 컨테이너는 `fonts-nanum`을 쓰므로 `.env`에 Windows 경로를 넣지 않는다 |

- 모델에는 비교 결과 숫자만 JSON으로 넘긴다(기사 원문 없음). 리포트 1번에 GMS 1번 호출, 출력 상한 1,200토큰이다.
- 키 없음, 꺼짐, timeout, API 오류, 잘린 응답이면 기간 비교 부분에 이유만 적고 리포트는 성공한다. timeout · 429 · 5xx만 한 번 더 시도한다.
- Airflow 실행에서는 `docker-compose-batch.yml`이 `.env`의 `GMS_*`, `REPORT_COMMENTARY`를 컨테이너로 넘긴다. `.env`를 바꾼 뒤에는 `docker compose -f docker-compose-batch.yml up -d`로 컨테이너를 다시 만들어야 반영된다.

### 검증 방법과 결과

**단위 테스트** (DB · GMS 불필요. GMS 호출은 가짜 응답으로 대신한다)

```bash
python -m pytest -q tests/test_batch_window.py tests/test_daily_report.py tests/test_period_compare.py tests/test_commentary.py
```

| 실행 | 결과 (2026-11-27) |
| --- | --- |
| 위 4개 파일 | 46 passed |

**컨테이너 통합 검증** (격리 compose 프로젝트와 fixture DB 사용. 기본 `pgdata`는 건드리지 않음)

```bash
# 배치 compose에 fixture DB를 붙인 별도 프로젝트로 시작한다
docker compose -p wekey-batch-integration -f docker-compose-batch.yml -f tests/batch/compose.fixture.yml up -d --build
docker exec wekey-batch-integration-airflow-scheduler-1 python /opt/news-batch/tests/verify_news_daily.py
docker exec -e NEWS_BATCH_INTEGRATION_VERIFY=1 wekey-batch-integration-airflow-scheduler-1 \
  python /opt/news-batch/tests/verify_pdf_integration.py
```

| 영역 | 확인 내용 | 결과 |
| --- | --- | --- |
| F801 실행 | DAG import, 스케줄 · timezone, 처리일 계산, 수동 실행, 인자 오류, DB 접속 재시도 | 13/13 PASS |
| F803 집계 | 하루 경계(시작 포함 · 끝 제외), 다중 기업 연결, 카테고리 7개 고정, 키워드 정규화 · 동률 정렬, 스킬 오탐 방지(Java/JavaScript, C++ · C#), 설정 파일 누락 · 손상, 빈 입력 | 32/32 PASS |
| F804 저장 | 합계 행 중복 방지, 같은 날짜 재실행 결과 동일, DELETE · INSERT 중 오류 rollback, 같은 날짜 동시 저장 직렬화, 다른 날짜 결과 보존 | 15/15 PASS |
| F805 통합 | 정상 · 빈 입력 끝까지(DAG → Spark → DB → PDF), DB 오류 재시도 · rollback, 재실행, DB와 PDF 수치 일치, PDF 실패 시 DB · 기존 PDF 보존, PDF 작업만 재시도, 늦게 들어온 데이터 재실행 | 10/10 PASS |

항목별 기대값 · 실제값 · 실행 ID는 [`tests/batch/acceptance-results.md`](tests/batch/acceptance-results.md), 인수 기준은 [`tests/batch/acceptance-criteria.md`](tests/batch/acceptance-criteria.md)에 있다.

**기간 비교 · AI 해설 실제 실행** (2026-11-27, 로컬 DB에 두 샘플을 넣고 `--run-date 2026-11-20`)

- PDF는 3쪽으로 생성됐다. 11/12는 데이터 없는 날로 표시되고 전주 평균에서 빠졌다.
- GMS `gpt-6-luna` 호출 1번: 입력 718토큰, 출력 451토큰(약 3 크레딧). 해설에 인용된 숫자가 기간 비교 표의 값과 모두 일치했고, 표에 없는 원인 · 전망은 없었다.

### 스킬 사전과 검증

[`config/skills.yaml`](config/skills.yaml)은 스킬 사전의 단일 기준(SSOT)이다. 기존 108개 기술과 별칭에서 독립 기술로 분리한 22개를 포함해 총 130개를 관리한다.

| 필드 | 의미 |
| --- | --- |
| `slug` | 기술의 고유 식별자 |
| `name` | 사용자에게 보여 주는 공식 이름 |
| `category` | 기술 분류 |
| `roles` | 관련 직군 slug 목록 |
| `parent` | 상위 기술의 slug 또는 `null` |
| `aliases` | 자동 매칭에 사용하는 명시적 표현 목록 |
| `is_strict` | Spark가 해당 기술의 모든 별칭을 대소문자까지 정확히 비교할지 지정하는 불리언 |

기존 Python 의존성이 설치된 환경에서 `data/`를 기준으로 실행한다. 파일 경로를 CLI 인자로 넘겨 다른 사전의 구조도 검증할 수 있다.

```bash
python -B -m common.skill_dictionary
python -B -m unittest -v tests.test_skill_dictionary
```

일반 검증 CLI는 빈 `skills: []`도 허용한다. 출시용 사전은 고정 기대 목록 테스트에서 130개 기술과 메타데이터를 대조한다. 후속 Django DB 동기화에서는 빈 사전 입력을 거부한다. 현재 충돌 검사는 별칭끼리 비교하며, `name`·`slug`·`aliases` 간 검색 순위와 충돌 처리는 검색 API에서 정한다. Django DB 동기화, 검색 API, Flink 적용은 후속 작업이다.

공통 검증기는 Django 없이 동작한다. 분류와 직군 허용값을 바꿀 때 Backend의 Skill 모델과 JobRole 시드, 사전 YAML, 테스트의 값이 함께 일치하도록 관리한다.

Spark는 기술별 `aliases` 패턴을 독립적으로 평가하고 기술마다 기사당 한 번 집계한다. `name`은 화면 표시용이며, 공식명도 `aliases`에 등록된 형태로만 매칭한다. `is_strict: true`인 37개 기술은 등록 별칭 전체의 대소문자를 구분하고, `false`인 93개 기술은 기존 유니코드 대소문자 무시 매칭을 사용한다. 이전 Spark fixture에서 필드가 빠지면 `false`로 처리한다. 필드가 있으면 실제 불리언이어야 하며, 공통 검증 CLI에서는 필드가 항상 필수다.

공식명과 별칭을 포함해 총 361개 표현을 사용한다. 공통 `skill_matcher.py`는 영문·한글·혼합, 공백이나 기호를 포함한 모든 별칭에 동일한 경계를 적용한다. 기존 Unicode 왼쪽 단어 경계를 유지하고, 오른쪽은 단어 경계 또는 허용 조사 26개 중 하나와 그 뒤의 단어 경계를 허용한다. 조사는 긍정형 전방 탐색으로 확인하므로 `파이썬은`의 매칭 구간은 `파이썬`이다. `파이썬으로부터`처럼 조사가 연속되거나 `리액트를2`처럼 조사 뒤에 문자·숫자·밑줄이 이어지면 매칭하지 않는다.

`C` 단독 별칭은 바로 뒤에 `+`나 `#`가 올 때 차단하므로 `C++`와 `C#`은 각각 독립 기술로 잡힌다. `Spring Data JPA`나 `React Native`에서는 여러 기술이 동시에 매칭될 수 있다. `LLM in international law`처럼 철자가 동일한 비기술 용례나 `Python보다`처럼 조사와 일반어의 표면형이 같은 용례에는 문맥상 오탐 가능성이 있다.

후속 개선은 기술명의 문맥 판별, parent 계층 확장 집계 정책, 최장 구간 매칭, 연속·복합 조사와 형태소 기반 조사 판별, 공식명과 안전한 별칭의 대소문자 정책 분리, 공고 추출의 실행 환경별 어댑터, 실제 뉴스·채용 공고 표본의 Precision·Recall·F1 검증이다.

기존 배치 회귀는 `tests/batch/skills.fixture.yaml`을 사용한다. 실제 사전의 로딩과 문자열 매칭은 `tests/batch/verify_skill_dictionary_spark.py`에서 검증한다. 실제 사전을 읽기 전용으로 마운트해 Spark 집계와 PostgreSQL 저장까지 확인하는 별도 검증은 [R12 Git Bash 실행 절차](docs/skill-dictionary-output-report.md#r12-git-bash-실행)에 정리했다.

### 한계

- 키워드는 날마다 상위 10개만 저장하므로, 순위 밖 건수를 몰라 기간 비교에서는 순위 진입 · 이탈만 보여 준다.
- 실제 뉴스 DB와 GMS를 함께 쓰는 Airflow 실행(DAG가 만든 PDF에 해설이 들어가는지)은 아직 확인하지 않았다.

## 합성 채용 공고 Raw 파이프라인

채용 공고 CSV를 원본 그대로 Raw JSONL 배치로 수집하고(`collector/collect_jobs_csv.py`), 배치 무결성을 검증한 뒤 HDFS에 올린다(`collector/upload_jobs_raw.py`). 날짜·경력·본문 구역·스킬 정규화는 `common/job_*.py` 공통 모듈이 맡는다.

- [Raw 입력·배치·업로드 계약](docs/jobs-raw-contract.md)
- [합성 Raw 검증 기록](docs/jobs-raw-verification.md)

이 Raw 경로는 Wanted 실제 공고 DAG `wekey_wanted_jobs_pipeline`(`airflow/dags/jobs_wanted_pipeline.py`)에 연결되어 있다. DAG는 manifest 검증 → CSV 수집·HDFS 적재 → Spark 정제(`jobs_process.py`) → 직군 추론(`jobs_predict.py`) → Export·검증 순서로 실행하며, 서비스 DB에는 자동으로 적재하지 않는다. 자세한 내용은 [`docs/jobs-wanted-pipeline.md`](docs/jobs-wanted-pipeline.md), 원본 데이터 관리는 [`datasets/jobs/raw/wanted/README.md`](datasets/jobs/raw/wanted/README.md)에 있다. Work24·Fixture 수집 DAG `jobs_collect_daily`와 fixture DB 전용 검증 DAG `jobs_pipeline_daily`(`spark/jobs/jobs_daily.py`)는 이 경로와 별개다.

## Bluesky 트렌드 파이프라인

Bluesky Jetstream 게시글에서 기술 언급을 뽑아 1분 · 1시간 · 24시간 단위로 집계한다. 수집기(`collector/run_bluesky.py`)가 Kafka `bluesky.raw`로 보내고, Flink Job(`consumer/run_bluesky_job.py`)이 서비스 PostgreSQL의 `bluesky_skill_mention`에 집계를 쓴다. 실행 방법은 아래 [Bluesky 실시간 기술 트렌드](#bluesky-실시간-기술-트렌드-서비스-db-통합)에 있다.

### Kafka 토픽

`data/scripts/create_topics.sh`는 다음 토픽을 만든다. 저장소 루트의 `docker-compose.bluesky.yml`로 실행하면 `bluesky-kafka-init`이 같은 토픽을 만든다.

| 토픽 | 파티션 | 복제 수 |
|---|---:|---:|
| bluesky.raw | 3 | 1 |
| bluesky.dlq | 1 | 1 |

`data/`의 Kafka로 확인할 때는 다음 명령으로 토픽을 만든다.

```bash
docker compose -f docker-compose-kafka.yml run --rm kafka-init
```

이미 있는 토픽은 그대로 두며, 기존 파티션 수도 바뀌지 않는다.

### PostgreSQL 실행 대상

Bluesky Job의 `POSTGRES_*` 환경 변수는 서비스 DB를 가리켜야 한다. `load_skill_ids()`가 서비스 DB의 `skill` 테이블에서 스킬 ID를 읽기 때문이다. 운영 적용 전에 서비스 DB의 스킬 사전을 동기화하고, DB 접속 정보는 환경 변수나 비밀 관리 시스템으로 전달한다.

`bluesky_skill_mention` 테이블은 Django 마이그레이션이 관리한다. `backend/apps/trends/migrations/0001_bluesky_skill_mention.py`가 테이블을 만들고, `0002_drop_bluesky_skill_fk.py`가 `skill` FK를 제거한다. `data/postgres/migrations/006_bluesky_mentions.sql`은 Django 마이그레이션 이전에 쓰던 SQL로, 이것을 적용했던 DB도 0002가 FK를 제거해 같은 상태가 된다. 뉴스 전용 DB에는 적용하지 않는다.

### Elasticsearch 템플릿 적용

Elasticsearch 색인은 선택 기능이다. Job은 `ELASTICSEARCH_URL`이 있을 때만 ES에 쓰며, 운영 overlay(`docker-compose.bluesky.yml`)는 이 값을 빈 문자열로 두어 PostgreSQL에만 집계한다. 로컬에서 Kibana로 확인할 때처럼 ES를 쓸 때만 인덱스를 만들기 전에 템플릿을 등록한다.

템플릿 파일은 `data/elasticsearch/templates/bluesky-tech-mentions.json`이다. Elasticsearch 접근 권한이 있는 환경에서 이 JSON 파일 내용을 본문으로 다음 요청을 보낸다.

```http
PUT /_index_template/bluesky-tech-mentions
```

템플릿을 등록해도 이미 있는 인덱스의 필드 타입은 바뀌지 않는다. 기존 인덱스의 매핑이 잘못됐다면 따로 재색인해야 한다.

### PostgreSQL 연결 수명주기

Flink PG 연산자는 첫 쓰기 때 연결하고 이후 그 연결을 재사용한다. 정상 종료 시 `close()`에서 연결을 정리하고, 쓰기에 실패하면 연결을 닫고 예외를 전파한다. 프로세스가 강제 종료되면 `close()` 호출은 보장되지 않는다.

## Bluesky 실시간 기술 트렌드 (서비스 DB 통합)

Bluesky는 저장소 루트의 `docker-compose.yml` + `docker-compose.bluesky.yml`로 실행한다. 뉴스 Flink 클러스터(`data/docker-compose-flink.yml`)는 슬롯이 1개이고(Bluesky Job은 3개 필요) 뉴스 DB에는 스킬 사전 테이블이 없어, Bluesky Job은 이 클러스터에 제출하지 않는다.

저장소 루트에서 기존 서비스와 같은 Compose 프로젝트명과 환경 파일로 실행한다.

```bash
docker compose -f docker-compose.yml -f docker-compose.bluesky.yml \
  --profile bluesky up -d --build
```

처음 시작할 때 `bluesky-job-submit`이 Job을 한 번 제출하므로 컨테이너를 따로 `run`하지 않는다. 제출기는 활성 Job이 있으면 중복 제출을 건너뛰고, 사용 가능한 슬롯 3개를 기다린다. 체크포인트가 있는데 활성 Job이 없으면 새 Job으로 시작하지 않고 명시적인 복원을 요구한다. 수동 제출을 동시에 실행하지 않는다.

Collector와 Flink는 같은 raw 토픽 `KAFKA_TOPIC_BLUESKY`를 쓴다. Flink consumer group은 `KAFKA_CONSUMER_GROUP`(기본 `flink-bluesky-trends`), DLQ는 `KAFKA_TOPIC_BLUESKY_DLQ`(기본 `bluesky.dlq`)다. 운영 overlay는 Elasticsearch 없이 서비스 PostgreSQL에 집계하므로 Django 마이그레이션을 먼저 완료한다. `bluesky_skill_mention`은 Flink가 쓰는 집계 테이블로, 스킬 ID를 사전에서 조회해 기록하지만 DB FK는 두지 않는다. Django 마이그레이션 0002는 skill FK만 제거하고, PK·CHECK 제약과 기존 집계 데이터는 그대로 둔다.

윈도우 집계(1m/1h/24h)는 Jetstream 이벤트 시각(`occurred_at`)을 기준으로 한다. 게시글의 `created_at`이나 재처리 시각으로 버킷을 옮기지 않는다. Bluesky에서는 URL을 기술 추출에서 제외하고, 모호한 C/Go 표현은 기술 문맥인지 검사한다. `golang`은 대소문자와 관계없이 독립된 단어일 때 Go로 연결하며, 공통 기술 사전 자체는 수정하지 않는다.

Kafka/ZooKeeper, collector cursor, Flink 체크포인트는 named volume에 남는다. ZooKeeper, Kafka, JobManager, TaskManager, Collector는 `unless-stopped`로 재시작한다. Job 내부 장애 복구는 15초 간격으로 12회까지 시도한다. 컨테이너가 다시 떠도 세션 Job이 자동으로 복원되지는 않는다.

### Docker/JobManager 재시작 후 복원

1. 동일한 Compose 프로젝트와 설정으로 서비스가 실행 중인지 확인한다.
2. JobManager REST에서 상태를 확인한다. 활성 Job이 있으면 제출하지 않는다.

```bash
docker compose -f docker-compose.yml -f docker-compose.bluesky.yml \
  --profile bluesky exec -T bluesky-jobmanager \
  curl -fsS http://localhost:8081/jobs/overview
docker compose -f docker-compose.yml -f docker-compose.bluesky.yml \
  --profile bluesky exec -T bluesky-jobmanager \
  find /opt/flink/checkpoints -name _metadata -type f
```

3. 활성 Job이 없고 호환되는 완료 체크포인트가 확인되면, 같은 Job 코드, Kafka topic/group, 서비스 DB로 복원한다. 아래 경로는 확인한 실제 체크포인트 디렉터리로 바꾼다(`_metadata` 파일이 아니라 그 디렉터리다).

```bash
docker compose -f docker-compose.yml -f docker-compose.bluesky.yml \
  --profile bluesky exec -T bluesky-jobmanager \
  python3 /opt/flink/usrlib/consumer/bluesky_submit.py \
  --restore /opt/flink/checkpoints/JOB_ID/chk-N
```

4. 활성 Job 1개, RUNNING 상태, 복원 후 새로 완료된 체크포인트, Kafka 소비, PostgreSQL 최신 집계 버킷이 계속 갱신되는지 확인한다.

체크포인트가 없거나 상태 호환성이 불분명하면 초기 offset부터 임의로 재처리하지 않는다. 운영 데이터와 Kafka offset을 보존하고 별도 복구 계획을 세운다. 재시작할 때 `down -v`, volume 삭제, offset reset을 사용하지 않는다.
