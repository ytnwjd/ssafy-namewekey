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
