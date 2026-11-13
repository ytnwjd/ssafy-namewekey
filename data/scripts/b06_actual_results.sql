-- Actual result notes for the 2026-11-13 GMS run (gms-verify-001):
-- initial vector: done, dimension 1536, model text-embedding-3-small,
-- fingerprint 6d35d06a179af7e91dc5564c79c8bf67.
-- After company-add, the fingerprint stayed identical and company_links=2.
-- With the no-GMS override, revised content was stored with failed status and
-- NULL vector/model. After restoring GMS, --limit 5 scheduled 4, succeeded 4,
-- failed 0, skipped 0, remaining 0. The revised article is done again below.
SELECT a.url, a.title, a.summary, a.embedding_status,
       vector_dims(a.embedding) AS vector_dim,
       a.embedding_model,
       md5(a.embedding::text) AS embedding_fingerprint,
       count(DISTINCT ac.company_id) AS company_links
FROM news_article a
LEFT JOIN article_company ac ON ac.article_id = a.id
WHERE a.url = 'https://pipeline-test.invalid/b06/gms-verify-001/state'
GROUP BY a.id;

SELECT url, title, embedding_status,
       embedding IS NULL AS vector_is_null,
       embedding_model, vector_dims(embedding) AS vector_dim,
       md5(embedding::text) AS embedding_fingerprint
FROM news_article
WHERE url = 'https://pipeline-test.invalid/b06/gms-verify-001/state';

SELECT count(*) AS backfill_remaining
FROM news_article
WHERE embedding IS NULL OR embedding_status IN ('pending', 'failed');

SELECT embedding_model, count(*) AS completed_vectors
FROM news_article
WHERE embedding_status = 'done' AND embedding IS NOT NULL
GROUP BY embedding_model
ORDER BY embedding_model;

-- Same-model cosine distance top five; the reference article is excluded.
WITH reference AS (
    SELECT id, embedding, embedding_model
    FROM news_article
    WHERE url = 'https://pipeline-test.invalid/b06/gms-verify-001/state'
      AND embedding IS NOT NULL
      AND embedding_status = 'done'
)
SELECT candidate.id, candidate.url, candidate.title,
       candidate.embedding_model,
       candidate.embedding <=> reference.embedding AS cosine_distance
FROM reference
JOIN news_article candidate
  ON candidate.embedding_model = reference.embedding_model
WHERE candidate.id <> reference.id
  AND candidate.embedding_status = 'done'
  AND candidate.embedding IS NOT NULL
ORDER BY candidate.embedding <=> reference.embedding
LIMIT 5;
