"""뉴스 DB(data/postgres) 기사를 서비스 DB(company_news)로 복사한다.

- 복사하기 전에 서비스 기업 목록을 뉴스 DB company 테이블에 넣는다 (push_companies).
  수집기(COMPANY_SOURCE=db)가 이 목록으로 검색 · 매칭해서, 사용자가 추가한 기업도 기사가 잡힌다.

- 뉴스 DB의 company와 서비스 DB의 Company는 id가 다르므로 이름 · 별칭으로 짝을 짓는다.
  양쪽 모두 make_name_key(공백 제거 · 소문자)로 비교한다.
- 한 키가 서비스 기업 둘 이상에 걸리면 어느 기업인지 알 수 없어 그 키는 쓰지 않는다.
- 같은 기사(원문 주소)는 기업마다 한 줄. 다시 돌리면 제목 · 요약 · 분류 등을 새 값으로 고친다.
  뉴스 DB 기사 id는 DB를 다시 만들면 처음부터 다시 매겨지므로 기준으로 쓰지 않고, 새 id로 고쳐 둔다.
"""

import html
import re
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from apps.companies.models import Company, CompanyNews, make_name_key

PUBLISHER_MAX = 100
CATEGORY_MAX = 30
DEFAULT_CATEGORY = "기타"

_TAGS = re.compile(r"<[^>]+>")

# 뉴스 DB 스키마는 data/postgres/init.sql 참고
ARTICLES_SQL = """
SELECT a.id, a.url, a.title, a.summary, a.publisher, a.category, a.published_at,
       c.name, c.aliases
FROM news_article AS a
JOIN article_company AS ac ON ac.article_id = a.id
JOIN company AS c ON c.id = ac.company_id
WHERE a.published_at >= %s
ORDER BY a.published_at DESC, a.id DESC
"""


# 이름이 같은 뉴스 DB 기업은 별칭만 합친다 (yaml 시드 별칭을 지우지 않게 합집합)
INSERT_COMPANY_SQL = """
INSERT INTO company (name, aliases) VALUES (%s, %s)
ON CONFLICT (name) DO UPDATE
SET aliases = ARRAY(SELECT DISTINCT unnest(company.aliases || EXCLUDED.aliases) ORDER BY 1)
WHERE NOT (company.aliases @> EXCLUDED.aliases)
RETURNING (xmax = 0) AS inserted
"""


@dataclass
class PushResult:
    inserted: int = 0
    updated: int = 0


def service_companies():
    """뉴스 DB에 넣을 서비스 기업 [(이름, 별칭)]. 숨긴 기업은 뺀다."""
    companies = Company.objects.filter(is_hidden=False).order_by("id")
    return [(name, list(aliases)) for name, aliases in companies.values_list("name", "aliases")]


def push_companies(cursor, companies):
    """서비스 기업 목록(service_companies)을 뉴스 DB company 테이블에 넣는다.

    - 이름이 같은 뉴스 DB 기업이 있으면 별칭만 합친다.
    - 이름은 다르지만 이름 · 별칭 키(make_name_key)가 이미 다른 뉴스 DB 기업에 있으면 넣지 않는다
      ("LG CNS"와 "LGCNS"처럼 같은 기업이 두 번 검색되지 않게).
    - 숨긴 기업은 넣지 않고, 뉴스 DB에서 지우지도 않는다 (연결된 기사가 같이 지워지므로).
    """
    cursor.execute("SELECT name, aliases FROM company")
    news_names = set()
    news_keys = set()
    for name, aliases in cursor.fetchall():
        news_names.add(name)
        news_keys.update(key for key in map(make_name_key, [name, *(aliases or [])]) if key)

    result = PushResult()

    for name, aliases in companies:
        keys = {key for key in map(make_name_key, [name, *aliases]) if key}
        if name not in news_names and keys & news_keys:
            continue

        cursor.execute(INSERT_COMPANY_SQL, [name, aliases])
        row = cursor.fetchone()
        if row is not None:
            if row[0]:
                result.inserted += 1
            else:
                result.updated += 1
        news_names.add(name)
        news_keys.update(keys)

    return result


def clean_text(value):
    """HTML 태그 · 엔티티를 지우고 공백을 하나로 줄인다. 수집 원문에 <b>, &quot;가 남기도 한다."""
    if not value:
        return ""
    return " ".join(html.unescape(_TAGS.sub("", value)).split())


@dataclass
class NewsRow:
    """뉴스 DB 기사 한 건과 그 기사가 걸린 뉴스 DB 기업 하나."""

    article_id: int
    url: str
    title: str
    summary: str
    publisher: str
    category: str
    published_at: object
    company_name: str
    company_aliases: list = field(default_factory=list)


def fetch_rows(cursor, since):
    """뉴스 DB에서 since 이후 발행된 기사를 기업별로 읽는다."""
    cursor.execute(ARTICLES_SQL, [since])
    return [
        NewsRow(
            article_id=article_id,
            url=url,
            title=title,
            summary=summary or "",
            publisher=publisher or "",
            category=category or DEFAULT_CATEGORY,
            published_at=published_at,
            company_name=name,
            company_aliases=list(aliases or []),
        )
        for article_id, url, title, summary, publisher, category, published_at, name, aliases in (
            cursor.fetchall()
        )
    ]


def company_keys():
    """이름 · 별칭 키 → 서비스 기업 id. 두 기업 이상에 걸리는 키는 뺀다."""
    owners = {}

    for company_id, name, aliases in Company.objects.values_list("id", "name", "aliases"):
        for value in [name, *aliases]:
            key = make_name_key(value)
            if key:
                owners.setdefault(key, set()).add(company_id)

    return {key: ids.pop() for key, ids in owners.items() if len(ids) == 1}


def match_company(row, keys):
    """뉴스 DB 기업에 맞는 서비스 기업 id. 이름을 먼저 보고, 없으면 별칭으로 찾는다."""
    for value in [row.company_name, *row.company_aliases]:
        company_id = keys.get(make_name_key(value))
        if company_id is not None:
            return company_id
    return None


@dataclass
class SyncResult:
    saved: int = 0
    companies: int = 0
    unmatched: list = field(default_factory=list)


def sync_rows(rows, *, dry_run=False):
    """뉴스 DB 행을 company_news에 넣거나 고친다. dry_run이면 저장하지 않고 개수만 센다."""
    keys = company_keys()
    now = timezone.now()
    news = {}
    unmatched = set()

    for row in rows:
        company_id = match_company(row, keys)

        if company_id is None:
            unmatched.add(row.company_name)
            continue

        title = clean_text(row.title)
        if not title or not row.url:
            continue

        # 한 기사가 이름 · 별칭이 다른 뉴스 DB 기업 둘에 걸려 같은 서비스 기업이 될 수 있다
        news[(company_id, row.url)] = CompanyNews(
            company_id=company_id,
            source_article_id=row.article_id,
            url=row.url,
            title=title,
            summary=clean_text(row.summary),
            publisher=clean_text(row.publisher)[:PUBLISHER_MAX],
            category=(clean_text(row.category) or DEFAULT_CATEGORY)[:CATEGORY_MAX],
            published_at=row.published_at,
            synced_at=now,
        )

    result = SyncResult(
        saved=len(news),
        companies=len({company_id for company_id, _ in news}),
        unmatched=sorted(unmatched),
    )

    if not dry_run and news:
        with transaction.atomic():
            CompanyNews.objects.bulk_create(
                news.values(),
                batch_size=500,
                update_conflicts=True,
                unique_fields=["company", "url"],
                update_fields=[
                    "source_article_id",
                    "title",
                    "summary",
                    "publisher",
                    "category",
                    "published_at",
                    "synced_at",
                ],
            )

    return result
