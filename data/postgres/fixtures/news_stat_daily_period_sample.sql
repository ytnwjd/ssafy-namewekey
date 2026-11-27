-- 기간 비교(F806) 개발용 news_stat_daily 샘플: 2026-11-07 ~ 2026-11-19 (11/12는 일부러 비움)
-- 실행 전 조건: migrations/003_news_stat_daily.sql 적용, storage.seed로 company 시드 완료
-- news_stat_daily_sample.sql(11/20 · 11/21)과 같이 넣으면 11/20 기준 14일 비교가 된다.
-- 여러 번 실행해도 같은 결과 (날짜 단위로 지우고 다시 넣음)
--
--   하루 기사 수 = 2 + (n * 3) % 5   (n = 11/07부터 며칠째, 값 2 ~ 6)
--   11/12 없음  → 리포트에서 "데이터 없는 날"로 표시되고 평균에서 빠지는지 확인
--
--   python -m report.daily_report --run-date 2026-11-20

BEGIN;

DELETE FROM news_stat_daily
WHERE stat_date BETWEEN '2026-11-07' AND '2026-11-19';

CREATE TEMP TABLE period_sample ON COMMIT DROP AS
SELECT d::date AS stat_date,
       (d::date - DATE '2026-11-07') AS n,
       2 + ((d::date - DATE '2026-11-07') * 3) % 5 AS total
FROM generate_series(DATE '2026-11-07', DATE '2026-11-19', INTERVAL '1 day') AS d
WHERE d::date <> DATE '2026-11-12';

-- 전체 합계 행 (카테고리 합 = 기사 수)
INSERT INTO news_stat_daily
    (stat_date, company_id, article_count, category_counts, top_keywords, top_skills, computed_at)
SELECT stat_date, NULL, total,
       jsonb_build_object(
           '규제·소송', 0, '투자·M&A', 0, '실적', total / 2, '채용', total - total / 2,
           '인사·조직', 0, '신사업·기술', 0, '기타', 0),
       CASE WHEN n % 2 = 0
            THEN '[{"keyword": "반도체", "count": 2}, {"keyword": "AI", "count": 1}, {"keyword": "보안", "count": 1}]'::jsonb
            ELSE '[{"keyword": "AI", "count": 2}, {"keyword": "반도체", "count": 1}]'::jsonb
       END,
       '[{"slug": "python", "count": 1}]'::jsonb,
       (stat_date + 1)::timestamp AT TIME ZONE 'Asia/Seoul' + INTERVAL '1 hour 5 minutes'
FROM period_sample;

-- 기업별 행 (각 기업 1 ~ 합계 범위, company가 시드되어 있지 않으면 그 행은 건너뜀)
INSERT INTO news_stat_daily
    (stat_date, company_id, article_count, category_counts, top_keywords, top_skills, computed_at)
SELECT p.stat_date, c.id, v.article_count, '{}'::jsonb, '[]'::jsonb, '[]'::jsonb,
       (p.stat_date + 1)::timestamp AT TIME ZONE 'Asia/Seoul' + INTERVAL '1 hour 5 minutes'
FROM period_sample p
CROSS JOIN LATERAL (VALUES
    ('네이버', p.total - 1),
    ('카카오', 1 + p.n % 2),
    ('토스', CASE WHEN p.n % 3 = 0 THEN 1 END)
) AS v(name, article_count)
JOIN company c ON c.name = v.name
WHERE v.article_count IS NOT NULL;

COMMIT;
