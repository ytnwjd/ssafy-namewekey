"""뉴스 DB(data/postgres)의 최근 기사를 서비스 DB(company_news)로 복사한다.

- 접속 정보는 settings.NEWS_POSTGRES (NEWS_POSTGRES_* 환경 변수). 호스트 · DB 이름이 없으면 멈춘다.
- 뉴스 DB에는 기업 목록만 쓴다 (push_companies: 사용자가 추가한 기업도 수집기가 검색하도록).
  기사는 읽기만 한다. --dry-run이면 아무것도 쓰지 않는다.
- 기업 매칭 · 저장 규칙은 apps/companies/news_sync.py 참고.
- 주기 실행(cron 등)으로 돌려도 되고, 시연 전에 한 번 돌려도 된다.

CLI:
  python manage.py sync_company_news [--days 30] [--dry-run]
"""

from datetime import timedelta

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.companies.news_sync import fetch_rows, push_companies, service_companies, sync_rows

DEFAULT_DAYS = 30
# 매칭 안 된 뉴스 DB 기업 이름은 이만큼만 보여 준다
UNMATCHED_SHOWN = 20


def news_connection():
    """뉴스 DB 연결. 설정이 비었거나 접속하지 못하면 CommandError."""
    config = settings.NEWS_POSTGRES

    if not config.get("host") or not config.get("dbname"):
        raise CommandError("ERROR: NEWS_POSTGRES_HOST · NEWS_POSTGRES_DB를 설정해 주세요.")

    try:
        return psycopg.connect(**config, connect_timeout=10)
    except psycopg.Error as exc:
        # 비밀번호가 메시지에 섞이지 않게 예외 종류만 남긴다
        raise CommandError(f"ERROR: 뉴스 DB에 접속하지 못했습니다 ({type(exc).__name__}).") from exc


class Command(BaseCommand):
    help = "뉴스 DB의 최근 기사를 기업 뉴스(company_news)로 복사한다."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=DEFAULT_DAYS,
            help=f"최근 며칠 동안 발행된 기사를 가져올지 (기본 {DEFAULT_DAYS})",
        )
        parser.add_argument("--dry-run", action="store_true", help="저장하지 않고 개수만 센다")

    def handle(self, *args, days, dry_run, **options):
        if days < 1:
            raise CommandError("ERROR: --days는 1 이상이어야 합니다.")

        since = timezone.now() - timedelta(days=days)

        pushed = None
        companies = service_companies()
        with news_connection() as connection, connection.cursor() as cursor:
            if not dry_run:
                pushed = push_companies(cursor, companies)
            rows = fetch_rows(cursor, since)

        result = sync_rows(rows, dry_run=dry_run)

        prefix = "[dry-run] " if dry_run else ""
        self.stdout.write(
            f"{prefix}최근 {days}일 기사 {len(rows)}건 → 기업 뉴스 {result.saved}건 "
            f"(기업 {result.companies}곳)"
        )

        if pushed is not None and (pushed.inserted or pushed.updated):
            self.stdout.write(
                f"뉴스 DB 기업 목록: 새로 {pushed.inserted}곳, 별칭 갱신 {pushed.updated}곳"
            )

        if result.unmatched:
            shown = ", ".join(result.unmatched[:UNMATCHED_SHOWN])
            more = len(result.unmatched) - UNMATCHED_SHOWN
            suffix = f" 외 {more}곳" if more > 0 else ""
            self.stdout.write(f"서비스 기업과 짝이 없는 뉴스 DB 기업: {shown}{suffix}")
