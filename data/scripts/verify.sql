-- 제출용 검증 쿼리 모음. KST 표시는 AT TIME ZONE 'Asia/Seoul' 사용.

-- 1) 테이블별 행 수
SELECT 'company' AS table_name, count(*) FROM company
UNION ALL SELECT 'news_source', count(*) FROM news_source
UNION ALL SELECT 'news_article', count(*) FROM news_article
UNION ALL SELECT 'article_company', count(*) FROM article_company
UNION ALL SELECT 'collect_log', count(*) FROM collect_log;

-- 2) 최근 저장 기사 10건 (제목·출처·발행/수집 시각 KST 표시)
SELECT
    a.title,
    s.name AS source,
    a.published_at AT TIME ZONE 'Asia/Seoul' AS published_at_kst,
    a.collected_at AT TIME ZONE 'Asia/Seoul' AS collected_at_kst
FROM news_article a
JOIN news_source s ON s.id = a.source_id
ORDER BY a.collected_at DESC
LIMIT 10;

-- 3) URL 중복 확인 (0건이어야 함 — F604)
SELECT url, count(*)
FROM news_article
GROUP BY url
HAVING count(*) > 1;

-- 4) 수집원별 저장 건수
SELECT s.name AS source, count(*) AS article_count
FROM news_article a
JOIN news_source s ON s.id = a.source_id
GROUP BY s.name
ORDER BY article_count DESC;

-- 5) 기업별 기사 수
SELECT c.name AS company, count(*) AS article_count
FROM article_company ac
JOIN company c ON c.id = ac.company_id
GROUP BY c.name
ORDER BY article_count DESC;

-- 6) 최근 collect_log 10건
SELECT
    source, status, fetched, valid, skipped,
    inserted, updated, unchanged, failed,
    started_at AT TIME ZONE 'Asia/Seoul' AS started_at_kst,
    finished_at AT TIME ZONE 'Asia/Seoul' AS finished_at_kst,
    error_message
FROM collect_log
ORDER BY finished_at DESC
LIMIT 10;

-- 7) 샘플 저장 스크립트가 만든 기사와 기업 연결 (스크립트 실행별 URL)
SELECT
    a.url,
    a.title,
    a.summary,
    a.publisher,
    s.name AS source,
    c.name AS company,
    a.published_at AT TIME ZONE 'Asia/Seoul' AS published_at_kst,
    a.collected_at AT TIME ZONE 'Asia/Seoul' AS collected_at_kst,
    a.updated_at AT TIME ZONE 'Asia/Seoul' AS updated_at_kst,
    a.content_hash
FROM news_article a
JOIN news_source s ON s.id = a.source_id
LEFT JOIN article_company ac ON ac.article_id = a.id
LEFT JOIN company c ON c.id = ac.company_id
WHERE a.url LIKE 'https://storage-verification.invalid/%'
ORDER BY a.collected_at DESC, c.name;

-- 8) 저장 검증용 실행 로그 (최신 실행 결과와 실패 사유)
SELECT
    source, status, fetched, valid, skipped,
    inserted, updated, unchanged, failed,
    started_at AT TIME ZONE 'Asia/Seoul' AS started_at_kst,
    finished_at AT TIME ZONE 'Asia/Seoul' AS finished_at_kst,
    error_message
FROM collect_log
WHERE source = 'naver_news'
ORDER BY finished_at DESC
LIMIT 10;

-- 9) URL 또는 기사-기업 연결 중복 (두 조회 모두 0행이어야 함)
SELECT url, count(*)
FROM news_article
GROUP BY url
HAVING count(*) > 1;

SELECT article_id, company_id, count(*)
FROM article_company
GROUP BY article_id, company_id
HAVING count(*) > 1;
