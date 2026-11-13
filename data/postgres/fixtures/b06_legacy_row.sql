-- Seed one harmless pre-migration row in the isolated B-06 verification DB.
INSERT INTO news_source (name, type, base_url)
VALUES ('naver_news', 'api', 'https://example.invalid')
ON CONFLICT (name) DO NOTHING;

INSERT INTO news_article (
    url, source_id, title, summary, publisher, published_at, collected_at, content_hash
)
SELECT
    'https://pipeline-test.invalid/b06/migration-survivor',
    id,
    'B-06 migration survivor',
    NULL,
    NULL,
    now(),
    now(),
    'b06-pre-migration-row'
FROM news_source
WHERE name = 'naver_news'
ON CONFLICT (url) DO NOTHING;
