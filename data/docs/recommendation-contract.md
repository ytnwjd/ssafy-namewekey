# 관련 뉴스 추천 입출력 계약 (9회차)

바꿀 때는 먼저 합의하고 이 문서와 점수 코드(`recommendation/features.py`) · 결과 테이블 DDL을 같이 수정한다.

작성일: 2026-12-04 · 확정: 2026-12-05 · 상태: **확정** (`recommender.py` · 실행 스크립트 · DAG 머지 후 코드와 대조 필요)

## 처리 흐름

```txt
Airflow DAG related_news (매일 02:00 KST)          run_recommendation.py (기사 한 건, 명령줄)
   │  --as-of = data_interval_end                       │  --article-id --as-of --top-n --dry-run
   ▼                                                    ▼
refresh_related_news.py ── 기준 기사마다 ──▶ recommender.py
                                                │
   읽기만 ──▶ news_article + article_company    │  1. 기준 기사 조회 (없으면 input_error)
              config/skills.yaml                │  2. 후보 조회: 의미 후보 50 + 최근 후보 200, pgvector로 유사도 계산
                                                │  3. features.score → is_excluded → rank_key 정렬 → 상위 N
                                                ▼
                         related_news_run (실행 기록) + related_news (결과)
                         (기준 기사, 평가 시각) 단위로 교체, 한 트랜잭션
```

- 입력 테이블은 **읽기만** 한다. 추천이 뉴스 데이터를 고치거나 지우지 않는다.
- 결과는 `related_news_run`과 `related_news` 두 테이블에만 쓴다.
- 저장된 임베딩만 쓴다. **GMS를 새로 호출하지 않는다.**
- 담당: 점수 · 제외 · 정렬 함수(`features.py`)와 DDL은 유수정, 후보 조회 · 저장 · 실행 스크립트 · DAG는 임승화.

## 평가 시각 (`as_of`)

결과는 "그 시각에 알 수 있던 기사"만으로 계산한다. **입력이 같으면** 같은 평가 시각으로 다시 실행해도 같은 결과가 나와야 한다.

- 같아야 하는 입력: 기사 행(제목 · 요약 · 발행 · 수집 시각 · 카테고리 · 키워드 · 기업 연결 · 임베딩 · `embedding_status`), 스킬 사전 파일, 코드의 가중치 · 임계값.
- `as_of`는 기사를 수집 · 발행 시각으로만 거른다. 그 시각 이전에 수집된 기사라도 나중에 임베딩이 채워지거나 기업 연결 · 키워드가 바뀌면, 같은 `as_of`로 다시 실행한 결과가 달라질 수 있다. 이것은 오류가 아니라 입력이 바뀐 것이다.
- 위 입력이 같은데 결과가 다르면 버그다 (후보 정렬 · 동점 처리는 모두 ID까지 정해져 있다).

| 인자 | 형식 | 예 | 의미 |
| --- | --- | --- | --- |
| `--as-of` | UTC, `YYYY-MM-DDTHH:MM:SSZ` | `2026-12-04T00:00:00Z` | 평가 시각. 결과 키 `evaluated_at` |
| `--top-n` | 정수 1~32767 | `5` (기본) | 저장할 최대 결과 수 (`rank`가 `smallint`라 상한) |

- 시각 형식은 스트리밍 · 배치 계약과 같다 (초 단위, 끝에 `Z`). 명령줄은 이 형식만 받는다. `+00:00` · 날짜만 · 없는 날짜(`02-30`)는 인자 오류다.
- 시간대가 없는 값은 받지 않는다. `recommend()` · `features.score` · `is_excluded`는 `as_of`가 naive datetime이면 `ValueError`를 낸다. 시간대가 있으면 UTC로 바꿔 쓴다.
- DAG는 `data_interval_end`를 그대로 `as_of`로 넘긴다. 수동 재실행 · backfill은 `--as-of`만 바꾸면 된다.
- **미래 기사 제외:** 후보의 `published_at` **또는** `collected_at`이 `as_of`보다 늦으면 후보가 아니다. 발행은 과거인데 늦게 수집된 기사도 그 시각에는 몰랐던 기사라서 뺀다.

### 정기 갱신 대상

- DAG `related_news` (`airflow/dags/related_news_dag.py`): 매일 02:00 KST (`0 2 * * *`, `Asia/Seoul`). `catchup` 끔, 동시 실행 1개, 재시도 2회 · 5분 간격.
- **다른 작업과 실행 의존성이 없다.** 8회차 `news_stat_daily`(01:00)보다 늦게 잡았을 뿐 그 DAG가 끝나기를 기다리지 않고(센서 · 트리거 없음), 그 결과 테이블도 읽지 않는다. 임베딩을 만드는 스트리밍 consumer · `scripts.backfill_embeddings`도 기다리지 않는다.
  - 02:00에 임베딩이 아직 `done`이 아닌 기사는 그날 기준 · 후보에서 빠진다. 수집 후 7일 동안은 매일 대상이 되므로 임베딩이 채워진 다음 날 실행에서 계산된다.
  - 그날 결과에 꼭 넣어야 하면 임베딩 backfill 뒤 같은 `--as-of`로 `refresh_related_news`를 직접 다시 실행한다 (위 "입력이 같으면" 참고).
- `as_of` = `data_interval_end`를 UTC로 바꾼 값. 예: 12/5 02:00 KST 실행 → `--as-of 2026-12-04T17:00:00Z`.
- 기준 기사 = `as_of - 7일 < collected_at <= as_of`이고 `embedding_status = 'done'`인 기사, ID 순서. 스킬 사전은 한 번만 읽어 모든 기사에 쓴다.
- 기준 기사마다 따로 트랜잭션을 쓴다. 하나가 실패해도 다른 기사는 계속 계산하고, 실패 건수를 로그로 남긴다 (아래 "실행").
- 실패(`failed`)가 1건이라도 있으면 종료 코드 1 → Airflow가 재시도한다. 재시도는 같은 `as_of`로 전체를 다시 계산하므로 이미 저장된 기사는 같은 결과로 교체된다 (그 사이 임베딩 등 입력이 바뀌었으면 바뀐 입력으로 계산한 결과). `input_error`만 있으면 성공(0)이다.

## 입력

### 테이블과 컬럼

실제 뉴스 DB(`postgres/init.sql` + `migrations/002_enrichment.sql`) 기준이다.

| 테이블 | 컬럼 | 자료형 | 쓰는 곳 |
| --- | --- | --- | --- |
| `news_article` | `id` | `integer` | 기사 식별 |
| | `title` | `text`, not null | 제목 겹침 · 같은 제목 · 스킬 추출 |
| | `summary` | `text`, null 허용 | 스킬 추출 (null이면 `''`) |
| | `category` | `text`, not null, 기본 `'기타'` | 같은 분류 |
| | `keywords` | `text[]`, not null, 기본 `'{}'` | 키워드 겹침 |
| | `published_at` | `timestamptz` (UTC), not null | 미래 기사 · 최근 후보 · 최신성 · 시점 근접도 · 동점 |
| | `collected_at` | `timestamptz` (UTC), not null | 미래 기사 · 정기 갱신 대상 |
| | `embedding` | `vector(1536)`, null 허용 | 의미 후보 · 의미 유사도 (SQL에서만) |
| | `embedding_status` | `text`, not null | `'done'`인 기사만 기준 · 후보 |
| `article_company` | `article_id`, `company_id` | `integer` | 같은 기업 |
| `config/skills.yaml` | `slug`, `aliases`, `is_strict` | | 같은 기술 (8회차 `top_skills`와 같은 사전 · 같은 별칭 규칙) |

- **컬럼 이름 차이:** `collected_at`은 ERD(`docs/erd/erd.dbml`)의 `news_article.created_at`과 같은 컬럼이다.
- 임베딩은 Python으로 옮기지 않는다. 의미 유사도는 SQL에서 `1 - (embedding <=> 기준 임베딩)`으로 계산해 넘긴다.

### 기사 형식 (`features.Article`)

`recommender.py`가 DB 행을 아래 형식으로 바꿔 점수 함수에 넘긴다.

| 필드 | 타입 | 값 |
| --- | --- | --- |
| `id` | `int` | `news_article.id` |
| `title` | `str` | |
| `summary` | `str` | null이면 `''` |
| `category` | `str` | |
| `keywords` | `tuple[str, ...]` | |
| `published_at`, `collected_at` | `datetime` | UTC aware |
| `company_ids` | `frozenset[int]` | `article_company.company_id` |
| `skill_slugs` | `frozenset[str]` | 제목 + `' '` + 요약에서 찾은 스킬. 기사를 읽을 때 한 번만 뽑는다 |

### 입력 오류 (`input_error`)

| 경우 | `error_message` |
| --- | --- |
| 기준 기사 ID가 없음 | `article_not_found` |
| 기준 기사의 임베딩이 없음 (`embedding_status <> 'done'` 또는 `embedding` null 또는 영벡터) | `embedding_missing` |
| 기준 기사가 평가 시각 이후 (`published_at > as_of` 또는 `collected_at > as_of`) | `future_article` |

- 확인 순서는 위 표 순서다. 처음 걸린 하나만 `error_message`에 남긴다.
- **영벡터** = 차원은 그대로(1536)이고 모든 값이 0이라 노름(길이)이 0인 벡터. 코사인 유사도를 정의할 수 없어서 임베딩 없음으로 본다. SQL 판정은 `(embedding <#> embedding) < 0`이다 (`<#>`는 음의 내적이라, 제곱 노름이 0보다 클 때만 참).
- 실행 기록만 남기고 결과는 넣지 않는다. 같은 기준 기사의 다른 평가 시각 결과는 그대로다.
- **같은 키에 정상 결과가 있으면 덮어쓰지 않는다.** 같은 `(기준 기사, 평가 시각)`에 이미 `ok` · `empty` 실행 기록이 있으면 `input_error`는 저장하지 않고 기존 결과를 남긴다 (나중에 임베딩이 지워져도 그 시각의 정상 결과는 유지). 호출 결과로는 `input_error`를 돌려준다.
- 명세 F903의 "갱신 실패"(DB 오류 등)는 입력 오류가 아니다. 트랜잭션을 롤백해 기존 결과를 남기고, 실행 기록도 쓰지 않는다.

## 후보

두 후보군을 합치고 기사 ID로 중복을 없앤다. 두 후보군에 **같은 점수 함수**를 쓴다.

| 후보군 | 조건 | 최대 |
| --- | --- | --- |
| 의미 후보 | 코사인 거리(`<=>`)가 가까운 순, 같으면 ID 오름차순 | 50개 |
| 최근 후보 | `as_of - 720시간(30일) < published_at`, 최신 발행 순, 같으면 ID 오름차순 | 200개 |

- **의미 후보는 HNSW 인덱스를 쓰지 않고 정확히 정렬한다** (`ORDER BY (embedding <=> 기준) + 0, id`). HNSW는 근사 검색이라 필터와 같이 쓰면 50개보다 적게 나오거나 실행마다 달라질 수 있어서, 같은 `as_of`면 같은 결과라는 규칙을 지키려고 정확 정렬을 고른다. 대가로 후보 기사 수만큼 거리를 계산한다 (기사 수가 수만 건을 넘으면 다시 검토).
- 기준 기사와 두 후보군은 한 SQL 문으로 읽는다 (같은 스냅숏). 기준 기사가 입력 오류면 후보를 읽지 않는다.
- `candidate_count` = 두 후보군을 합친 뒤의 기사 수 (기준 기사 제외).

두 후보군 모두 SQL에서 먼저 뺀다.

- 기준 기사 자신
- 임베딩이 없는 기사 (`embedding_status <> 'done'` 또는 `embedding` null)
- 미래 기사 (`published_at > as_of` 또는 `collected_at > as_of`)

`is_excluded`의 `self` · `future`는 SQL이 놓쳤을 때를 위한 안전망이다.

- 의미 유사도는 SQL에서 `1 - (embedding <=> 기준 임베딩)`으로 계산한다. 후보 임베딩이 영벡터라 값이 없거나(`NULL` · `NaN` · 무한대) 계산할 수 없으면 0으로 넘긴다. 그러면 `low_similarity`로 빠진다 (제외 순서는 그대로).

## 점수 (`features.score`)

항목마다 0~1 점수를 내고 가중치를 곱해 더한다. 가중치 합이 1.0이라 종합 점수도 0~1이다.

| 항목 | 컬럼 | 계산 | 가중치 |
| --- | --- | --- | --- |
| 의미 유사도 | `score_semantic` | SQL이 넘긴 `similarity`를 0~1로 자름 | 0.35 |
| 같은 기업 | `score_company` | `company_ids` Jaccard | 0.15 |
| 같은 기술 | `score_skill` | `skill_slugs` Jaccard | 0.15 |
| 키워드 겹침 | `score_keyword` | `keywords` Jaccard (소문자로 비교) | 0.10 |
| 제목 겹침 | `score_title` | 정규화한 제목의 글자 2-gram Jaccard | 0.05 |
| 같은 분류 | `score_category` | `category`가 같으면 1. 둘 다 `기타`면 0 | 0.05 |
| 후보 최신성 | `score_recency` | `exp(-후보 나이(일) / 14)`. 나이 = `as_of - published_at`, 음수면 0 | 0.10 |
| 보도 시점 근접도 | `score_time_gap` | `exp(-|두 기사 발행 시각 차이(일)| / 7)` | 0.05 |

- Jaccard는 두 집합이 모두 비어 있으면 0이다.
- **제목 정규화:** NFKC → 소문자 → 한글 · 영문 · 숫자만 남긴다. 한글은 띄어쓰기가 흔들려서 단어보다 글자 2-gram을 쓴다.
- **반올림:** 항목 점수는 소수 4자리로 반올림해 저장한다. 종합 점수는 **반올림 전** 항목 값으로 계산한 뒤 4자리로 반올림한다 (저장 컬럼 `NUMERIC(5,4)`).
- **임계값 · 순위는 반올림한 값으로 비교한다.** `score`가 돌려주는 `ScoreBreakdown`이 이미 반올림한 값이고, `is_excluded` · `rank_key`는 그 값을 그대로 쓴다. 그래서 저장된 점수만 보고도 제외 · 순위를 다시 따라갈 수 있다. 예: 의미 유사도 0.29996 → 0.3000이라 `low_similarity`가 아니다. 종합 점수 0.24996 → 0.2500이라 `low_score`가 아니다.

## 제외 (`features.is_excluded`)

아래 순서로 확인해 **처음 걸린 사유 하나만** 돌려준다. 사유별 건수는 `related_news_run.excluded_counts`에 그대로 모은다.

| 순서 | 사유 | 조건 |
| --- | --- | --- |
| 1 | `self` | 후보 = 기준 기사 |
| 2 | `future` | 후보의 `published_at` 또는 `collected_at` > `as_of` |
| 3 | `same_title` | 정규화한 제목이 같고 비어 있지 않음 (문장부호 · 띄어쓰기만 다른 같은 기사) |
| 4 | `low_similarity` | 의미 유사도 < 0.30 |
| 5 | `low_score` | 종합 점수 < 0.25 |

## 순위 (`features.rank_key`)

`sorted(통과한 후보, key=rank_key)` 뒤 앞에서 `top_n`개를 저장한다.

1. 종합 점수 내림차순
2. 의미 유사도 내림차순
3. 발행 시각 최신순
4. 기사 ID 오름차순

- 통과한 후보가 `top_n`보다 적으면 있는 만큼 저장한다. 0건이면 `empty`다.

## 출력

DDL 파일: 기존 DB는 `postgres/migrations/004_related_news.sql`(테이블) + `005_related_news_score_checks.sql`(항목 점수 제약), 새 DB는 `postgres/init.sql`. 모두 여러 번 실행해도 안전하다.

`python -m recommendation.setup_schema`는 004 · 005를 한 트랜잭션으로 실행한 뒤 두 테이블의 컬럼(이름 · 자료형 · NOT NULL)과 이름 붙은 제약이 아래 표와 같은지 확인한다. 다르면 롤백하고 실패한다. `IF NOT EXISTS`는 이미 있는 테이블을 고치지 않으므로, 모양이 다른 기존 테이블은 이 확인으로 잡는다.

### `related_news_run` (실행 기록)

| 컬럼 | 타입 | 규칙 |
| --- | --- | --- |
| `base_article_id` | `integer`, not null | 기준 기사. **FK 없음** (없는 기사 ID도 기록) |
| `evaluated_at` | `timestamptz`, not null | `--as-of` |
| `status` | `text`, not null | `ok` / `empty` / `input_error` |
| `candidate_count` | `integer`, not null, 기본 0 | SQL이 돌려준 후보 수 (두 후보군을 합친 뒤) |
| `result_count` | `integer`, not null, 기본 0 | 저장한 결과 수 |
| `excluded_counts` | `jsonb`, not null, 기본 `'{}'` | 제외 사유별 건수. 0건인 사유는 넣지 않는다. 예: `{"same_title": 1, "low_similarity": 1}` |
| `error_message` | `text`, not null, 기본 `''` | `input_error` 이유. 그 밖에는 `''` |
| `computed_at` | `timestamptz`, not null, 기본 `now()` | 계산한 시각 |

- PK: `(base_article_id, evaluated_at)`.
- 결과가 0건이어도 한 행 남긴다. 행이 없으면 계산하지 않은 것, `empty`면 계산했지만 결과가 없는 것이다.

### `related_news` (결과)

| 컬럼 | 타입 | 규칙 |
| --- | --- | --- |
| `base_article_id` | `integer`, not null, FK → `news_article.id` cascade | 기준 기사 |
| `evaluated_at` | `timestamptz`, not null | 실행 기록과 같은 값 |
| `rank` | `smallint`, not null, ≥ 1 | 1부터 |
| `related_article_id` | `integer`, not null, FK → `news_article.id` cascade | 추천 기사, 기준 기사와 달라야 함 |
| `score` | `numeric(5,4)`, not null, 0~1 | 종합 점수 |
| `score_semantic` ~ `score_time_gap` | `numeric(5,4)`, not null, 0~1 | 항목별 점수 8개 (위 "점수" 표의 컬럼) |
| `computed_at` | `timestamptz`, not null | 실행 기록과 같은 값 |

- PK: `(base_article_id, evaluated_at, rank)`. unique: `(base_article_id, evaluated_at, related_article_id)`.
- FK `(base_article_id, evaluated_at)` → `related_news_run` cascade. 실행 기록을 지우면 결과도 지워진다.
- CHECK: `rank >= 1`, `score` 0~1, 항목 점수 8개 0~1(`ck_related_news_item_scores`), 기준 기사 ≠ 추천 기사(`ck_related_news_not_self`).
- 인덱스: `related_article_id` (추천 기사가 지워질 때 cascade 조회).
- **ERD와 다른 점:** ERD는 서비스 DB 공통 규칙대로 `id bigint` PK와 `related_news.run_id`를 쓴다. 지금 뉴스 DB는 자연 키를 쓰고, 서비스 DB로 옮길 때 ERD대로 바꾼다.

### 서비스 조회

```sql
-- 기준 기사의 최신 결과 (input_error는 건너뛰고 마지막 정상 계산을 쓴다)
SELECT n.rank, n.related_article_id, n.score
FROM related_news n
JOIN (
    SELECT base_article_id, evaluated_at
    FROM related_news_run
    WHERE base_article_id = :article_id AND status IN ('ok', 'empty')
    ORDER BY evaluated_at DESC
    LIMIT 1
) r USING (base_article_id, evaluated_at)
ORDER BY n.rank;
```

## 저장 · 재실행 정책

한 기준 기사의 저장은 **한 트랜잭션**이다.

```sql
DELETE FROM related_news_run WHERE base_article_id = :base AND evaluated_at = :as_of;  -- 결과도 cascade
INSERT INTO related_news_run (...) VALUES (...);
INSERT INTO related_news (...) VALUES (...), ...;   -- 결과가 있을 때만
```

- 같은 `(기준 기사, 평가 시각)`을 다시 실행하면 통째로 교체한다. 키별 upsert만 하면 재실행에서 빠진 추천이 남기 때문이다 (8회차 날짜 단위 교체와 같은 이유).
- 중간에 실패하면 롤백되어 이전 결과가 그대로 남는다.
- 다른 평가 시각의 결과는 건드리지 않는다. 지난 평가 시각 결과를 지우는 정책은 아직 없다.
- 같은 입력 · 같은 `as_of`면 재실행 결과는 `computed_at`을 빼고 같아야 한다.
- **동시 실행:** 저장하는 실행은 `(기준 기사, 평가 시각)` 키로 advisory lock(`pg_advisory_xact_lock`)을 잡은 뒤 읽고 쓴다. 같은 키를 두 번 동시에 돌려도 하나씩 차례로 교체되어 결과가 섞이지 않는다. 격리 수준은 `READ COMMITTED`라 잠금을 기다린 뒤에는 새 스냅숏으로 읽는다.
- **`--dry-run`:** 읽기 전용 트랜잭션으로 계산만 하고 아무것도 쓰지 않는다 (잠금도 잡지 않음).
- `computed_at`은 실행 기록과 결과 행에 같은 값을 넣는다.

## 실행

| 명령 | 하는 일 | 종료 코드 |
| --- | --- | --- |
| `python -m recommendation.setup_schema` | 기존 뉴스 DB에 결과 테이블 만들기 (최초 1회, 여러 번 실행해도 안전) | 0 성공 |
| `python -m recommendation.run_recommendation --article-id 1 --as-of 2026-12-04T00:00:00Z [--top-n 5] [--dry-run]` | 기사 한 건 계산 · 저장, 결과를 JSON 한 줄로 출력 | 0 `ok` · `empty`, 2 `input_error` 또는 인자 오류 |
| `python -m recommendation.refresh_related_news --as-of 2026-12-04T00:00:00Z [--top-n 5]` | 정기 갱신 대상 전체 계산 · 저장 (DAG가 부름) | 0 실패 없음, 1 실패 1건 이상, 2 인자 오류 |

- `--article-id`는 PostgreSQL `integer` 범위여야 한다.
- 스킬 사전 경로는 기본 `config/skills.yaml`, 환경 변수 `NEWS_BATCH_SKILLS_PATH`가 있으면 그 파일 (Airflow 컨테이너).
- DB 오류 같은 실행 예외는 `input_error`가 아니라 예외로 올라온다. `run_recommendation`은 그대로 실패하고, `refresh_related_news`는 그 기사를 `failed`로 세고 다음 기사로 넘어간다.

`run_recommendation` 출력 (기준 기사 1, `--top-n 1`, 한 줄을 보기 좋게 펼침):

```json
{"base_article_id": 1, "evaluated_at": "2026-12-04T00:00:00Z", "computed_at": "2026-12-05T08:47:49.221436+00:00",
 "status": "ok", "candidate_count": 6, "excluded_counts": {"same_title": 1, "low_similarity": 1},
 "recommendations": [{"rank": 1, "related_article_id": 2,
   "score": {"semantic": 0.9507, "company": 1.0, "skill": 1.0, "keyword": 0.5, "title": 0.2222,
             "category": 1.0, "recency": 0.8904, "time_gap": 0.8669, "total": 0.8762}}],
 "error_message": "", "result_count": 1}
```

`refresh_related_news` 로그 (입력 오류 · 실행 예외는 기사마다 한 줄, 끝에 요약 한 줄. Airflow 태스크 로그에 남음):

```txt
WARNING:recommendation.refresh_related_news:article_id=7 input_error=embedding_missing
ERROR:recommendation.refresh_related_news:Recommendation failed for article_id=42
Traceback (most recent call last): ...
INFO:recommendation.refresh_related_news:as_of=2026-12-04T00:00:00+00:00 targets=8 ok=5 empty=1 input_error=1 failed=1 elapsed_seconds=0.412
```

## 대조 규칙 (F904)

| 확인 | 기대값 |
| --- | --- |
| `result_count` | = 그 실행의 `related_news` 행 수, ≤ `top_n` |
| `rank` | 1부터 빈틈 없이 `result_count`까지 |
| `score` 순서 | `rank`가 커질수록 같거나 작음 |
| `candidate_count` | ≥ `result_count` + `excluded_counts` 값의 합 (통과한 후보가 `top_n` 이하면 같음) |
| `status` | `input_error`면 `error_message`가 있고 결과 0행, `empty`면 결과 0행, `ok`면 1행 이상 |
| 결과에 없어야 하는 기사 | 기준 기사, 같은 제목, 미래 기사, 임베딩 없는 기사 |
| 같은 `as_of` 재실행 전후 | 결과 행의 MD5 같음 (`computed_at` 제외), 행 수 그대로 |

```sql
-- 결과 확인
SELECT r.status, r.candidate_count, r.result_count, r.excluded_counts, r.error_message,
       n.rank, n.related_article_id, n.score
FROM related_news_run r
LEFT JOIN related_news n USING (base_article_id, evaluated_at)
WHERE r.base_article_id = :article_id AND r.evaluated_at = :as_of
ORDER BY n.rank;
```

### 테스트 기사와 기대 결과

노션 "9회차 관통"의 테스트 기사 10개, `as_of = 2026-12-04T00:00:00Z`, 상위 5.

- 단위 테스트: `tests/test_recommendation_features.py` (점수 · 제외 · 순위), `tests/test_recommender.py` (DB 없이 계산 · 명령줄 · 갱신 배치).
- DB 테스트: `tests/test_recommender_integration.py`. 같은 기사를 Python fixture로 넣는다 (`fixture.sql` 대신). 1536차원 중 앞 3칸만 값. 일회용 pgvector DB `recommendation_test`가 필요하고 `RECOMMENDATION_TEST_DSN`이 없으면 건너뛴다. 테스트마다 임시 스키마에 `init.sql`과 004를 실행하고 끝나면 지운다.

| 기준 기사 | 기대 결과 |
| --- | --- |
| 1 | `ok`, 후보 6, 제외 `same_title` 1 · `low_similarity` 1, 결과 2(0.8762) → 3(0.6302) → 4(0.4638) → 9(0.4181) |
| 8 | `empty`, 결과 0행 |
| 7 (임베딩 없음) | `input_error`, `embedding_missing` |
| 999 (없는 기사) | `input_error`, `article_not_found` |
| 6 (발행이 미래) · 10 (수집이 미래) | `input_error`, `future_article` |
| 1 재실행 (같은 `as_of`) | 실행 기록 · 결과가 `computed_at`만 빼고 같음 |
