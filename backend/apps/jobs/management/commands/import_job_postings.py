"""Dispatch job imports to the operational or isolated policy."""

from django.core.management.base import BaseCommand

from apps.jobs.management import jobs_import_isolated, jobs_import_operational


class Command(BaseCommand):
    help = (
        "채용 공고를 적재합니다. 기본 실행은 기존 운영 정책을 사용하며, "
        "--isolated는 Wanted 전용 격리 검증 정책을 사용합니다."
    )

    def add_arguments(self, parser):
        parser.add_argument("path", help="Export 파일. - 는 표준 입력")
        parser.add_argument(
            "--source",
            choices=jobs_import_operational.SOURCES,
            default=None,
            help="기본 실행은 synthetic, 격리 실행은 wanted",
        )
        parser.add_argument(
            "--replace-synthetic",
            action="store_true",
            help="기존 합성 공고와 연결 데이터를 교체합니다.",
        )
        parser.add_argument("--save", action="store_true")
        parser.add_argument(
            "--isolated",
            action="store_true",
            help="Wanted 전용 격리 DB 검증 정책을 사용합니다.",
        )
        parser.add_argument("--refresh-wanted-skills", action="store_true")
        parser.add_argument("--expect-jobs", type=int)
        parser.add_argument("--expect-relations", type=int)

    def handle(
        self,
        *args,
        isolated=False,
        source=None,
        **options,
    ):
        if isolated:
            command = jobs_import_isolated.Command(
                stdout=self.stdout,
                stderr=self.stderr,
            )
            return command.handle(
                *args,
                isolated=True,
                source=(jobs_import_isolated.SOURCE if source is None else source),
                **options,
            )

        command = jobs_import_operational.Command(
            stdout=self.stdout,
            stderr=self.stderr,
        )
        return command.handle(
            *args,
            source=(jobs_import_operational.SYNTHETIC if source is None else source),
            **options,
        )
