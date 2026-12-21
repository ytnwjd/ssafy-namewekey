"""검색 인덱스(위키 · 자료 · 공고)를 새로 만들어 별칭을 옮긴다.

- 새 인덱스를 다 채운 뒤 별칭을 한 번에 옮기므로, 도는 동안에도 검색은 옛 인덱스로 계속된다.
- 처음 배포할 때 한 번은 꼭 돌려야 한다 (별칭이 없으면 저장 시 색인 반영도 건너뛴다).
- 같은 종류가 이미 돌고 있으면 (search-sync와 겹치는 등) 그 종류는 건너뛴다.
- 운영에서는 search-sync 서비스가 SEARCH_REINDEX_INTERVAL_SECONDS마다 돌린다
  (공고처럼 SQL로 한꺼번에 들어오는 데이터, 시그널 없는 변경을 맞추려고).

CLI:
  python manage.py rebuild_search_index [--kind wiki|posts|jobs ...]
"""

from django.core.management.base import BaseCommand, CommandError

from apps.search.client import SearchUnavailable, get_client
from apps.search.documents import KINDS
from apps.search.indexing import RebuildInProgress, rebuild


class Command(BaseCommand):
    help = "검색 인덱스를 새로 만들어 별칭을 옮깁니다."

    def add_arguments(self, parser):
        parser.add_argument("--kind", choices=KINDS, action="append", help="여러 번 줄 수 있음")

    def handle(self, *args, **options):
        try:
            client = get_client()
        except SearchUnavailable as exc:
            raise CommandError(str(exc)) from exc

        failed = []
        for kind in options["kind"] or KINDS:
            try:
                count = rebuild(kind, client=client)
            except RebuildInProgress as exc:  # 다른 재색인이 같은 일을 하고 있다
                self.stdout.write(str(exc))
            except Exception as exc:  # 한 종류가 실패해도 나머지는 맞춘다
                self.stderr.write(f"{kind}: 실패 ({exc})")
                failed.append(kind)
            else:
                self.stdout.write(f"{kind}: {count}건 색인")
        if failed:
            raise CommandError(f"재색인 실패: {', '.join(failed)}")
