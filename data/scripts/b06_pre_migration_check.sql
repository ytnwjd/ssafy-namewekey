SELECT count(*) AS enrichment_embedding_column_before_migration
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND table_name = 'news_article'
  AND column_name = 'embedding';

SELECT url, title
FROM news_article
WHERE url = 'https://pipeline-test.invalid/b06/migration-survivor';
