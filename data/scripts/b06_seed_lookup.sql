INSERT INTO news_source (name, type, base_url)
VALUES ('naver_news', 'api', 'https://example.invalid')
ON CONFLICT (name) DO NOTHING;

INSERT INTO company (name)
VALUES (U&'\C0BC\C131\C804\C790'), (U&'\CE74\CE74\C624')
ON CONFLICT (name) DO NOTHING;
