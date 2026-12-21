"""반 활동 인덱스(채팅 · 위키 편집 · 자료 게시 · 검색)를 새로 만든다.

Kibana 반 활동 대시보드가 이 인덱스를 읽는다.

- 매번 DB에서 다시 모아 새 인덱스를 채운 뒤 별칭을 옮긴다 (지워지거나 숨긴 활동도 맞춰진다).
- 운영에서는 search-sync 서비스가 검색 재색인과 같이 돌린다.

CLI:
  python manage.py sync_activity_index [--days 90]
"""

from django.core.management.base import BaseCommand, CommandError

from apps.search.activity import activity_alias, rebuild_activity
from apps.search.client import SearchUnavailable, get_client
from apps.search.indexing import RebuildInProgress


class Command(BaseCommand):
    help = "반 활동 인덱스를 새로 만들어 별칭을 옮깁니다."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, help="최근 며칠 활동만 넣을지 (기본: 전부)")

    def handle(self, *args, **options):
        try:
            client = get_client()
        except SearchUnavailable as exc:
            raise CommandError(str(exc)) from exc
        try:
            count = rebuild_activity(days=options["days"], client=client)
        except RebuildInProgress as exc:
            self.stdout.write(str(exc))
            return
        self.stdout.write(f"{activity_alias()}: {count}건")
