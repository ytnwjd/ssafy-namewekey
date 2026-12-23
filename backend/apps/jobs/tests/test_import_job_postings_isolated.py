"""import_job_postings: Spark 내보내기 결과를 12/22 적재 규칙대로 서비스 DB에 넣는다."""

import json
import sys
from datetime import datetime
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.accounts.models import Classroom, User
from apps.jobs.models import (
    JobMatchScore,
    JobPosting,
    JobPostingSkill,
    JobScrap,
)
from apps.profiles.models import Skill

pytestmark = pytest.mark.django_db

KST = ZoneInfo("Asia/Seoul")


@pytest.fixture(autouse=True)
def isolated_database_guard(monkeypatch):
    """기존 적재 테스트는 pytest 전용 DB에서 수행한다."""
    monkeypatch.setattr(
        "apps.jobs.management.jobs_import_isolated.ensure_isolated_database",
        lambda: None,
    )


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
        "source": "wanted",
        "data_origin": "real",
        "service_import_approved": False,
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
    """jobs_export.py --mode export와 같은 형식의 텍스트."""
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
    if "--isolated" not in args:
        args = (*args, "--isolated")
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
    assert posting.source == "wanted"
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


def test_keeps_missing_posted_at_and_skips_review_required(tmp_path, skills):
    path = write_export(
        tmp_path,
        [
            record("SYN-1"),
            record("SYN-2", posted_at=None),
            record("SYN-3", review_required=True, required=("unknown-skill",)),
        ],
    )

    out = run(path, "--save")

    assert "inserted=2" in out
    assert "skipped=1" in out
    assert set(JobPosting.objects.values_list("source_id", flat=True)) == {"SYN-1", "SYN-2"}
    assert JobPosting.objects.get(source_id="SYN-2").posted_at is None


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

    with pytest.raises(CommandError, match="Wanted 실제 데이터 계약"):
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

    with pytest.raises(CommandError, match="Wanted 공고가 입력과 달라요"):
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
        "apps.jobs.management.jobs_import_isolated.open", tracking_open, raising=False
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
        (lambda r: {k: v for k, v in r.items() if k != "posted_at"}, "posted_at"),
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
        ({"location": "가" * 101}, "payload.location가 100자를 넘어요"),
        ({"education": "가" * 201}, "payload.education가 200자를 넘어요"),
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


def test_nullable_career_type_and_posted_at(tmp_path, skills):
    path = write_export(
        tmp_path,
        [record("NULL-1", career_type=None, posted_at=None)],
    )

    out = run(path, "--save")

    assert "inserted=1" in out

    posting = JobPosting.objects.get(source_id="NULL-1")

    assert posting.career_type is None
    assert posting.posted_at is None


def test_location_and_education_at_max_length(tmp_path, skills):
    path = write_export(
        tmp_path,
        [
            with_payload(
                "LIMIT-1",
                location="가" * 100,
                education="가" * 200,
            )
        ],
    )

    out = run(path, "--save")

    assert "inserted=1" in out

    posting = JobPosting.objects.get(source_id="LIMIT-1")

    assert posting.location == "가" * 100
    assert posting.education == "가" * 200


def test_posting_import_allowed_is_independent_of_review(tmp_path, skills):
    path = write_export(
        tmp_path,
        [
            record(
                "ALLOW-1",
                review_required=True,
                posting_import_allowed=True,
            ),
            record(
                "DENY-1",
                review_required=False,
                posting_import_allowed=False,
            ),
        ],
    )

    out = run(path, "--save")

    assert "inserted=1" in out
    assert "skipped=1" in out
    assert JobPosting.objects.filter(source_id="ALLOW-1").exists()
    assert not JobPosting.objects.filter(source_id="DENY-1").exists()


@pytest.fixture
def scrapper():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=99, region="대전", class_number=1, defaults={"name": "적재 테스트반"}
    )
    return User.objects.create_user(
        email="import-scrap@example.com",
        password="wekey-test-1234",
        name="스크랩",
        status=User.Status.APPROVED,
        classroom=classroom,
        terms_agreed_at=timezone.now(),
    )


def seed_synthetic(source_id="SYN-1"):
    """기존 합성 공고를 ORM으로 준비한다."""
    return JobPosting.objects.create(
        source="synthetic",
        source_id=source_id,
        url=f"https://example.com/jobs/{source_id}",
        company_name_raw="테스트 기업",
        title="합성 테스트 공고",
        career_type="new",
        posted_at=timezone.now(),
        is_always_open=True,
    )


def run_wanted(tmp_path, records, *args):
    return run(
        write_export(tmp_path, records),
        "--source",
        "wanted",
        *args,
    )


def test_wanted_source_option(tmp_path, skills):
    out = run_wanted(
        tmp_path,
        [record("W-1")],
        "--save",
    )

    assert "inserted=1" in out
    assert JobPosting.objects.get().source == "wanted"


def test_wanted_reimport_preserves_null_posted_at(tmp_path, skills):
    item = record("W-1", posted_at=None)

    run_wanted(tmp_path, [item], "--save")
    out = run_wanted(tmp_path, [item], "--save")

    assert "existing=1" in out
    assert JobPosting.objects.get().posted_at is None


def test_wanted_preserves_normalized_career(tmp_path, skills):
    item = record(
        "W-1",
        career_type="experienced",
        career_min=3,
        career_max=8,
    )

    run_wanted(tmp_path, [item], "--save")

    posting = JobPosting.objects.get()

    assert (
        posting.career_type,
        posting.career_min,
        posting.career_max,
    ) == ("experienced", 3, 8)


def test_wanted_keeps_expired_postings(tmp_path, skills):
    item = record(
        "W-1",
        posted_at=None,
        deadline_at="2026-01-01",
        is_always_open=False,
        posting_import_allowed=True,
    )

    run_wanted(tmp_path, [item], "--save")

    assert JobPosting.objects.filter(
        source="wanted",
        source_id="W-1",
    ).exists()


def test_wanted_rejects_synthetic_records(tmp_path, skills):
    item = record("SYN-1", source="synthetic")

    with pytest.raises(CommandError, match="Wanted"):
        run_wanted(tmp_path, [item], "--save")

    assert not JobPosting.objects.exists()


def test_replace_synthetic_removes_related_data(tmp_path, skills, scrapper):
    synthetic = seed_synthetic()
    seed_synthetic("SYN-2")

    JobScrap.objects.create(
        user=scrapper,
        job_posting=synthetic,
    )

    JobMatchScore.objects.create(
        user=scrapper,
        job_posting=synthetic,
        score=80,
        computed_at=timezone.now(),
    )

    out = run_wanted(
        tmp_path,
        [record("W-1")],
        "--replace-synthetic",
        "--save",
    )

    assert "synthetic_removed=2" in out
    assert "scraps_removed=1" in out
    assert "match_scores_removed=1" in out

    assert list(JobPosting.objects.values_list("source", "source_id")) == [("wanted", "W-1")]

    assert not JobScrap.objects.exists()
    assert not JobMatchScore.objects.exists()


def test_replace_synthetic_dry_run_rolls_back(tmp_path, skills, scrapper):
    synthetic = seed_synthetic()

    JobScrap.objects.create(
        user=scrapper,
        job_posting=synthetic,
    )

    JobMatchScore.objects.create(
        user=scrapper,
        job_posting=synthetic,
        score=80,
        computed_at=timezone.now(),
    )

    out = run_wanted(
        tmp_path,
        [record("W-1")],
        "--replace-synthetic",
    )

    assert "synthetic_removed=1" in out
    assert "scraps_removed=1" in out
    assert "match_scores_removed=1" in out

    assert JobPosting.objects.filter(pk=synthetic.pk).exists()
    assert not JobPosting.objects.filter(source="wanted").exists()
    assert JobScrap.objects.filter(job_posting=synthetic).exists()
    assert JobMatchScore.objects.filter(job_posting=synthetic).exists()


def test_replace_synthetic_rolls_back_on_verification_failure(tmp_path, skills):
    synthetic = seed_synthetic()

    with pytest.raises(CommandError):
        run_wanted(
            tmp_path,
            [record("W-1")],
            "--replace-synthetic",
            "--expect-jobs",
            "999",
            "--save",
        )

    assert JobPosting.objects.filter(pk=synthetic.pk).exists()
    assert not JobPosting.objects.filter(source="wanted").exists()


def test_replace_synthetic_rejects_empty_targets(tmp_path, skills):
    synthetic = seed_synthetic()

    item = record(
        "W-1",
        posting_import_allowed=False,
    )

    with pytest.raises(CommandError, match="적재 대상"):
        run_wanted(
            tmp_path,
            [item],
            "--replace-synthetic",
            "--save",
        )

    assert JobPosting.objects.filter(pk=synthetic.pk).exists()
    assert not JobPosting.objects.filter(source="wanted").exists()


def test_refresh_wanted_skills_preserves_posting_identity(tmp_path, skills):
    path = write_export(tmp_path, [record("group-test", required=("python",))])
    run(path, "--save")
    posting = JobPosting.objects.get(source_id="group-test")
    new = record(
        "group-test",
        required=(),
        skill_review_required=False,
        alternative_skill_groups=[{"skills": ["python", "kotlin"], "is_required": True}],
    )
    path = write_export(tmp_path, [new])
    with pytest.raises(CommandError):
        run(path, "--save")
    run(path, "--refresh-wanted-skills")
    assert posting.posting_skills.count() == 1
    run(path, "--refresh-wanted-skills", "--save")
    assert JobPosting.objects.get(source_id="group-test").pk == posting.pk
    assert set(posting.posting_skills.values_list("skill__slug", "alternative_group")) == {
        ("python", 1),
        ("kotlin", 1),
    }
    run(path, "--refresh-wanted-skills", "--save")


def test_refresh_preserves_reviewed_and_omitted_postings(tmp_path, skills, scrapper):
    initial = [record(key) for key in ("review", "update", "omitted")]
    run_wanted(tmp_path, initial, "--save")
    postings = {p.source_id: p for p in JobPosting.objects.all()}
    for posting in postings.values():
        JobScrap.objects.create(user=scrapper, job_posting=posting)
        JobMatchScore.objects.create(
            user=scrapper, job_posting=posting, score=80, computed_at=timezone.now()
        )
    updated = [
        record("review", required=(), skill_review_required=True, alternative_skill_groups=[]),
        record("update", required=("django",), skill_review_required=False,
                alternative_skill_groups=[]),
    ]
    args = ("--refresh-wanted-skills", "--expect-jobs", "2", "--expect-relations", "2")
    run_wanted(tmp_path, updated, *args)
    assert JobMatchScore.objects.count() == 3
    assert postings["update"].posting_skills.get().skill.slug == "python"
    with pytest.raises(CommandError):
        run_wanted(tmp_path, updated, "--refresh-wanted-skills", "--expect-relations", "99", "--save")
    assert JobMatchScore.objects.count() == 3
    assert postings["update"].posting_skills.get().skill.slug == "python"
    out = run_wanted(tmp_path, updated, *args, "--save")
    assert "skills_refresh_skipped_review=1" in out
    assert "relations_total=2" in out
    assert JobPosting.objects.count() == 3
    assert JobScrap.objects.count() == 3
    for key, slug in (("review", "python"), ("update", "django"), ("omitted", "python")):
        assert postings[key].posting_skills.get().skill.slug == slug
    assert set(JobMatchScore.objects.values_list("job_posting__source_id", flat=True)) == {
        "review", "omitted"
    }
    out = run_wanted(tmp_path, updated, *args, "--save")
    assert "relations_inserted=0" in out
    with pytest.raises(CommandError):
        run_wanted(tmp_path, updated, "--save")
    assert JobPosting.objects.count() == 3
