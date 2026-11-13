SELECT extname
FROM pg_extension
WHERE extname = 'vector';

SELECT column_name, udt_name
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND table_name = 'news_article'
  AND column_name IN ('category', 'keywords', 'embedding', 'embedding_model', 'embedding_status')
ORDER BY column_name;

SELECT url, embedding_status, embedding IS NULL AS vector_is_null,
       vector_dims(embedding) AS vector_dim
FROM news_article
WHERE url = 'https://pipeline-test.invalid/b06/migration-survivor';
