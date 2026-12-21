"""Refresh active members independently; report failures at the end."""

import logging

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "활성 승인 회원별 매칭을 계산합니다. --save를 지정해야 저장합니다."

    def add_arguments(self, parser):
        parser.add_argument("--save", action="store_true")

    def handle(self, *args, **options):
        members = User.objects.filter(status=User.Status.APPROVED, is_active=True)
        last = done = failed = 0
        while True:
            ids = list(
                members.filter(pk__gt=last).order_by("pk").values_list("pk", flat=True)[:100]
            )
            if not ids:
                break
            for pk in ids:
                try:
                    call_command(
                        "refresh_job_matches", user_id=pk, save=options["save"], stdout=self.stdout
                    )
                except Exception:
                    logger.exception("Job match refresh failed for user_id=%s", pk)
                    self.stderr.write(f"user={pk} match refresh failed")
                    failed += 1
                else:
                    done += 1
            last = ids[-1]
        self.stdout.write(f"completed={done} failed={failed}")
        if failed:
            raise CommandError("일부 회원 매칭 실패")
