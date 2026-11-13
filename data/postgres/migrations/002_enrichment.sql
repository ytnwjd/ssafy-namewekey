-- B-04: apply after the base schema on existing PostgreSQL 16 databases.
-- Safe to run more than once; existing article rows and pgdata are preserved.
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE news_article
    ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT '기타',
    ADD COLUMN IF NOT EXISTS keywords TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS embedding vector(1536),
    ADD COLUMN IF NOT EXISTS embedding_model TEXT,
    ADD COLUMN IF NOT EXISTS embedding_status TEXT NOT NULL DEFAULT 'pending';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'news_article'::regclass
          AND conname = 'chk_news_article_embedding_status'
    ) THEN
        ALTER TABLE news_article
            ADD CONSTRAINT chk_news_article_embedding_status
            CHECK (embedding_status IN ('done', 'failed', 'pending'));
    END IF;
END;
$$;

CREATE INDEX IF NOT EXISTS idx_news_article_embedding_hnsw
    ON news_article USING hnsw (embedding vector_cosine_ops);
