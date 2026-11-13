-- TEST ONLY: install only in the isolated news-b06-verify database.
CREATE OR REPLACE FUNCTION b06_test_transient_failure() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.url LIKE 'https://pipeline-test.invalid/b06/%/db-recovery' THEN
        RAISE EXCEPTION 'B-06 temporary sink failure' USING ERRCODE = '40001';
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS b06_test_transient_failure ON news_article;
CREATE TRIGGER b06_test_transient_failure
BEFORE INSERT OR UPDATE ON news_article
FOR EACH ROW EXECUTE FUNCTION b06_test_transient_failure();
