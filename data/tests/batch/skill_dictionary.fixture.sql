-- Dedicated input schema and synthetic articles for the full dictionary test.
CREATE TABLE skill_dictionary_fixture_marker (id integer PRIMARY KEY CHECK (id = 12));
INSERT INTO skill_dictionary_fixture_marker VALUES (12);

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
    company_id integer REFERENCES company(id),
    PRIMARY KEY (article_id, company_id)
);

INSERT INTO company (id, name) VALUES
    (11, 'Fixture Korean'), (22, 'Fixture English'),
    (33, 'Fixture Nested'), (44, 'Fixture Independent'), (55, 'Fixture Ranking');

INSERT INTO news_article VALUES
    (1, '2026-11-25 15:00:00Z', 'C++ C# .NET Java', '파이썬 파이썬', '신사업·기술', '{}'),
    (2, '2026-11-26 00:00:00Z', 'JavaScript', 'PyTHon PYTHON3', '신사업·기술', '{}'),
    (3, '2026-11-26 01:00:00Z', 'Docker Compose', NULL, '신사업·기술', '{}'),
    (4, '2026-11-26 02:00:00Z', 'React.js, React Native', NULL, '신사업·기술', '{}'),
    (5, '2026-11-26 03:00:00Z', 'Hadoop Linux Flink Redux Pinia Kotlin', NULL, '신사업·기술', '{}'),
    (6, '2026-11-26 14:59:59.999999Z', 'xC++ xC# x.NET', '파이썬은', '신사업·기술', '{}');

INSERT INTO article_company VALUES (1, 11), (2, 22), (3, 33), (4, 44), (5, 55), (6, 22);
