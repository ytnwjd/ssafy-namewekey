-- F805 synthetic schema, mounted only in the isolated fixture PostgreSQL.
CREATE TABLE company (
    id integer PRIMARY KEY,
    name text NOT NULL,
    aliases text[] NOT NULL DEFAULT '{}'
);
CREATE TABLE news_article (
    id integer PRIMARY KEY,
    collected_at timestamptz NOT NULL,
    title text NOT NULL,
    summary text,
    category text,
    keywords text[]
);
CREATE TABLE article_company (
    article_id integer REFERENCES news_article(id),
    company_id integer NOT NULL REFERENCES company(id),
    PRIMARY KEY (article_id, company_id)
);
INSERT INTO company VALUES (11, 'Acme', ARRAY['Acme Labs']), (22, 'ExampleCo', '{}'),
                           (33, 'Global Name', ARRAY['GLOB']);
INSERT INTO news_article VALUES
    (1, '2026-11-25 14:59:59.999999Z', 'Excluded', NULL, 'Excluded', NULL),
    (2, '2026-11-25 15:00:00Z', 'Python python C++ XC++ C# .NET', NULL, '신사업·기술',
     ARRAY['Beta', 'beta', 'alpha', NULL, 'alpha', ' ', 'ACME', 'acme LABS', 'glob']),
    (3, '2026-11-26 00:00:00Z', 'JavaScript CPython', 'PYTHON3', '채용',
     ARRAY['BETA', 'gamma', 'eXAMPleCo', 'global NAME']),
    (4, '2026-11-26 14:59:59.999999Z', 'CPythonista', 'apache spark', 'Unregistered', NULL),
    (5, '2026-11-26 15:00:00Z', 'Next-day', NULL, 'Excluded', NULL),
    (6, '2026-11-26 00:00:00Z', 'JAVA', NULL, '실적', ARRAY['Gamma']),
    (7, '2026-11-26 05:00:00Z', 'xC++ xC# x.NET', NULL, NULL, NULL);
INSERT INTO article_company VALUES (2, 11), (2, 22), (3, 11), (5, 11);
