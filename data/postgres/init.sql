-- de-pjt 뉴스 수집/저장 스키마
-- 시간대 기준: 모든 timestamptz 컬럼은 UTC로 저장한다.
--   원본에 timezone 정보가 없으면 KST(Asia/Seoul)로 간주한 뒤 UTC로 변환해 넣는다.
--   화면 표시는 KST로 변환해서 보여준다.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS company (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,           -- 기업 공식 명칭
    aliases     TEXT[] NOT NULL DEFAULT '{}'    -- 매칭에 쓰는 별칭 목록
);

CREATE TABLE IF NOT EXISTS news_source (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,           -- 예: "naver_news", "rss_xxx"
    type        TEXT NOT NULL CHECK (type IN ('api', 'rss')),
    base_url    TEXT                            -- 참고용 기본 URL, 없어도 됨
);

CREATE TABLE IF NOT EXISTS news_article (
    id              SERIAL PRIMARY KEY,
    url             TEXT NOT NULL UNIQUE,       -- 정규화된 원문 URL, 중복 판별 기준(F604)
    source_id       INTEGER NOT NULL REFERENCES news_source(id),
    title           TEXT NOT NULL,
    summary         TEXT,                       -- 요약 없을 수 있음
    publisher       TEXT,                       -- 언론사, 없을 수 있음
    published_at    TIMESTAMPTZ NOT NULL,        -- 원문 발행 시각(UTC 저장). 없으면 collected_at으로 대체
    collected_at    TIMESTAMPTZ NOT NULL,        -- 최초 수집 시각(UTC)
    updated_at      TIMESTAMPTZ,                 -- 내용이 바뀌어 갱신된 시각(UTC). 갱신 이력 없으면 NULL
    content_hash    TEXT NOT NULL,               -- title+summary 기준 해시. 변경 감지(F604)에 사용
    category        TEXT NOT NULL DEFAULT '기타',
    keywords        TEXT[] NOT NULL DEFAULT '{}',
    embedding       vector(1536),
    embedding_model TEXT,
    embedding_status TEXT NOT NULL DEFAULT 'pending',
    CONSTRAINT chk_news_article_embedding_status
        CHECK (embedding_status IN ('done', 'failed', 'pending'))
);

CREATE INDEX IF NOT EXISTS idx_news_article_published_at ON news_article (published_at);
CREATE INDEX IF NOT EXISTS idx_news_article_embedding_hnsw
    ON news_article USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS article_company (
    article_id  INTEGER NOT NULL REFERENCES news_article(id) ON DELETE CASCADE,
    company_id  INTEGER NOT NULL REFERENCES company(id) ON DELETE CASCADE,
    PRIMARY KEY (article_id, company_id)
);

CREATE TABLE IF NOT EXISTS collect_log (
    id              SERIAL PRIMARY KEY,
    source          TEXT NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL,
    finished_at     TIMESTAMPTZ NOT NULL,
    fetched         INTEGER NOT NULL,            -- 수집원에서 받은 원본 건수
    valid           INTEGER NOT NULL,            -- 정제·검증 통과 건수
    skipped         INTEGER NOT NULL,            -- 검증 실패로 건너뛴 건수
    inserted        INTEGER NOT NULL,
    updated         INTEGER NOT NULL,
    unchanged       INTEGER NOT NULL,
    failed          INTEGER NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('success', 'partial', 'failed')),
    error_message   TEXT                         -- 실패 사유 요약 (여러 건이면 세미콜론 등으로 join)
);

-- 8회차: 기업 뉴스 일별 통계 (기존 DB에는 migrations/003_news_stat_daily.sql로 적용)
CREATE TABLE IF NOT EXISTS news_stat_daily (
    id              BIGSERIAL PRIMARY KEY,
    stat_date       DATE NOT NULL,               -- 집계 날짜(KST), collected_at 기준
    company_id      INTEGER REFERENCES company(id),  -- NULL = 그날 전체 합계 행
    article_count   INTEGER NOT NULL CHECK (article_count >= 0),
    category_counts JSONB NOT NULL DEFAULT '{}',
    top_keywords    JSONB NOT NULL DEFAULT '[]',
    top_skills      JSONB NOT NULL DEFAULT '[]',
    computed_at     TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_news_stat_daily_date_company UNIQUE NULLS NOT DISTINCT (stat_date, company_id)
);

CREATE INDEX IF NOT EXISTS ix_news_stat_daily_company_date
    ON news_stat_daily (company_id, stat_date);

-- 9회차: 관련 뉴스 추천 결과와 실행 기록
-- 기존 DB에는 migrations/004_related_news.sql, 005_related_news_score_checks.sql로 적용
-- 기준 기사 한 건을 한 평가 시각에 계산한 기록. 결과가 0건이어도 한 행 남긴다
CREATE TABLE IF NOT EXISTS related_news_run (
    base_article_id INTEGER     NOT NULL,              -- FK 없음: 없는 기사(input_error)도 기록
    evaluated_at    TIMESTAMPTZ NOT NULL,              -- --as-of
    status          TEXT        NOT NULL CHECK (status IN ('ok', 'empty', 'input_error')),
    candidate_count INTEGER     NOT NULL DEFAULT 0 CHECK (candidate_count >= 0),
    result_count    INTEGER     NOT NULL DEFAULT 0 CHECK (result_count >= 0),
    excluded_counts JSONB       NOT NULL DEFAULT '{}', -- {"same_title": 1, "low_similarity": 1}
    error_message   TEXT        NOT NULL DEFAULT '',   -- input_error 이유. 예: article_not_found
    computed_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (base_article_id, evaluated_at)
);

-- 추천 결과. 점수는 모두 0~1, 소수 4자리
CREATE TABLE IF NOT EXISTS related_news (
    base_article_id    INTEGER      NOT NULL REFERENCES news_article(id) ON DELETE CASCADE,
    evaluated_at       TIMESTAMPTZ  NOT NULL,
    rank               SMALLINT     NOT NULL CHECK (rank >= 1),
    related_article_id INTEGER      NOT NULL REFERENCES news_article(id) ON DELETE CASCADE,
    score              NUMERIC(5,4) NOT NULL CHECK (score BETWEEN 0 AND 1),
    score_semantic     NUMERIC(5,4) NOT NULL,
    score_company      NUMERIC(5,4) NOT NULL,
    score_skill        NUMERIC(5,4) NOT NULL,
    score_keyword      NUMERIC(5,4) NOT NULL,
    score_title        NUMERIC(5,4) NOT NULL,
    score_category     NUMERIC(5,4) NOT NULL,
    score_recency      NUMERIC(5,4) NOT NULL,
    score_time_gap     NUMERIC(5,4) NOT NULL,
    computed_at        TIMESTAMPTZ  NOT NULL,          -- 실행 기록과 같은 값
    PRIMARY KEY (base_article_id, evaluated_at, rank),
    CONSTRAINT uq_related_news_related UNIQUE (base_article_id, evaluated_at, related_article_id),
    CONSTRAINT fk_related_news_run FOREIGN KEY (base_article_id, evaluated_at)
        REFERENCES related_news_run (base_article_id, evaluated_at) ON DELETE CASCADE,
    CONSTRAINT ck_related_news_not_self CHECK (base_article_id <> related_article_id),
    CONSTRAINT ck_related_news_item_scores CHECK (
        score_semantic BETWEEN 0 AND 1 AND score_company BETWEEN 0 AND 1
        AND score_skill BETWEEN 0 AND 1 AND score_keyword BETWEEN 0 AND 1
        AND score_title BETWEEN 0 AND 1 AND score_category BETWEEN 0 AND 1
        AND score_recency BETWEEN 0 AND 1 AND score_time_gap BETWEEN 0 AND 1
    )
);

-- 추천된 기사가 지워질 때 CASCADE로 찾는 용도
CREATE INDEX IF NOT EXISTS ix_related_news_related
    ON related_news (related_article_id);
