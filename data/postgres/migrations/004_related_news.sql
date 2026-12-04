-- 9회차: 관련 뉴스 추천 결과와 실행 기록
-- 기존 DB에 적용한다. python -m recommendation.setup_schema 로 실행해도 된다 (여러 번 실행해도 안전).
-- 계약: data/docs/recommendation-contract.md
--   - 키: (기준 기사, 평가 시각). 평가 시각은 실행 인자 --as-of (UTC)
--   - 재실행: 한 트랜잭션에서 같은 키의 related_news_run 행을 지우고(결과도 CASCADE로 지워짐)
--     실행 기록 → 결과 순서로 다시 넣는다. 실패하면 롤백되어 이전 결과가 남는다.
--   - 서비스 조회: 기준 기사의 status IN ('ok', 'empty') 중 가장 최근 evaluated_at의 결과를 rank 순서로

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

-- 추천 결과. 점수는 모두 0~1, 소수 4자리 (features.ScoreBreakdown)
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
    CONSTRAINT ck_related_news_not_self CHECK (base_article_id <> related_article_id)
);

-- 추천된 기사가 지워질 때 CASCADE로 찾는 용도
CREATE INDEX IF NOT EXISTS ix_related_news_related
    ON related_news (related_article_id);
