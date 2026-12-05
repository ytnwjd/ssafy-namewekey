-- 9회차 후속: related_news 항목 점수 8개도 0~1로 제한한다.
-- 004로 이미 만든 테이블에 제약을 더한다. 새 DB는 init.sql에 같은 제약이 들어 있다.
-- python -m recommendation.setup_schema 로 004와 함께 실행된다 (여러 번 실행해도 안전).
-- 범위를 벗어난 기존 행이 있으면 실패하고 트랜잭션이 롤백된다.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'related_news'::regclass
          AND conname = 'ck_related_news_item_scores'
    ) THEN
        ALTER TABLE related_news ADD CONSTRAINT ck_related_news_item_scores CHECK (
            score_semantic BETWEEN 0 AND 1 AND score_company BETWEEN 0 AND 1
            AND score_skill BETWEEN 0 AND 1 AND score_keyword BETWEEN 0 AND 1
            AND score_title BETWEEN 0 AND 1 AND score_category BETWEEN 0 AND 1
            AND score_recency BETWEEN 0 AND 1 AND score_time_gap BETWEEN 0 AND 1
        );
    END IF;
END $$;
