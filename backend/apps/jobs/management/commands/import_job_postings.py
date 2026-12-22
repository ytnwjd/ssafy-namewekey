"""Spark가 내보낸 합성 채용 공고를 서비스 DB에 적재한다.

입력은 data/spark/jobs/jobs_synthetic_db.py --mode export 출력이다
(JOB_RECORD={json} 줄 + EXPORT_COMPLETE=n 줄). JSON만 있는 줄도 받는다.

적재 규칙 (12/22 합의)
- posted_at이 없거나 review_required면 넣지 않는다.
- 공고는 (source, source_id)로 한 번만 넣는다. 이미 있으면 직군이 비어 있을 때만 채운다.
- 스킬은 이 DB의 skill.slug로 찾는다. 필수와 우대에 모두 있으면 필수로 넣는다.
- 직군은 Spark ML의 predicted_role 하나를 job_roles 배열로 저장한다. 없으면 [].

모든 작업은 한 트랜잭션이다. 검증에 실패하면 아무것도 남지 않고, --save가 없으면 되돌린다.
"""

import json
import sys
from contextlib import nullcontext
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.jobs.models import JobPosting, JobPostingSkill
from apps.profiles.models import Skill

KST = ZoneInfo("Asia/Seoul")
SOURCE = "synthetic"
PURPOSE = "demo"
RECORD_PREFIX = "JOB_RECORD="
COMPLETE_PREFIX = "EXPORT_COMPLETE="


class DryRun(Exception):
    """--save 없이 실행했을 때 트랜잭션을 되돌리려고 던진다."""


def parse_datetime(value, end=False):
    """날짜만 있으면 KST 하루의 시작(마감은 끝)으로, 시간대가 없으면 KST로 본다."""
    if not value:
        return None
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time.max if end else time.min, KST)
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    result = datetime.fromisoformat(value)
    return result if result.tzinfo else result.replace(tzinfo=KST)


def parse_array(value):
    """JSON 배열 문자열 · 쉼표 구분 문자열 · 리스트를 문자열 리스트로 바꾼다."""
    if not value:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, list):
        return [str(item) for item in parsed]
    return [item.strip() for item in str(value).split(",") if item.strip()]


def read_records(path):
    """내보내기 파일(- 이면 표준 입력)을 읽는다. EXPORT_COMPLETE가 있으면 건수가 맞아야 한다."""
    records, expected = [], None
    source = nullcontext(sys.stdin) if path == "-" else open(path, encoding="utf-8")
    with source as file:
        for number, line in enumerate(file, 1):
            line = line.strip()
            if not line:
                continue
            if line.startswith(COMPLETE_PREFIX):
                expected = int(line.removeprefix(COMPLETE_PREFIX))
                continue
            if line.startswith(RECORD_PREFIX):
                line = line.removeprefix(RECORD_PREFIX)
            elif not line.startswith("{"):
                continue  # Spark 로그 등 다른 줄
            try:
                records.append(json.loads(line))
            except ValueError as exc:
                raise CommandError(f"{number}번째 줄을 JSON으로 읽을 수 없어요.") from exc
    if not records:
        raise CommandError("공고 기록이 없어요.")
    if expected is not None and expected != len(records):
        raise CommandError(
            f"내보내기가 덜 끝났어요 (기록 {len(records)}건, 완료 표시 {expected}건)."
        )
    return records


def check_record(record):
    """합성 · 시연용 데이터만 받는다."""
    if record.get("source") != SOURCE or record.get("dataset_purpose") != PURPOSE:
        raise CommandError(f"합성 시연 데이터가 아니에요: {record.get('source_id')}")


def posting_fields(record):
    """기록 하나를 JobPosting 필드로 바꾼다."""
    payload = record["payload"]
    role = record.get("predicted_role")
    return {
        "url": payload["url"],
        "company_name_raw": payload["company_name_raw"],
        "title": payload["title"],
        "description": payload.get("raw_text") or "",
        "keywords": parse_array(payload.get("keywords")),
        "source_job_codes": parse_array(payload.get("source_job_codes")),
        "job_roles": [role] if role else [],
        "location": payload.get("location") or "",
        "career_type": record["career_type"],
        "career_min": record.get("career_min"),
        "career_max": record.get("career_max"),
        "employment_type": payload.get("employment_type") or "",
        "education": payload.get("education") or "",
        "salary_text": payload.get("salary_text") or "",
        "posted_at": parse_datetime(record["posted_at"]),
        "deadline_at": parse_datetime(record.get("deadline_at"), end=True),
        "is_always_open": bool(record.get("is_always_open")),
    }


def skill_flags(record):
    """slug → 필수 여부. 필수와 우대에 모두 있으면 필수로 본다."""
    required = set(record.get("required_skill_candidates") or [])
    preferred = set(record.get("preferred_skill_candidates") or []) - required
    return {**dict.fromkeys(preferred, False), **dict.fromkeys(required, True)}


class Command(BaseCommand):
    help = "Spark가 내보낸 합성 채용 공고를 서비스 DB에 넣습니다. --save를 지정해야 저장합니다."

    def add_arguments(self, parser):
        parser.add_argument(
            "path", help="jobs_synthetic_db.py --mode export 출력 파일 (- 이면 표준 입력)"
        )
        parser.add_argument("--save", action="store_true", help="지정하지 않으면 되돌린다")
        parser.add_argument("--expect-jobs", type=int, help="적재 대상 공고 수가 다르면 실패")
        parser.add_argument("--expect-relations", type=int, help="기술 관계 수가 다르면 실패")

    def handle(self, *args, path, save, expect_jobs, expect_relations, **options):
        records = read_records(path)
        keys = [record.get("source_id") for record in records]
        if len(set(keys)) != len(keys):
            raise CommandError("같은 source_id가 두 번 들어 있어요.")
        for record in records:
            check_record(record)

        targets = [r for r in records if r.get("posted_at") and not r.get("review_required")]
        expected = {r["source_id"]: skill_flags(r) for r in targets}
        slugs = {slug for flags in expected.values() for slug in flags}
        skills = dict(Skill.objects.filter(slug__in=slugs).values_list("slug", "id"))
        unknown = sorted(slugs - skills.keys())
        if unknown:
            raise CommandError(f"서비스 DB에 없는 스킬이에요: {', '.join(unknown)}")

        try:
            with transaction.atomic():
                counts = self.load(targets, expected, skills)
                counts["skipped"] = len(records) - len(targets)
                counts["relations_total"] = self.verify(
                    expected, skills, expect_jobs, expect_relations
                )
                self.report(len(records), counts, save)
                if not save:
                    raise DryRun
        except DryRun:
            self.stdout.write("--save가 없어 되돌렸어요.")

    def load(self, targets, expected, skills):
        """공고와 기술 관계를 넣는다. 이미 있는 공고는 빈 직군만 채운다."""
        counts = {"inserted": 0, "existing": 0, "roles_filled": 0, "relations": 0}
        for record in targets:
            fields = posting_fields(record)
            posting, created = JobPosting.objects.get_or_create(
                source=SOURCE, source_id=record["source_id"], defaults=fields
            )
            if not created:
                counts["existing"] += 1
                if fields["job_roles"] and not posting.job_roles:
                    posting.job_roles = fields["job_roles"]
                    posting.save(update_fields=["job_roles", "updated_at"])
                    counts["roles_filled"] += 1
                continue
            counts["inserted"] += 1
            relations = [
                JobPostingSkill(job_posting=posting, skill_id=skills[slug], is_required=required)
                for slug, required in sorted(expected[record["source_id"]].items())
            ]
            created_relations = JobPostingSkill.objects.bulk_create(
                relations, ignore_conflicts=True
            )
            counts["relations"] += len(created_relations)
        return counts

    def verify(self, expected, skills, expect_jobs, expect_relations):
        """DB에 남은 합성 공고 · 기술 관계가 입력과 같은지 확인한다."""
        actual_jobs = set(
            JobPosting.objects.filter(source=SOURCE).values_list("source_id", flat=True)
        )
        if actual_jobs != expected.keys():
            raise CommandError(
                f"합성 공고가 입력과 달라요 (DB {len(actual_jobs)}건, 입력 {len(expected)}건)."
            )
        actual_pairs = set(
            JobPostingSkill.objects.filter(job_posting__source=SOURCE).values_list(
                "job_posting__source_id", "skill_id", "is_required"
            )
        )
        expected_pairs = {
            (source_id, skills[slug], required)
            for source_id, flags in expected.items()
            for slug, required in flags.items()
        }
        if actual_pairs != expected_pairs:
            raise CommandError(
                f"기술 관계가 입력과 달라요 "
                f"(DB {len(actual_pairs)}건, 입력 {len(expected_pairs)}건)."
            )
        if expect_jobs is not None and len(expected) != expect_jobs:
            raise CommandError(f"적재 대상 공고가 {len(expected)}건이에요 (기대 {expect_jobs}건).")
        if expect_relations is not None and len(expected_pairs) != expect_relations:
            raise CommandError(
                f"기술 관계가 {len(expected_pairs)}건이에요 (기대 {expect_relations}건)."
            )
        return len(expected_pairs)

    def report(self, total, counts, save):
        """적재 결과 건수를 한 줄로 출력한다."""
        self.stdout.write(
            f"input={total} inserted={counts['inserted']} existing={counts['existing']} "
            f"skipped={counts['skipped']} roles_filled={counts['roles_filled']} "
            f"relations_inserted={counts['relations']} relations_total={counts['relations_total']} "
            f"saved={save}"
        )
