-- 8회차: 기업 뉴스 일별 통계 (Airflow → Spark 배치 결과)
-- 기존 DB에 적용한다. 
-- 계약: data/docs/batch-contract.md "출력: news_stat_daily"
--   - stat_date: 집계 날짜(KST). news_article.collected_at 기준 그날 00:00 ~ 다음 날 00:00 KST (끝 제외)
--   - company_id NULL = 그날 전체 합계 행. 기사가 0건인 날도 합계 행 1개를 남긴다.
--   - 재실행: 같은 stat_date 행을 지우고 다시 넣는 것을 한 트랜잭션으로 처리한다.

CREATE TABLE IF NOT EXISTS news_stat_daily (
    id              BIGSERIAL PRIMARY KEY,
    stat_date       DATE NOT NULL,
    company_id      INTEGER REFERENCES company(id),       -- NULL = 전체 합계 행. 삭제 규칙 restrict(기본)
    article_count   INTEGER NOT NULL CHECK (article_count >= 0),
    category_counts JSONB NOT NULL DEFAULT '{}',          -- {"채용": 3, ...} 카테고리 7개 모두
    top_keywords    JSONB NOT NULL DEFAULT '[]',          -- [{"keyword": "...", "count": 5}] 상위 10개
    top_skills      JSONB NOT NULL DEFAULT '[]',          -- [{"slug": "python", "count": 3}] 상위 10개
    computed_at     TIMESTAMPTZ NOT NULL,                 -- Spark가 계산한 시각(UTC)
    CONSTRAINT uq_news_stat_daily_date_company UNIQUE NULLS NOT DISTINCT (stat_date, company_id)
);

CREATE INDEX IF NOT EXISTS ix_news_stat_daily_company_date
    ON news_stat_daily (company_id, stat_date);
