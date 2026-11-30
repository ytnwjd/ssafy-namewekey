-- 리포트 개발용 news_stat_daily 샘플 (Spark Job 완성 전)
-- 실행 전 조건: migrations/003_news_stat_daily.sql 적용, storage.seed로 company 시드 완료
-- 여러 번 실행해도 같은 결과 (날짜 단위로 지우고 다시 넣음)
--
--   2026-11-20: 정상 (전체 6건, 기업 3곳)
--   2026-11-21: 빈 입력 (합계 행만, article_count 0)
--
-- 실제 news_article과 맞춘 값이 아니라서 리포트의 "입력 조회 건수 = 합계 행 기사 수"는
-- 불일치로 나올 수 있다. 불일치 표시가 제대로 되는지 보는 용도로도 쓴다.
--
--   python -m report.daily_report --run-date 2026-11-20
--   python -m report.daily_report --run-date 2026-11-21

BEGIN;

DELETE FROM news_stat_daily WHERE stat_date IN ('2026-11-20', '2026-11-21');

-- 2026-11-20 전체 합계 행
INSERT INTO news_stat_daily
    (stat_date, company_id, article_count, category_counts, top_keywords, top_skills, computed_at)
VALUES (
    '2026-11-20', NULL, 6,
    '{"규제·소송": 0, "투자·M&A": 1, "실적": 2, "채용": 1, "인사·조직": 0, "신사업·기술": 2, "기타": 0}',
    '[{"keyword": "AI", "count": 3}, {"keyword": "반도체", "count": 2}, {"keyword": "클라우드", "count": 1}]',
    '[{"slug": "python", "count": 2}, {"slug": "kubernetes", "count": 1}]',
    '2026-11-20T16:05:00Z'
);

-- 2026-11-20 기업별 행 (company가 시드되어 있지 않으면 그 행은 건너뜀)
INSERT INTO news_stat_daily
    (stat_date, company_id, article_count, category_counts, top_keywords, top_skills, computed_at)
SELECT '2026-11-20', c.id, v.article_count, v.category_counts::jsonb, '[]', '[]', '2026-11-20T16:05:00Z'
FROM (VALUES
    ('네이버', 3, '{"규제·소송": 0, "투자·M&A": 0, "실적": 1, "채용": 0, "인사·조직": 0, "신사업·기술": 2, "기타": 0}'),
    ('카카오', 2, '{"규제·소송": 0, "투자·M&A": 1, "실적": 1, "채용": 0, "인사·조직": 0, "신사업·기술": 0, "기타": 0}'),
    ('토스',   1, '{"규제·소송": 0, "투자·M&A": 0, "실적": 0, "채용": 1, "인사·조직": 0, "신사업·기술": 0, "기타": 0}')
) AS v(name, article_count, category_counts)
JOIN company c ON c.name = v.name;

-- 2026-11-21 빈 입력: 합계 행 1개
INSERT INTO news_stat_daily
    (stat_date, company_id, article_count, category_counts, top_keywords, top_skills, computed_at)
VALUES (
    '2026-11-21', NULL, 0,
    '{"규제·소송": 0, "투자·M&A": 0, "실적": 0, "채용": 0, "인사·조직": 0, "신사업·기술": 0, "기타": 0}',
    '[]', '[]',
    '2026-11-21T16:05:00Z'
);

COMMIT;
