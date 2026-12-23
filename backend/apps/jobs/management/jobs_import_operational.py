"""Spark가 내보낸 채용 공고(합성 · 원티드)를 서비스 DB에 적재한다.

입력은 data/spark/jobs/jobs_synthetic_db.py --mode export 출력이다
(JOB_RECORD={json} 줄 + EXPORT_COMPLETE=n 줄). JSON만 있는 줄도 받는다.
중간에 끊긴 내보내기를 일부만 넣지 않도록 EXPORT_COMPLETE 줄이 꼭 있어야 하고 건수도 맞아야 한다.
경로 대신 - 를 주면 표준 입력에서 읽는다. 서버에서는 파일을 컨테이너에 넣지 않고 이렇게 넘긴다.

    docker compose exec -T backend python manage.py import_job_postings - --save < jobs_export.txt

입력은 로컬 데이터 스택이 만든 내보내기 결과만 쓴다 (출처를 모르는 파일은 넣지 않는다).
--source로 어느 출처를 넣을지 고르고, 넣기 전에 기록마다 확인한다.
- source가 --source와 같고 dataset_purpose=demo인지 (check_record)
- 필수 키가 있는지, 문자열 길이가 모델 상한 안인지, url이 http(s)인지 (적재 대상만)
틀린 기록이 하나라도 있으면 파일 이름 · 줄 번호 · source_id와 함께 실패하고 아무것도 넣지 않는다.

적재 규칙 (12/22 합의)
- posted_at이 없거나 review_required면 넣지 않는다.
- 공고는 (source, source_id)로 한 번만 넣는다. 이미 있으면 직군이 비어 있을 때만 채운다.
- 스킬은 이 DB의 skill.slug로 찾는다. 필수와 우대에 모두 있으면 필수로 넣는다.
- 직군은 Spark ML의 predicted_role 하나를 job_roles 배열로 저장한다. 없으면 [].

원티드 (--source wanted, 12/22 시연용 실제 공고)
- 원티드 내보내기는 모두 review_required(수집 시간대 모름 등)라서 대신 posting_import_allowed이고
  posting_review_required가 아닌 공고를 넣는다. 마감일이 지난 공고는 넣지 않는다.
- posted_at이 없어 적재한 시각을 등록일로 쓴다. 다시 돌려도 이미 있는 공고의 등록일은 그대로다.
- career_type이 비어 있으면 원문 경력 조건("경력 3년 이상" · "신입-경력 5년")에서 뽑는다.
  못 뽑으면 무관.
- 근무지가 길면 앞의 시 · 구만 남기고, 다른 문자열은 모델 상한에 맞게 줄인다.
- --replace-synthetic을 주면 같은 트랜잭션에서 합성 공고를 지운다.
  그 공고의 스크랩 · 매칭 점수도 같이 지워진다.

모든 작업은 한 트랜잭션이다. 검증에 실패하면 아무것도 남지 않고, --save가 없으면 되돌린다.
"""

import json
import re
import sys
from contextlib import ExitStack
from datetime import date, datetime, time
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.jobs.models import JobMatchScore, JobPosting, JobPostingSkill, JobScrap
from apps.jobs.skill_requirements import skill_memberships
from apps.profiles.models import Skill

KST = ZoneInfo("Asia/Seoul")
SYNTHETIC = "synthetic"
WANTED = "wanted"
SOURCES = (SYNTHETIC, WANTED)
PURPOSE = "demo"
RECORD_PREFIX = "JOB_RECORD="
COMPLETE_PREFIX = "EXPORT_COMPLETE="
STDIN = "-"

# 적재 대상 기록에 꼭 있어야 하는 키 (posted_at은 비어 있으면 건너뛰므로 여기서는 보지 않는다)
REQUIRED_KEYS = ("career_type",)
REQUIRED_PAYLOAD_KEYS = ("url", "company_name_raw", "title")
# payload 키 → JobPosting 문자열 필드. 상한은 모델의 max_length를 따른다
TEXT_FIELDS = {
    "url": "url",
    "company_name_raw": "company_name_raw",
    "title": "title",
    "location": "location",
    "employment_type": "employment_type",
    "education": "education",
    "salary_text": "salary_text",
}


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


def source_label(path):
    """에러 메시지에 쓸 입력 이름."""
    return "표준 입력" if path == STDIN else path


def read_records(path):
    """내보내기 파일(- 이면 표준 입력)을 읽어 (줄 번호, 기록) 목록을 돌려준다.

    EXPORT_COMPLETE 줄이 없거나 건수가 다르면 실패한다 (끊긴 내보내기의 부분 적재 방지).
    표준 입력은 닫지 않고, 파일은 다 읽으면 닫는다.
    """
    records, expected = [], None
    with ExitStack() as stack:
        if path == STDIN:
            file = sys.stdin
        else:
            try:
                file = stack.enter_context(open(path, encoding="utf-8"))
            except OSError as exc:
                raise CommandError(f"입력 파일을 열 수 없어요: {path} ({exc.strerror})") from exc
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
                records.append((number, json.loads(line)))
            except ValueError as exc:
                raise CommandError(
                    f"{source_label(path)} {number}번째 줄을 JSON으로 읽을 수 없어요."
                ) from exc
    if not records:
        raise CommandError("공고 기록이 없어요.")
    if expected is None:
        raise CommandError(
            f"{source_label(path)}에 완료 표시(EXPORT_COMPLETE)가 없어요. "
            "내보내기가 중간에 끊겼을 수 있어요."
        )
    if expected != len(records):
        raise CommandError(
            f"내보내기가 덜 끝났어요 (기록 {len(records)}건, 완료 표시 {expected}건)."
        )
    return records


def _where(path, number, record):
    """에러 메시지 앞에 붙일 위치: 입력 이름 · 줄 번호 · source_id."""
    source_id = record.get("source_id") if isinstance(record, dict) else None
    return f"{source_label(path)} {number}번째 줄 (source_id={source_id})"


def check_record(path, number, record, source=SYNTHETIC):
    """고른 출처의 시연용 데이터만 받는다."""
    if not isinstance(record, dict):
        raise CommandError(f"{_where(path, number, record)}: 기록이 JSON 객체가 아니에요.")
    if record.get("source") != source or record.get("dataset_purpose") != PURPOSE:
        label = "합성 시연 데이터" if source == SYNTHETIC else f"{source} 시연 데이터"
        raise CommandError(f"{_where(path, number, record)}: {label}가 아니에요.")
    if not record.get("source_id"):
        raise CommandError(f"{_where(path, number, record)}: source_id가 없어요.")


def is_target(record, source, now):
    """적재 대상인지. 합성은 12/22 규칙, 원티드는 공고 적재 허용 · 마감 전인 것."""
    if source == SYNTHETIC:
        return bool(record.get("posted_at")) and not record.get("review_required")
    if not record.get("posting_import_allowed") or record.get("posting_review_required"):
        return False
    try:
        deadline = parse_datetime(record.get("deadline_at"), end=True)
    except (TypeError, ValueError):
        return True  # 형식 오류는 validate_target이 위치와 함께 알린다
    return record.get("is_always_open") or deadline is None or deadline >= now


# 원티드 경력 조건 원문 → (career_type, 최소, 최대)
CAREER_PATTERNS = (
    (re.compile(r"신입\s*-\s*경력\s*(\d+)\s*년"), lambda m: ("any", 0, int(m[1]))),
    (re.compile(r"경력\s*(\d+)\s*년\s*이상"), lambda m: ("experienced", int(m[1]), None)),
    (re.compile(r"경력\s*(\d+)\s*년"), lambda m: ("experienced", int(m[1]), int(m[1]))),
    (re.compile(r"신입"), lambda m: ("any", 0, None)),
)


def career_from_text(text):
    """경력 조건 원문에서 경력 구분 · 연수를 뽑는다. 못 뽑으면 무관."""
    for pattern, build in CAREER_PATTERNS:
        match = pattern.search(text or "")
        if match:
            return build(match)
    return ("any", None, None)


def clip(value, limit):
    """모델 상한보다 길면 줄임표로 끝낸다."""
    if not isinstance(value, str) or len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


def short_location(value, limit):
    """긴 주소는 앞의 시 · 구만 남긴다 (예: 서울특별시 강남구 역삼1동 … → 서울특별시 강남구)."""
    if not isinstance(value, str) or len(value) <= limit:
        return value
    return clip(" ".join(value.replace(",", " ").split()[:2]), limit)


def normalize_wanted(record, now):
    """원티드 기록을 합성 기록과 같은 모양으로 맞춘다 (등록일 · 경력 · 문자열 길이)."""
    record = {**record, "payload": dict(record.get("payload") or {})}
    payload = record["payload"]
    if not record.get("posted_at"):
        record["posted_at"] = now.isoformat()
    if not record.get("career_type"):
        career_type, career_min, career_max = career_from_text(payload.get("experience"))
        record.update(career_type=career_type, career_min=career_min, career_max=career_max)
    for key, field in TEXT_FIELDS.items():
        # Preserve the production import contract from MR !123.
        limit = (
            30
            if field in {"location", "education"}
            else JobPosting._meta.get_field(field).max_length
        )
        if key == "location":
            payload[key] = short_location(payload.get(key), limit)
        elif key != "url":
            payload[key] = clip(payload.get(key), limit)
    return record


def validate_target(path, number, record):
    """적재할 기록의 필수 키 · 문자열 길이 · 형식을 확인한다.

    posting_fields는 이걸 통과한 기록만 받는다.
    """
    where = _where(path, number, record)
    payload = record.get("payload")
    if not isinstance(payload, dict):
        raise CommandError(f"{where}: payload가 없어요.")
    missing = [key for key in REQUIRED_KEYS if record.get(key) in (None, "")]
    missing += [f"payload.{key}" for key in REQUIRED_PAYLOAD_KEYS if payload.get(key) in (None, "")]
    if missing:
        raise CommandError(f"{where}: 필수 키가 없어요: {', '.join(missing)}")

    limit = JobPosting._meta.get_field("source_id").max_length
    if len(str(record["source_id"])) > limit:
        raise CommandError(f"{where}: source_id가 {limit}자를 넘어요.")
    for key, field in TEXT_FIELDS.items():
        value = payload.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            raise CommandError(f"{where}: payload.{key}가 문자열이 아니에요.")
        limit = (
            30
            if field in {"location", "education"}
            else JobPosting._meta.get_field(field).max_length
        )
        if len(value) > limit:
            raise CommandError(f"{where}: payload.{key}가 {limit}자를 넘어요 ({len(value)}자).")
    url = urlparse(payload["url"])
    if url.scheme not in ("http", "https") or not url.netloc:
        raise CommandError(f"{where}: payload.url이 http(s) 주소가 아니에요.")

    if record["career_type"] not in JobPosting.CareerType.values:
        raise CommandError(f"{where}: career_type 값이 이상해요: {record['career_type']}")
    try:
        parse_datetime(record["posted_at"])
        parse_datetime(record.get("deadline_at"), end=True)
    except (TypeError, ValueError) as exc:
        raise CommandError(f"{where}: posted_at · deadline_at 날짜 형식이 이상해요.") from exc
    for key in ("required_skill_candidates", "preferred_skill_candidates"):
        if not isinstance(record.get(key) or [], list):
            raise CommandError(f"{where}: {key}가 배열이 아니에요.")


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
    """slug → (required, alternative_group)."""
    try:
        return skill_memberships(record)
    except ValueError as exc:
        raise CommandError(f"{record.get('source_id')}: {exc}") from exc


class Command(BaseCommand):
    help = "Spark가 내보낸 채용 공고를 서비스 DB에 넣습니다. --save를 지정해야 저장합니다."

    def add_arguments(self, parser):
        parser.add_argument(
            "path",
            help=(
                "jobs_synthetic_db.py --mode export 출력 파일. - 이면 표준 입력에서 읽는다 "
                "(예: ... import_job_postings - < jobs_export.txt). "
                "로컬 데이터 스택이 만든 내보내기 결과만 넣는다"
            ),
        )
        parser.add_argument(
            "--source",
            choices=SOURCES,
            default=SYNTHETIC,
            help="넣을 출처 (기본 synthetic). 파일의 모든 기록이 이 출처여야 한다",
        )
        parser.add_argument(
            "--replace-synthetic",
            action="store_true",
            help="--source wanted와 같이 쓴다. 같은 트랜잭션에서 합성 공고를 지운다",
        )
        parser.add_argument("--save", action="store_true", help="지정하지 않으면 되돌린다")
        parser.add_argument("--refresh-wanted-skills", action="store_true")
        parser.add_argument("--expect-jobs", type=int, help="적재 대상 공고 수가 다르면 실패")
        parser.add_argument("--expect-relations", type=int, help="기술 관계 수가 다르면 실패")

    def handle(
        self,
        *args,
        path,
        save,
        expect_jobs,
        expect_relations,
        source=SYNTHETIC,
        replace_synthetic=False,
        refresh_wanted_skills=False,
        **options,
    ):
        if replace_synthetic and source != WANTED:
            raise CommandError("--replace-synthetic은 --source wanted와 같이 써야 해요.")
        if refresh_wanted_skills and source != "wanted":
            raise CommandError("--refresh-wanted-skills requires wanted source")
        self.refresh_wanted_skills = refresh_wanted_skills
        self.source = source
        numbered = read_records(path)
        for number, record in numbered:
            check_record(path, number, record, source)
        records = [record for _, record in numbered]
        keys = [record.get("source_id") for record in records]
        if len(set(keys)) != len(keys):
            raise CommandError("같은 source_id가 두 번 들어 있어요.")

        now = timezone.now()
        targets = []
        for number, record in numbered:
            if is_target(record, source, now):
                if source == WANTED:
                    record = normalize_wanted(record, now)
                validate_target(path, number, record)
                targets.append(record)
        expected = {r["source_id"]: skill_flags(r) for r in targets}
        slugs = {slug for flags in expected.values() for slug in flags}
        skills = dict(Skill.objects.filter(slug__in=slugs).values_list("slug", "id"))
        unknown = sorted(slugs - skills.keys())
        if unknown:
            raise CommandError(f"서비스 DB에 없는 스킬이에요: {', '.join(unknown)}")

        try:
            with transaction.atomic():
                removed = self.remove_synthetic() if replace_synthetic else None
                preserved = {}
                counts = self.load(targets, expected, skills, preserved)
                counts["skipped"] = len(records) - len(targets)
                counts["relations_total"] = self.verify(
                    expected, skills, expect_jobs, expect_relations, preserved
                )
                if removed:
                    self.stdout.write(
                        "synthetic_removed={postings} scraps_removed={scraps} "
                        "match_scores_removed={scores}".format(**removed)
                    )
                self.report(len(records), counts, save)
                if not save:
                    raise DryRun
        except DryRun:
            self.stdout.write("--save가 없어 되돌렸어요.")

    def remove_synthetic(self):
        """합성 공고를 지운다. 스크랩 · 매칭 점수 · 기술 관계는 CASCADE로 같이 지워진다."""
        postings = JobPosting.objects.filter(source=SYNTHETIC)
        removed = {
            "postings": postings.count(),
            "scraps": JobScrap.objects.filter(job_posting__source=SYNTHETIC).count(),
            "scores": JobMatchScore.objects.filter(job_posting__source=SYNTHETIC).count(),
        }
        postings.delete()
        return removed

    def load(self, targets, expected, skills, preserved):
        """공고와 기술 관계를 넣는다. 이미 있는 공고는 빈 직군만 채운다."""
        counts = {
            "inserted": 0, "existing": 0, "roles_filled": 0, "relations": 0,
            "skills_refresh_skipped_review": 0,
        }
        for record in targets:
            fields = posting_fields(record)
            posting, created = JobPosting.objects.get_or_create(
                source=self.source, source_id=record["source_id"], defaults=fields
            )
            if not created:
                counts["existing"] += 1
                if self.refresh_wanted_skills and record.get("skill_review_required") is True:
                    preserved[record["source_id"]] = set(
                        posting.posting_skills.values_list(
                            "skill_id", "is_required", "alternative_group"
                        )
                    )
                    counts["skills_refresh_skipped_review"] += 1
                    continue
                if fields["job_roles"] and not posting.job_roles:
                    posting.job_roles = fields["job_roles"]
                    posting.save(update_fields=["job_roles", "updated_at"])
                    counts["roles_filled"] += 1
                if not self.refresh_wanted_skills:
                    continue
                old = {
                    slug: (required, group)
                    for slug, required, group in posting.posting_skills.values_list(
                        "skill__slug", "is_required", "alternative_group"
                    )
                }
                target = expected[record["source_id"]]
                if old == target:
                    continue
                if (
                    record.get("skill_review_required") is not False
                    or "alternative_skill_groups" not in record
                ):
                    raise CommandError("Skill refresh requires an explicitly non-review record")
                # Preserve the posting and scraps; invalidate only its cached matches.
                posting.posting_skills.all().delete()
                JobMatchScore.objects.filter(job_posting=posting).delete()
            else:
                counts["inserted"] += 1
            relations = [
                JobPostingSkill(
                    job_posting=posting,
                    skill_id=skills[slug],
                    is_required=required,
                    alternative_group=group,
                )
                for slug, (required, group) in sorted(expected[record["source_id"]].items())
            ]
            created_relations = JobPostingSkill.objects.bulk_create(
                relations, ignore_conflicts=True
            )
            counts["relations"] += len(created_relations)
        return counts

    def verify(self, expected, skills, expect_jobs, expect_relations, preserved):
        """DB에 남은 이 출처의 공고 · 기술 관계가 입력과 같은지 확인한다."""
        postings = JobPosting.objects.filter(source=self.source)
        if self.refresh_wanted_skills:
            postings = postings.filter(source_id__in=expected)
        actual_jobs = set(postings.values_list("source_id", flat=True))
        if actual_jobs != expected.keys():
            raise CommandError(
                f"{'합성' if self.source == SYNTHETIC else self.source} 공고가 입력과 달라요 "
                f"(DB {len(actual_jobs)}건, 입력 {len(expected)}건)."
            )
        actual_pairs = set(
            JobPostingSkill.objects.filter(job_posting__in=postings).values_list(
                "job_posting__source_id", "skill_id", "is_required", "alternative_group"
            )
        )
        expected_pairs = {
            (source_id, skills[slug], required, group)
            for source_id, flags in expected.items()
            if source_id not in preserved
            for slug, (required, group) in flags.items()
        }
        expected_pairs.update(
            (source_id, skill_id, required, group)
            for source_id, pairs in preserved.items()
            for skill_id, required, group in pairs
        )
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
            f"skills_refresh_skipped_review={counts['skills_refresh_skipped_review']} "
            f"saved={save}"
        )
