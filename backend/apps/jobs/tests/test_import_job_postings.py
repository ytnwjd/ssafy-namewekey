"""import_job_postings: Spark 내보내기 결과를 12/22 적재 규칙대로 서비스 DB에 넣는다."""

import json
import sys
from datetime import datetime
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.jobs.models import JobPosting, JobPostingSkill
from apps.profiles.models import Skill

pytestmark = pytest.mark.django_db

KST = ZoneInfo("Asia/Seoul")


@pytest.fixture
def skills():
    """테스트에서 쓰는 스킬. slug → Skill."""
    return {
        slug: Skill.objects.create(slug=slug, name=slug, category=Skill.Category.BACKEND)
        for slug in ("python", "django", "docker", "kotlin")
    }


def record(source_id, *, required=("python",), preferred=(), role="backend", **overrides):
    """Spark 내보내기 기록 하나."""
    base = {
        "source": "synthetic",
        "source_id": source_id,
        "dataset_purpose": "demo",
        "posted_at": "2026-12-16",
        "deadline_at": "2027-01-17",
        "is_always_open": False,
        "career_type": "new",
        "career_min": 0,
        "career_max": 0,
        "review_required": False,
        "required_skill_candidates": list(required),
        "preferred_skill_candidates": list(preferred),
        "predicted_role": role,
        "payload": {
            "url": f"https://jobs.example.invalid/postings/{source_id}",
            "company_name_raw": "가상기업",
            "title": f"백엔드 개발자 {source_id}",
            "raw_text": "본문",
            "keywords": "백엔드 개발자, 정산",
            "source_job_codes": '["SX00"]',
            "location": "서울특별시 마포구",
            "employment_type": "정규직",
            "education": "학력무관",
            "salary_text": "면접 후 결정",
        },
    }
    return {**base, **overrides}


def export_text(records, *, complete=True):
    """jobs_synthetic_db.py --mode export와 같은 형식의 텍스트."""
    lines = ["WARN spark log line"]
    lines += ["JOB_RECORD=" + json.dumps(r, ensure_ascii=False) for r in records]
    if complete:
        lines.append(f"EXPORT_COMPLETE={len(records)}")
    return "\n".join(lines) + "\n"


def write_export(tmp_path, records, *, complete=True, name="export.txt"):
    """export_text를 파일로 만든다."""
    path = tmp_path / name
    path.write_text(export_text(records, complete=complete), encoding="utf-8")
    return str(path)


def run(path, *args):
    out = StringIO()
    call_command("import_job_postings", path, *args, stdout=out)
    return out.getvalue()


def relations():
    return set(
        JobPostingSkill.objects.values_list("job_posting__source_id", "skill__slug", "is_required")
    )


def test_without_save_nothing_is_stored(tmp_path, skills):
    out = run(write_export(tmp_path, [record("SYN-1")]))

    assert "inserted=1" in out
    assert "saved=False" in out
    assert not JobPosting.objects.exists()
    assert not JobPostingSkill.objects.exists()


def test_imports_postings_with_fields_roles_and_skills(tmp_path, skills):
    path = write_export(
        tmp_path,
        [
            record("SYN-1", required=("python", "django"), preferred=("docker",)),
            record("SYN-2", required=(), preferred=("kotlin",), role=None),
        ],
    )

    out = run(path, "--save")

    assert "inserted=2" in out
    posting = JobPosting.objects.get(source_id="SYN-1")
    assert posting.source == "synthetic"
    assert posting.job_roles == ["backend"]
    assert posting.keywords == ["백엔드 개발자", "정산"]
    assert posting.source_job_codes == ["SX00"]
    assert posting.description == "본문"
    # 날짜만 있으면 등록은 KST 하루의 시작, 마감은 하루의 끝
    assert posting.posted_at == datetime(2026, 12, 16, tzinfo=KST)
    assert posting.deadline_at.astimezone(KST).date().isoformat() == "2027-01-17"
    assert posting.deadline_at.astimezone(KST).hour == 23
    assert JobPosting.objects.get(source_id="SYN-2").job_roles == []
    assert relations() == {
        ("SYN-1", "python", True),
        ("SYN-1", "django", True),
        ("SYN-1", "docker", False),
        ("SYN-2", "kotlin", False),
    }


def test_skips_missing_posted_at_and_review_required(tmp_path, skills):
    path = write_export(
        tmp_path,
        [
            record("SYN-1"),
            record("SYN-2", posted_at=None),
            record("SYN-3", review_required=True, required=("unknown-skill",)),
        ],
    )

    out = run(path, "--save")

    assert "inserted=1" in out
    assert "skipped=2" in out
    assert list(JobPosting.objects.values_list("source_id", flat=True)) == ["SYN-1"]


def test_skill_in_both_required_and_preferred_is_required(tmp_path, skills):
    path = write_export(
        tmp_path, [record("SYN-1", required=("python",), preferred=("python", "docker"))]
    )

    run(path, "--save")

    assert relations() == {("SYN-1", "python", True), ("SYN-1", "docker", False)}


def test_reimport_adds_nothing(tmp_path, skills):
    path = write_export(tmp_path, [record("SYN-1", preferred=("docker",))])
    run(path, "--save")

    out = run(path, "--save")

    assert "inserted=0" in out
    assert "existing=1" in out
    assert "relations_inserted=0" in out
    assert JobPosting.objects.count() == 1
    assert JobPostingSkill.objects.count() == 2


def test_reimport_fills_roles_only_when_empty(tmp_path, skills):
    run(
        write_export(tmp_path, [record("SYN-1", role=None), record("SYN-2", role="data")]), "--save"
    )

    path = write_export(
        tmp_path, [record("SYN-1", role="backend"), record("SYN-2", role="backend")], name="2.txt"
    )
    out = run(path, "--save")

    assert "roles_filled=1" in out
    assert JobPosting.objects.get(source_id="SYN-1").job_roles == ["backend"]
    assert JobPosting.objects.get(source_id="SYN-2").job_roles == ["data"]


def test_unknown_skill_fails_without_storing(tmp_path, skills):
    path = write_export(tmp_path, [record("SYN-1"), record("SYN-2", required=("rust",))])

    with pytest.raises(CommandError, match="rust"):
        run(path, "--save")

    assert not JobPosting.objects.exists()


def test_rejects_non_demo_records(tmp_path, skills):
    path = write_export(tmp_path, [record("SYN-1"), record("SYN-2", source="saramin")])

    with pytest.raises(CommandError, match="합성 시연 데이터"):
        run(path, "--save")

    assert not JobPosting.objects.exists()


def test_rejects_incomplete_export_and_duplicate_ids(tmp_path, skills):
    incomplete = write_export(tmp_path, [record("SYN-1")], complete=False, name="a.txt")
    text = open(incomplete, encoding="utf-8").read() + "EXPORT_COMPLETE=2\n"
    open(incomplete, "w", encoding="utf-8").write(text)
    with pytest.raises(CommandError, match="덜 끝났"):
        run(incomplete, "--save")

    duplicated = write_export(tmp_path, [record("SYN-1"), record("SYN-1")], name="b.txt")
    with pytest.raises(CommandError, match="두 번"):
        run(duplicated, "--save")

    assert not JobPosting.objects.exists()


def test_expected_counts_must_match(tmp_path, skills):
    path = write_export(tmp_path, [record("SYN-1", preferred=("docker",))])

    with pytest.raises(CommandError, match="기대 3건"):
        run(path, "--save", "--expect-relations", "3")
    assert not JobPosting.objects.exists()

    out = run(path, "--save", "--expect-jobs", "1", "--expect-relations", "2")
    assert "relations_total=2" in out


def test_fails_when_db_has_synthetic_postings_not_in_input(tmp_path, skills):
    run(write_export(tmp_path, [record("SYN-1"), record("SYN-2")]), "--save")

    with pytest.raises(CommandError, match="합성 공고가 입력과 달라요"):
        run(write_export(tmp_path, [record("SYN-1")], name="2.txt"), "--save")

    assert JobPosting.objects.count() == 2


def test_reads_standard_input_with_dash(tmp_path, skills, monkeypatch):
    text = open(write_export(tmp_path, [record("SYN-1")]), encoding="utf-8").read()
    monkeypatch.setattr("sys.stdin", StringIO(text))

    out = run("-", "--save")

    assert "inserted=1" in out
    assert JobPosting.objects.filter(source_id="SYN-1").exists()


# ── 입력 검증 (줄 번호 · 필수 키 · 길이 · 형식) ──


def with_payload(source_id, **payload):
    base = record(source_id)
    return {**base, "payload": {**base["payload"], **payload}}


def test_missing_file_fails_with_message(tmp_path, skills):
    with pytest.raises(CommandError, match="입력 파일을 열 수 없어요"):
        run(str(tmp_path / "missing.txt"), "--save")


def test_file_is_closed_even_when_reading_fails(tmp_path, skills, monkeypatch):
    path = tmp_path / "broken.txt"
    path.write_text("JOB_RECORD={not json\n", encoding="utf-8")
    opened = []

    def tracking_open(*args, **kwargs):
        opened.append(open(*args, **kwargs))
        return opened[-1]

    monkeypatch.setattr(
        "apps.jobs.management.commands.import_job_postings.open", tracking_open, raising=False
    )

    with pytest.raises(CommandError, match="broken.txt 1번째 줄"):
        run(str(path), "--save")

    assert opened and opened[0].closed


def test_invalid_record_reports_line_and_source_id(tmp_path, skills):
    # 1번째 줄은 Spark 로그, 기록은 2번째 줄부터
    path = write_export(tmp_path, [record("SYN-1"), record("SYN-2", dataset_purpose="real")])

    with pytest.raises(CommandError, match=r"export.txt 3번째 줄 \(source_id=SYN-2\)"):
        run(path, "--save")

    assert not JobPosting.objects.exists()


@pytest.mark.parametrize(
    ("broken", "missing"),
    [
        (lambda r: {k: v for k, v in r.items() if k != "career_type"}, "career_type"),
        (
            lambda r: {**r, "payload": {k: v for k, v in r["payload"].items() if k != "url"}},
            "payload.url",
        ),
    ],
)
def test_missing_required_key_is_named(tmp_path, skills, broken, missing):
    path = write_export(tmp_path, [record("SYN-1"), broken(record("SYN-2"))])

    with pytest.raises(CommandError, match=rf"3번째 줄 \(source_id=SYN-2\).*{missing}"):
        run(path, "--save")

    assert not JobPosting.objects.exists()


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"title": "가" * 201}, "payload.title가 200자를 넘어요"),
        ({"location": "가" * 31}, "payload.location가 30자를 넘어요"),
        ({"url": "javascript:alert(1)"}, "http\\(s\\) 주소가 아니에요"),
        ({"url": "ftp://jobs.example.invalid/1"}, "http\\(s\\) 주소가 아니에요"),
    ],
)
def test_out_of_range_payload_fails_without_storing(tmp_path, skills, payload, message):
    path = write_export(tmp_path, [record("SYN-1"), with_payload("SYN-2", **payload)])

    with pytest.raises(CommandError, match=message):
        run(path, "--save")

    assert not JobPosting.objects.exists()


def test_skipped_records_are_not_field_checked(tmp_path, skills):
    skipped = with_payload("SYN-2", url="not a url")
    path = write_export(tmp_path, [record("SYN-1"), {**skipped, "review_required": True}])

    out = run(path, "--save")

    assert "inserted=1" in out
    assert "skipped=1" in out


@pytest.mark.parametrize("expect_jobs", ["1", "3"])
def test_expect_jobs_mismatch_fails(tmp_path, skills, expect_jobs):
    path = write_export(tmp_path, [record("SYN-1"), record("SYN-2")])

    with pytest.raises(CommandError, match=f"기대 {expect_jobs}건"):
        run(path, "--save", "--expect-jobs", expect_jobs)

    assert not JobPosting.objects.exists()


def test_missing_completion_marker_fails_without_storing(tmp_path, skills):
    # 내보내기가 중간에 끊기면 EXPORT_COMPLETE 줄이 없다. 일부만 넣지 않고 실패한다
    path = write_export(tmp_path, [record("SYN-1"), record("SYN-2")], complete=False)

    with pytest.raises(CommandError, match="EXPORT_COMPLETE"):
        run(path, "--save")

    assert not JobPosting.objects.exists()


def test_missing_completion_marker_on_standard_input_fails(skills, monkeypatch):
    monkeypatch.setattr(sys, "stdin", StringIO(export_text([record("SYN-1")], complete=False)))

    with pytest.raises(CommandError, match="표준 입력.*EXPORT_COMPLETE"):
        run("-", "--save")

    assert not JobPosting.objects.exists()
