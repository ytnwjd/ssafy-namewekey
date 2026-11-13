-- TEST ONLY: remove the transient sink fault after the failure has been observed.
DROP TRIGGER IF EXISTS b06_test_transient_failure ON news_article;
DROP FUNCTION IF EXISTS b06_test_transient_failure();
