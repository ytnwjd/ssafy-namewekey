"""기업 뉴스: 뉴스 DB → company_news 복사(sync_company_news)와 기업 뉴스 API."""

from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.management.commands import sync_company_news as command
from apps.companies.models import Company, CompanyNews
from apps.companies.news_sync import (
    NewsRow,
    PushResult,
    clean_text,
    fetch_rows,
    push_companies,
    service_companies,
    sync_rows,
)

pytestmark = pytest.mark.django_db

LIST_URL = "/api/v1/companies/"


def news_url(pk):
    return f"/api/v1/companies/{pk}/news/"


def make_user(name, **kwargs):
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    kwargs.setdefault("classroom", classroom)
    kwargs.setdefault("status", User.Status.APPROVED)
    return User.objects.create_user(
        f"{name}@example.com",
        "wekey-test-1234",
        name=name,
        terms_agreed_at=timezone.now(),
        **kwargs,
    )


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def row(article_id, company_name, **kwargs):
    values = {
        "url": f"https://news.example.com/{article_id}",
        "title": f"기사 {article_id}",
        "summary": "요약",
        "publisher": "예시일보",
        "category": "채용",
        "published_at": timezone.now() - timedelta(hours=article_id),
        "company_aliases": [],
    }
    values.update(kwargs)
    return NewsRow(article_id=article_id, company_name=company_name, **values)


def make_news(company, article_id, *, hours_ago=1, category="채용", **kwargs):
    return CompanyNews.objects.create(
        company=company,
        source_article_id=article_id,
        url=f"https://news.example.com/{article_id}",
        title=kwargs.pop("title", f"기사 {article_id}"),
        summary=kwargs.pop("summary", ""),
        publisher=kwargs.pop("publisher", "예시일보"),
        category=category,
        published_at=timezone.now() - timedelta(hours=hours_ago),
        **kwargs,
    )


@pytest.fixture
def member():
    return make_user("회원")


@pytest.fixture
def naver():
    return Company.objects.create(name="네이버", aliases=["NAVER"], is_featured=True)


# ---------- 복사 규칙 ----------


def test_clean_text_removes_tags_entities_and_extra_spaces():
    assert clean_text("<b>네이버</b>, &quot;AI&quot;  채용\n시작") == '네이버, "AI" 채용 시작'
    assert clean_text(None) == ""


def test_sync_matches_by_name_key_and_aliases(naver):
    lg = Company.objects.create(name="LG CNS")
    kakao = Company.objects.create(name="카카오", aliases=["Kakao Corp"])

    result = sync_rows(
        [
            row(1, "lgcns"),  # 공백 · 대소문자 무시
            row(2, "NAVER"),  # 서비스 기업의 별칭
            row(3, "카카오코퍼레이션", company_aliases=["kakaocorp"]),  # 뉴스 DB 기업의 별칭
            row(4, "없는기업"),
        ]
    )

    assert result.saved == 3
    assert result.companies == 3
    assert result.unmatched == ["없는기업"]
    assert set(CompanyNews.objects.values_list("company_id", "source_article_id")) == {
        (lg.pk, 1),
        (naver.pk, 2),
        (kakao.pk, 3),
    }


def test_sync_skips_a_key_shared_by_two_companies():
    Company.objects.create(name="삼성전자", aliases=["삼성"])
    Company.objects.create(name="삼성SDS", aliases=["삼성"])

    result = sync_rows([row(1, "삼성")])

    assert result.saved == 0
    assert result.unmatched == ["삼성"]


def test_sync_updates_existing_rows_without_duplicates(naver):
    sync_rows([row(1, "네이버", title="처음 제목", category="실적")])
    sync_rows([row(1, "네이버", title="고친 제목", category="채용")])

    news = CompanyNews.objects.get()
    assert (news.title, news.category) == ("고친 제목", "채용")


def test_sync_after_news_db_rebuild_keeps_old_article_when_id_is_reused(naver):
    sync_rows([row(1, "네이버", title="예전 기사")])
    # 뉴스 DB를 다시 만들어 다른 기사가 1번을 받았다
    sync_rows([row(1, "네이버", title="새 기사", url="https://news.example.com/new")])

    assert set(CompanyNews.objects.values_list("title", flat=True)) == {"예전 기사", "새 기사"}


def test_sync_after_news_db_rebuild_updates_same_article_with_new_id(naver):
    sync_rows([row(1, "네이버", url="https://news.example.com/same")])
    # 같은 기사가 다시 수집돼 새 id를 받았다
    sync_rows([row(7, "네이버", url="https://news.example.com/same")])

    assert list(CompanyNews.objects.values_list("source_article_id", flat=True)) == [7]


def test_sync_keeps_one_row_when_two_news_companies_map_to_the_same_company(naver):
    result = sync_rows([row(1, "네이버"), row(1, "NAVER")])

    assert result.saved == 1
    assert CompanyNews.objects.count() == 1


def test_sync_cleans_values_and_skips_articles_without_title(naver):
    sync_rows(
        [
            row(
                1,
                "네이버",
                title="<b>네이버</b> &amp; 협력",
                summary="  여러   줄\n요약 ",
                publisher="가" * 120,
                category="",
            ),
            row(2, "네이버", title="<b></b>"),
        ]
    )

    news = CompanyNews.objects.get()
    assert news.title == "네이버 & 협력"
    assert news.summary == "여러 줄 요약"
    assert len(news.publisher) == 100
    assert news.category == "기타"


def test_sync_dry_run_saves_nothing(naver):
    result = sync_rows([row(1, "네이버")], dry_run=True)

    assert result.saved == 1
    assert not CompanyNews.objects.exists()


def test_fetch_rows_reads_recent_articles_from_the_news_schema():
    """뉴스 DB와 같은 테이블을 임시 스키마에 만들어 실제 SQL을 돌린다."""
    now = timezone.now()

    with connection.cursor() as cursor:
        cursor.execute("SHOW search_path")
        search_path = cursor.fetchone()[0]
        cursor.execute("CREATE SCHEMA news_src")
        cursor.execute("SET search_path TO news_src")
        try:
            cursor.execute(
                """
                CREATE TABLE company (id SERIAL PRIMARY KEY, name TEXT, aliases TEXT[]);
                CREATE TABLE news_article (
                    id SERIAL PRIMARY KEY, url TEXT, title TEXT, summary TEXT, publisher TEXT,
                    published_at TIMESTAMPTZ, category TEXT
                );
                CREATE TABLE article_company (article_id INTEGER, company_id INTEGER);
                INSERT INTO company (id, name, aliases) VALUES (1, '네이버', '{NAVER}');
                """
            )
            cursor.execute(
                """
                INSERT INTO news_article
                    (id, url, title, summary, publisher, published_at, category)
                VALUES (10, 'https://a.example.com', '최근 기사', NULL, NULL, %s, '채용'),
                       (11, 'https://b.example.com', '오래된 기사', '요약', '예시일보', %s, '실적');
                INSERT INTO article_company VALUES (10, 1), (11, 1);
                """,
                [now - timedelta(days=1), now - timedelta(days=40)],
            )

            rows = fetch_rows(cursor, now - timedelta(days=30))
        finally:
            cursor.execute(f"SET search_path TO {search_path}")

    assert len(rows) == 1
    assert rows[0].article_id == 10
    assert (rows[0].summary, rows[0].publisher) == ("", "")
    assert (rows[0].company_name, rows[0].company_aliases) == ("네이버", ["NAVER"])


def test_push_companies_adds_user_added_companies_to_the_news_db(naver):
    """뉴스 DB company와 같은 테이블을 임시 스키마에 만들어 실제 SQL을 돌린다."""
    naver.aliases = ["NAVER", "네이버주식회사"]
    naver.save()
    Company.objects.create(name="LGCNS")  # 뉴스 DB의 "LG CNS"와 같은 키
    Company.objects.create(name="우리가추가한회사", aliases=["우추회"])
    Company.objects.create(name="숨긴회사", is_hidden=True)
    companies = service_companies()
    assert "숨긴회사" not in [name for name, _ in companies]

    with connection.cursor() as cursor:
        cursor.execute("SHOW search_path")
        search_path = cursor.fetchone()[0]
        cursor.execute("CREATE SCHEMA news_src")
        cursor.execute("SET search_path TO news_src")
        try:
            cursor.execute(
                """
                CREATE TABLE company (
                    id SERIAL PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                    aliases TEXT[] NOT NULL DEFAULT '{}'
                );
                INSERT INTO company (name, aliases) VALUES ('네이버', '{NAVER}'), ('LG CNS', '{}');
                """
            )

            first = push_companies(cursor, companies)
            second = push_companies(cursor, companies)

            cursor.execute("SELECT name, aliases FROM company ORDER BY id")
            stored = cursor.fetchall()
        finally:
            cursor.execute(f"SET search_path TO {search_path}")

    assert (first.inserted, first.updated) == (1, 1)
    assert (second.inserted, second.updated) == (0, 0)  # 다시 돌려도 그대로
    # 별칭은 합집합 (순서는 DB 정렬 규칙을 따름), 키가 같은 LGCNS · 숨긴 기업은 넣지 않음
    assert [(name, set(aliases)) for name, aliases in stored] == [
        ("네이버", {"NAVER", "네이버주식회사"}),
        ("LG CNS", set()),
        ("우리가추가한회사", {"우추회"}),
    ]


# ---------- 명령 ----------


class FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self


def test_command_copies_rows_and_reports_unmatched(naver, monkeypatch):
    monkeypatch.setattr(command, "news_connection", FakeConnection)
    monkeypatch.setattr(command, "push_companies", lambda cursor, companies: PushResult())
    monkeypatch.setattr(
        command, "fetch_rows", lambda cursor, since: [row(1, "네이버"), row(2, "없는기업")]
    )
    out = StringIO()

    call_command("sync_company_news", stdout=out)

    assert CompanyNews.objects.count() == 1
    assert "기사 2건 → 기업 뉴스 1건 (기업 1곳)" in out.getvalue()
    assert "없는기업" in out.getvalue()


def test_command_dry_run(naver, monkeypatch):
    monkeypatch.setattr(command, "news_connection", FakeConnection)
    monkeypatch.setattr(command, "fetch_rows", lambda cursor, since: [row(1, "네이버")])
    pushed = []
    monkeypatch.setattr(command, "push_companies", lambda cursor, companies: pushed.append(cursor))
    out = StringIO()

    call_command("sync_company_news", "--dry-run", stdout=out)

    assert not CompanyNews.objects.exists()
    assert pushed == []  # dry-run은 뉴스 DB에 기업 목록도 쓰지 않는다
    assert out.getvalue().startswith("[dry-run]")


def test_command_pushes_companies_before_copying(naver, monkeypatch):
    monkeypatch.setattr(command, "news_connection", FakeConnection)
    calls = []
    monkeypatch.setattr(
        command,
        "push_companies",
        lambda cursor, companies: calls.append("push") or PushResult(2, 1),
    )
    monkeypatch.setattr(
        command, "fetch_rows", lambda cursor, since: calls.append("fetch") or [row(1, "네이버")]
    )
    out = StringIO()

    call_command("sync_company_news", stdout=out)

    assert calls == ["push", "fetch"]
    assert "뉴스 DB 기업 목록: 새로 2곳, 별칭 갱신 1곳" in out.getvalue()


def test_command_needs_news_db_settings(settings):
    settings.NEWS_POSTGRES = {"host": "", "port": "5432", "dbname": "", "user": "", "password": ""}

    with pytest.raises(CommandError, match="NEWS_POSTGRES_HOST"):
        call_command("sync_company_news")


def test_command_rejects_days_below_one():
    with pytest.raises(CommandError, match="--days"):
        call_command("sync_company_news", "--days", "0")


# ---------- API ----------


def test_news_list_newest_first_with_category_counts(member, naver):
    old = make_news(naver, 1, hours_ago=30, category="실적")
    new = make_news(naver, 2, hours_ago=1, summary="요약", category="채용")
    make_news(naver, 3, hours_ago=5, category="채용")
    other = Company.objects.create(name="카카오")
    make_news(other, 4, category="투자·M&A")

    data = client_for(member).get(news_url(naver.pk)).json()["data"]

    assert data["count"] == 3
    assert [item["id"] for item in data["results"]] == [new.pk, new.pk + 1, old.pk]
    assert data["results"][0] == {
        "id": new.pk,
        "title": "기사 2",
        "summary": "요약",
        "publisher": "예시일보",
        "url": "https://news.example.com/2",
        "category": "채용",
        "published_at": data["results"][0]["published_at"],
    }
    assert data["category_counts"] == [
        {"category": "채용", "count": 2},
        {"category": "실적", "count": 1},
    ]


def test_news_filter_by_category_keeps_all_counts(member, naver):
    make_news(naver, 1, category="실적")
    make_news(naver, 2, category="채용")

    data = client_for(member).get(news_url(naver.pk), {"category": "실적"}).json()["data"]

    assert [item["category"] for item in data["results"]] == ["실적"]
    assert len(data["category_counts"]) == 2

    # 빈 분류는 전체
    data = client_for(member).get(news_url(naver.pk), {"category": ""}).json()["data"]
    assert data["count"] == 2


def test_news_pagination(member, naver):
    for article_id in range(1, 26):
        make_news(naver, article_id, hours_ago=article_id)

    data = client_for(member).get(news_url(naver.pk), {"page_size": 10, "page": 3}).json()["data"]

    assert data["count"] == 25
    assert len(data["results"]) == 5
    assert data["next"] is None


def test_news_empty(member, naver):
    data = client_for(member).get(news_url(naver.pk)).json()["data"]

    assert data["count"] == 0
    assert data["results"] == []
    assert data["category_counts"] == []


def test_news_of_hidden_company_is_root_only(member, naver):
    naver.is_hidden = True
    naver.save(update_fields=["is_hidden"])
    root = make_user("루트", role=User.Role.ROOT)

    assert client_for(member).get(news_url(naver.pk)).status_code == 404
    assert client_for(root).get(news_url(naver.pk)).status_code == 200


@pytest.mark.parametrize("pk", [999999, 2**63])
def test_news_of_unknown_company_is_404(member, pk):
    assert client_for(member).get(news_url(pk)).status_code == 404


@pytest.mark.parametrize("params", [{"category": "가" * 31}, {"page_size": 101}, {"page": 0}])
def test_news_invalid_params(member, naver, params):
    response = client_for(member).get(news_url(naver.pk), params)

    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_news_requires_approved_user(naver):
    pending = make_user("대기", status=User.Status.PENDING)

    assert client_for(pending).get(news_url(naver.pk)).status_code == 403
    assert APIClient().get(news_url(naver.pk)).status_code == 401


def test_company_list_counts_news_from_the_last_seven_days(member, naver):
    make_news(naver, 1, hours_ago=2)
    make_news(naver, 2, hours_ago=24 * 6)
    make_news(naver, 3, hours_ago=24 * 8)

    rows = client_for(member).get(LIST_URL).json()["data"]["results"]

    assert rows[0]["recent_news_count"] == 2


def test_published_at_is_serialized_in_utc_iso(member, naver):
    published = datetime(2026, 12, 19, 3, 0, tzinfo=UTC)
    make_news(naver, 1)
    CompanyNews.objects.update(published_at=published)

    item = client_for(member).get(news_url(naver.pk)).json()["data"]["results"][0]

    assert datetime.fromisoformat(item["published_at"]) == published
