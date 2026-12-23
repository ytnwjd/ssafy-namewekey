# 배치 입출력 계약 (8회차)

바꿀 때는 먼저 합의하고 이 문서와 결과 테이블 DDL을 같이 수정한다.

작성일: 2026-11-27 · 상태: **확정** (2026-11-27, F805 통합 검증 후)

## 처리 흐름

```txt
Airflow DAG (매일 01:00 KST)
   │  --run-date / --start / --end
   ▼
Spark Job ── 읽기만 ──▶ news_article + article_company + company   (6 · 7회차 뉴스 DB)
   │
   │  기업별 · 카테고리별 기사 수, 반복 키워드, 스킬 언급 집계
   ▼
news_stat_daily  (stat_date 단위로 교체)
   │
   ▼
일별 리포트 (표 · 차트) ──▶ 기간 비교 · GMS 해설 (F806)
```

- 입력 테이블은 **읽기만** 한다. 배치가 뉴스 데이터를 고치거나 지우지 않는다.
- 결과는 `news_stat_daily` 한 테이블에만 쓴다. 리포트와 F806은 이 테이블과 `company`(기업 이름)만 읽고, 대조를 위해 입력 건수 기준 쿼리(`count(*)`)를 한 번 더 실행한다. 원본 기사 내용은 다시 읽지 않는다.

## 처리 기간

하루 = **KST 00:00 ~ 다음 날 00:00**, 시작은 포함하고 끝은 제외한다. 기준 컬럼은 `news_article.collected_at`(최초 수집 시각)이다.

### Airflow → Spark 인자

| 인자 | 형식 | 예 (2026-11-27 01:00 KST 실행) | 의미 |
| --- | --- | --- | --- |
| `--run-date` | `YYYY-MM-DD` | `2026-11-26` | 집계 대상 날짜 (KST). 결과의 `stat_date` |
| `--start` | UTC, `...Z` | `2026-11-25T15:00:00Z` | KST `run-date` 00:00. **포함** |
| `--end` | UTC, `...Z` | `2026-11-26T15:00:00Z` | KST `run-date + 1일` 00:00. **제외** |

- DB의 `timestamptz`는 UTC로 저장되어 있으므로, KST 하루를 UTC 범위로 바꿔 조회한다 (KST = UTC + 9시간).
- 시각 형식은 스트리밍 계약과 같다 (`2026-11-13T01:26:48Z`, 초 단위, 끝에 `Z`).
- **실행 시각 ≠ 처리 기간.** DAG 일정이 `0 1 * * *` (Asia/Seoul)이면 Airflow의 `data_interval`은 "전날 01:00 ~ 오늘 01:00"이라 그대로 쓰면 안 된다. DAG에서 아래처럼 계산해서 넘긴다.
  - `run-date` = `data_interval_end`를 KST로 바꾼 날짜 − 1일
  - `start` / `end` = `run-date`의 KST 00:00 / 다음 날 KST 00:00을 UTC로 변환
- 과거 날짜를 다시 처리할 때(backfill · 수동 재실행)는 `--run-date`만 바꾸면 된다. `start` / `end`는 항상 `run-date`에서 계산한다.
  - Airflow 수동 실행은 `airflow dags trigger news_stat_daily --conf '{"stat_date": "2026-11-26"}'`처럼 `stat_date`를 넘긴다. 없거나 날짜 형식이 아니면 재시도 없이 실패한다.
- 01:00에 실행하는 이유: 수집기 → Kafka → Flink → DB까지 늦게 저장되는 기사를 기다리는 여유 시간. `collected_at`은 수집기가 기사를 받은 시각이라 Flink 처리가 늦어도 날짜가 바뀌지 않는다.

## 입력

### 테이블과 컬럼

실제 data DB(`postgres/init.sql` + `migrations/002_enrichment.sql`) 기준이다.

| 테이블 | 컬럼 | 자료형 | 쓰는 곳 |
| --- | --- | --- | --- |
| `news_article` | `id` | `integer` | 기사 식별, `article_company` 조인 |
| | `collected_at` | `timestamptz` (UTC), not null | **기간 필터** |
| | `category` | `text`, not null, 기본 `'기타'` | 카테고리별 기사 수 |
| | `keywords` | `text[]`, not null, 기본 `'{}'` | 반복 키워드 |
| | `title` | `text`, not null | 스킬 매칭 |
| | `summary` | `text`, null 허용 | 스킬 매칭 (null이면 제목만) |
| `article_company` | `article_id`, `company_id` | `integer` | 기업별 기사 수 |
| `company` | `id`, `name`, `aliases` | `integer` / `text` / `text[]` | 키워드 집계에서 기업명 제외 |

- 위에 없는 컬럼(`url`, `published_at`, `content_hash`, `embedding` 등)은 읽지 않는다.
- **컬럼 이름 차이:** 이 문서의 `collected_at`은 ERD(`docs/erd/erd.dbml`)의 `news_article.created_at`과 같은 컬럼이다. Django로 옮길 때 이름이 `created_at`으로 바뀌면 이 문서와 Spark Job의 컬럼 이름만 바꾼다.
- 왜 `published_at`이 아니라 `collected_at`인가: 지난 날짜를 다시 실행해도 같은 결과가 나와야 한다(F805). 발행 시각 기준이면 늦게 수집된 옛 기사 때문에 이미 집계한 날짜의 결과가 바뀐다.

### 입력 조회 (기준 쿼리)

```sql
-- 처리 기간 기사 (Spark JDBC 조회와 F805 대조에 같은 조건을 쓴다)
SELECT id, collected_at, category, keywords, title, summary
FROM news_article
WHERE collected_at >= :start   -- 포함
  AND collected_at <  :end;    -- 제외
```

### 누락 · 중복 처리

| 경우 | 처리 |
| --- | --- |
| 같은 기사가 여러 번 수집됨 | `news_article.url`이 unique라 DB에는 1건만 있다. Spark에서 따로 중복을 제거하지 않는다 |
| 기사 하나에 기업이 여러 개 | 각 기업 행에 1씩 센다. 전체 합계 행에서는 기사 기준 1건 |
| 연결된 기업이 없는 기사 | 전체 합계 행에만 포함한다 |
| `summary`가 null | 스킬 매칭에 제목만 쓴다 |
| `keywords`가 빈 배열 | 키워드 집계에서 빠진다. 기사 수에는 포함한다 |
| `category`가 `categories.yaml`에 없는 값 | `기타`로 센다 |
| 수집 뒤 내용이 바뀐 기사 | `collected_at`은 그대로라 날짜는 바뀌지 않는다. 카테고리 · 키워드는 **배치 실행 시점의 값**을 쓴다 |
| 기간에 기사가 0건 | 정상 처리한다 (아래 "빈 입력") |
| DB 접속 실패 · 조회 오류 | Job 실패로 끝낸다. 결과 테이블은 건드리지 않는다 (Airflow 재시도 대상) |

## 집계 규칙

### 기사 수

- 전체 합계: 처리 기간 기사 수 (`count(*)`).
- 기업별: `article_company`로 연결된 기사 수. **기사가 1건 이상인 기업만** 행을 만든다.

### 카테고리별 기사 수 (`category_counts`)

- 키: `config/categories.yaml`의 카테고리 6개 + `기타`, **항상 7개 모두** 넣는다 (0건도 0으로). 차트 축이 날마다 같게 하기 위해서다.
- 값: 그 카테고리 기사 수. 7개 값의 합 = `article_count`.

### 반복 키워드 (`top_keywords`)

- 대상: 기사들의 `keywords` 배열을 펼친 값.
- **기업명은 뺀다.** `company.name`과 `company.aliases`에 있는 값은 집계하지 않는다. `keywords`에는 매칭된 기업명이 들어 있어서 그대로 세면 상위 키워드가 기업명으로 채워진다. 기업 정보는 기업별 기사 수로 따로 본다.
- 비교는 대소문자를 구분하지 않는다 (`AI`와 `ai`는 같은 키워드, 표시는 처음 나온 형태).
- `count` = 그 키워드가 들어 있는 **기사 수** (한 기사 안에서 중복되면 1번).
- 상위 10개. 정렬은 `count` 내림차순, 같으면 키워드 오름차순 (재실행해도 순서가 같게).

### 스킬 언급 (`top_skills`)

- 대상: 기사 `title` + `summary`.
- 사전: `config/skills.yaml`의 `slug`와 별칭. 영문 별칭은 단어 단위로만 맞춘다 (`categories.yaml`과 같은 규칙, `Java`가 `JavaScript` 안에서 잡히지 않게).
- `count` = 그 스킬이 언급된 **기사 수**.
- 상위 10개. 정렬은 `count` 내림차순, 같으면 `slug` 오름차순.
- **이번 회차는 `slug`만 저장한다.** data DB에는 `skill` 테이블이 없어 `skill_id`를 저장하지 않는다. Django 스킬 사전은 `sync_skills` 명령으로 서비스 DB에 동기화되므로, `skill_id`는 서비스 DB와 연동할 때 `slug`로 찾아 채운다.
- `skills.yaml`이 비어 있으면 `top_skills`는 빈 배열이다 (오류 아님).

## 출력: `news_stat_daily`

ERD의 `news_stat_daily`와 같은 구조다. 이번 회차는 data DB 타입에 맞춘다 (`company.id`가 `integer`).

| 컬럼 | 타입 | 규칙 |
| --- | --- | --- |
| `id` | `bigserial` PK | |
| `stat_date` | `date`, not null | 집계 날짜 (KST) = `--run-date` |
| `company_id` | `integer`, null 허용, FK → `company.id` | 기업별 행. **null이면 그날 전체 합계 행** |
| `article_count` | `integer`, not null | 기사 수 |
| `category_counts` | `jsonb`, not null, 기본 `'{}'` | 카테고리별 기사 수 |
| `top_keywords` | `jsonb`, not null, 기본 `'[]'` | 반복 키워드 상위 10개 |
| `top_skills` | `jsonb`, not null, 기본 `'[]'` | 스킬 언급 상위 10개 |
| `computed_at` | `timestamptz`, not null | Spark가 계산한 시각 (UTC) |

- unique: `(stat_date, company_id)` **NULLS NOT DISTINCT** (PostgreSQL 15 이상). 전체 합계 행도 날짜마다 1개만 있게 한다.
- 인덱스: `(company_id, stat_date)` (기업별 추이 조회).
- DDL 파일: `postgres/migrations/003_news_stat_daily.sql` (기존 migration처럼 여러 번 실행해도 안전하게 `IF NOT EXISTS`).

### jsonb 형식

```json
{
  "category_counts": {"규제·소송": 1, "투자·M&A": 3, "실적": 5, "채용": 2, "인사·조직": 0, "신사업·기술": 7, "기타": 4},
  "top_keywords": [{"keyword": "반도체", "count": 6}, {"keyword": "AI", "count": 5}],
  "top_skills": [{"slug": "python", "count": 3}, {"slug": "kubernetes", "count": 1}]
}
```

- 키 이름은 위와 같이 고정한다. 리포트와 F806은 이 키만 읽는다.
- 배열은 이미 정렬된 순서로 저장한다 (읽는 쪽에서 다시 정렬하지 않음).

### 빈 입력

기간에 기사가 0건이면 **전체 합계 행 1개만** 남긴다.

```txt
stat_date = run-date, company_id = null, article_count = 0,
category_counts = 7개 카테고리 모두 0, top_keywords = [], top_skills = []
```

- "배치가 안 돌았다"와 "돌았는데 기사가 없었다"를 구분하기 위해서다. 행이 없으면 실행이 안 된 것, `article_count = 0` 행이 있으면 실행됐지만 기사가 없던 날이다.

### 재실행 정책

- 같은 `stat_date`를 다시 실행하면 그 날짜의 행을 **통째로 교체**한다. 기존 행을 지우고 새 결과를 넣는 것을 **한 트랜잭션**으로 처리한다.
  - upsert만 하면 첫 실행에는 있었지만 재실행에는 없는 기업 행(예: 기업 합치기 이후)이 남기 때문에 날짜 단위로 교체한다.
- Spark 집계나 저장이 중간에 실패하면 기존 행은 그대로 남는다 (트랜잭션 롤백).
- 다른 날짜의 행은 건드리지 않는다.
- 같은 입력이면 재실행 결과는 `computed_at`과 `id`를 빼고 같아야 한다.

## 대조 규칙 (F803 · F805)

| 확인 | 기대값 |
| --- | --- |
| 입력 조회 건수 (위 기준 쿼리 `count(*)`) | = 전체 합계 행의 `article_count` |
| 전체 합계 행 `category_counts` 값의 합 | = 전체 합계 행의 `article_count` |
| 각 기업 행의 `article_count` | 1 이상, 전체 합계 행의 `article_count` 이하. 기업별 합으로는 비교하지 않는다 (기사 하나에 기업이 여러 개면 합이 커지고, 기업이 없는 기사가 있으면 합이 작아짐) |
| 기업별 행 수 | = 처리 기간 기사에 연결된 서로 다른 `company_id` 수 |
| 같은 날짜 재실행 전후 | 행 수 · 값 동일 (`computed_at`, `id` 제외) |

```sql
-- 결과 확인
SELECT stat_date, company_id, article_count, category_counts, top_keywords, top_skills
FROM news_stat_daily
WHERE stat_date = :run_date
ORDER BY company_id NULLS FIRST;
```

- Spark Job은 입력 조회 건수와 저장한 행 수를 로그로 남긴다 (`input_articles=…, output_rows=…`). F805 검증에서 Airflow 로그 · 입력 조회값 · 결과 행을 순서대로 비교한다.

## 리포트 (`report/daily_report.py`)

`news_stat_daily`를 읽어 날짜별 PDF를 만든다. Airflow에서 Spark 다음 작업으로 실행한다.

```bash
python -m report.daily_report --run-date 2026-11-26   # --run-date를 빼면 전날(KST)
```

| 항목 | 규칙 |
| --- | --- |
| 파일 | `{REPORT_DIR}/daily_report_YYYYMMDD.pdf` (기본 `output/reports`, git 제외) |
| 내용 | 처리 기간 · 요약 · 입력과 결과 대조 · 카테고리별 기사 수(차트 + 표) · 기업별 상위 10곳(차트 + 표) · 반복 키워드 · 스킬 언급, 다음 쪽에 기간 비교 · AI 해설 (아래 "기간 비교") |
| 저장 | 같은 폴더의 `.tmp`에 쓴 뒤 `os.replace`로 교체. 중간에 실패하면 기존 파일이 그대로 남는다 |
| 재실행 | 같은 날짜는 같은 파일을 교체한다. 같은 결과면 생성 시각과 AI 해설 문장만 다르다 |
| 빈 입력 | PDF를 만들고 "수집된 기사가 없습니다"로 표시. 값은 모두 0 |
| 합계 행 없음 | 배치가 안 돈 날이라 PDF를 만들지 않고 **exit 1** (Airflow 작업 실패) |
| 대조 불일치 | PDF에 "불일치"(빨간색)로 표시하고 경고 로그. 작업은 성공(exit 0)으로 끝낸다 |
| 한글 글꼴 | `REPORT_FONT_PATH`. 비우면 `/usr/share/fonts/truetype/nanum/NanumGothic.ttf`(Linux `fonts-nanum`) → Windows 나눔고딕 → 맑은고딕 순으로 찾는다. Airflow 이미지에는 `fonts-nanum`을 설치한다 |

- 개발용 샘플 행: `postgres/fixtures/news_stat_daily_sample.sql` (2026-11-20 정상, 2026-11-21 빈 입력)

## 기간 비교 (F806, `report/period_compare.py` · `report/commentary.py`)

리포트 PDF의 다음 쪽에 붙는다. 별도 테이블 없이 리포트를 만들 때마다 `news_stat_daily`에서 계산한다.

```sql
-- 기준일 D까지 14일치를 한 번에 읽는다
SELECT s.stat_date, s.company_id, c.name, s.article_count, s.category_counts, s.top_keywords
FROM news_stat_daily s LEFT JOIN company c ON c.id = s.company_id
WHERE s.stat_date BETWEEN D - 13 AND D;
```

| 비교 | 기준 | 비교 대상 | 값 |
| --- | --- | --- | --- |
| 전날 대비 | D | D-1 | 하루 기사 수 (전체 · 카테고리) |
| 전주 대비 | D-6 ~ D | D-13 ~ D-7 | **하루 평균** 기사 수 (전체 · 카테고리 · 기업) |
| 키워드 | D 상위 10개 | D-1 상위 10개 | 새로 진입 · 빠진 키워드 (순위 진입 여부만) |
| 추이 | D-13 ~ D | | 일별 기사 수 막대 차트 |

| 경우 | 처리 |
| --- | --- |
| 합계 행이 없는 날 (배치 미실행) | 0으로 치지 않는다. 평균에서 빼고 "데이터 N일", 차트에서는 막대 없음으로 표시 |
| 기사 0건인 날 (빈 입력) | 0으로 센다 |
| 비교 대상이 0 | 증감률 대신 "신규" (둘 다 0이면 "-") |
| 전날 · 이전 7일에 데이터가 없음 | "비교 불가"로 표시하고 해당 표는 그리지 않는다 |
| 키워드 건수 | 날마다 상위 10개만 저장되어 순위 밖 건수를 모르므로 건수 증감은 계산하지 않는다 |
| 기업 변화 | 하루 평균 증감 절댓값이 큰 순서로 5곳 |

AI 해설

| 항목 | 규칙 |
| --- | --- |
| 호출 | GMS Responses API `POST {GMS_BASE_URL}/responses`, 모델 `GMS_CHAT_MODEL` (기본 `gpt-6-luna`), 리포트 1회당 1번 |
| 입력 | 위 비교 결과의 숫자만 JSON으로 넘긴다 (원본 기사 없음). 출력 상한 1,200토큰 |
| 지시 | 한국어 한 단락, 주어진 숫자 밖의 원인 · 전망은 쓰지 않음 |
| 실패 | 키 없음 · `REPORT_COMMENTARY=off` · timeout · API 오류 · 잘린 응답이면 PDF에 이유만 적고 리포트는 성공 (exit 0). timeout · 429 · 5xx만 1번 재시도 |
| 비용 | 토큰 단위 차감 (입력 0.001 · 출력 0.005 크레딧/토큰). 1회 약 3~6 크레딧 |

- 개발용 샘플: `postgres/fixtures/news_stat_daily_period_sample.sql` (2026-11-07 ~ 11-19, 11/12는 일부러 비움). `news_stat_daily_sample.sql`과 함께 넣고 `--run-date 2026-11-20`으로 확인한다.

## 실행 환경

| 항목 | 값 |
| --- | --- |
| Compose 파일 | `docker-compose-batch.yml` (뉴스 DB는 기존 `docker-compose.yml`) |
| 서비스 | `airflow-db`(메타데이터 PostgreSQL 16), `airflow-init`, `airflow-webserver`, `airflow-scheduler`, `spark-master`, `spark-worker` |
| 이미지 | Airflow `apache/airflow:2.10.5-python3.10` 기반 `wekey-airflow-batch:2.10.5` (`airflow/Dockerfile`: Java 17, JDBC, `fonts-nanum`), Spark `apache/spark:3.5.4-scala2.12-java17-python3-ubuntu` |
| 네트워크 | `wekey-net` (Spark 통신, 외부 네트워크라 미리 만든다), `news-pipeline` (뉴스 DB, 기본 compose가 만든다). 이름은 `NEWS_BATCH_SPARK_NETWORK` · `NEWS_BATCH_DB_NETWORK`로 바꿀 수 있다 |
| 호스트 포트 | Airflow `8080`, Spark master UI `8082`, Spark worker UI `8083` (모두 `127.0.0.1`에만 연다) |
| Spark 자원 | worker 1개, 2 core, 2 GiB. 작업당 `spark.cores.max=2`, `spark.sql.shuffle.partitions=8` |
| Spark 제출 | scheduler 컨테이너에서 `spark-submit --master spark://spark-master:7077 --deploy-mode client` |
| PostgreSQL (컨테이너 안에서) | `postgres:5432` (`NEWS_BATCH_POSTGRES_HOST` · `NEWS_BATCH_POSTGRES_PORT`) |
| PostgreSQL (호스트에서) | `localhost:5432` |
| JDBC 드라이버 | `org.postgresql:postgresql:42.7.15` (이미지의 `/opt/airflow/jdbc/postgresql.jar`, `--jars`로 전달) |
| 설정 파일 | `config/categories.yaml` (Spark Job, 리포트는 카테고리 순서로 읽기), `config/skills.yaml` (Spark Job, `NEWS_BATCH_SKILLS_FILE`로 바꿀 수 있다) |
| 리포트 저장 | 컨테이너 `/opt/airflow/reports` (named volume `batch-reports`), 호스트 단독 실행은 `REPORT_DIR` (기본 `output/reports`) |
| 환경 변수 | 뉴스 DB `POSTGRES_*`, Airflow 필수 `NEWS_BATCH_METADATA_PASSWORD` · `NEWS_BATCH_WEBSERVER_SECRET_KEY`, AI 해설 `GMS_*` · `REPORT_COMMENTARY`. 모두 `data/.env`에서 읽는다 (`.env.example` 참고) |

- 컨테이너 안 코드 위치: DAG `/opt/airflow/dags`, Spark Job `/opt/news-batch/jobs`, 리포트와 공통 코드 `/opt/news-batch/data` (`report/`, `common/`, `storage/`, `config/categories.yaml`). 모두 읽기 전용 마운트라 코드를 고치면 이미지를 다시 빌드하지 않아도 다음 실행에 반영된다.
- `NEWS_BATCH_SKILLS_FILE`은 마운트할 사전 파일을 고르는 호스트 쪽 Compose 변수이고, `NEWS_BATCH_SKILLS_PATH`(`/opt/news-batch/config/skills.yaml`)는 Spark Job이 그 파일을 읽는 컨테이너 환경변수다.
- 실행 순서와 명령은 `README.md`의 "8회차 일별 뉴스 배치"를 따른다.

