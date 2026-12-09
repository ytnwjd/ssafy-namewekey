"""시드 기업 동기화 명령."""

from io import StringIO

import pytest
import yaml
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.companies.management.commands.sync_companies import default_path, load_companies
from apps.companies.models import Company

pytestmark = pytest.mark.django_db


@pytest.fixture
def companies_file(tmp_path):
    def write(*companies):
        path = tmp_path / "companies.yaml"
        path.write_text(
            yaml.safe_dump({"companies": list(companies)}, allow_unicode=True), encoding="utf-8"
        )
        return path

    return write


def sync(path, **options):
    stdout, stderr = StringIO(), StringIO()
    call_command("sync_companies", path=path, stdout=stdout, stderr=stderr, **options)
    return stdout.getvalue(), stderr.getvalue()


def snapshot():
    # DB 정렬 순서는 collation에 따라 달라서 파이썬에서 정렬한다
    return sorted(Company.objects.values_list("name", "name_key", "aliases", "is_featured"))


def test_creates_featured_companies(companies_file):
    path = companies_file(
        {"name": "토스", "aliases": ["비바리퍼블리카", "Toss"]},
        {"name": "LG CNS", "aliases": []},
    )

    stdout, stderr = sync(path)

    assert snapshot() == [
        ("LG CNS", "lgcns", [], True),
        ("토스", "토스", ["비바리퍼블리카", "Toss"], True),
    ]
    assert "SUMMARY total=2 CREATE=2 UPDATE=0 SKIP=0 MISSING=0 dry-run=false" in stdout
    assert stderr == ""


def test_rerun_changes_nothing(companies_file):
    path = companies_file({"name": "토스", "aliases": ["Toss"]})
    sync(path)
    before = Company.objects.values_list("id", "updated_at").get()

    stdout, _ = sync(path)

    assert Company.objects.values_list("id", "updated_at").get() == before
    assert "SKIP 토스" in stdout and "CREATE=0 UPDATE=0 SKIP=1" in stdout


def test_keeps_aliases_added_in_db(companies_file):
    Company.objects.create(name="토스", aliases=["Toss", "토스뱅크"], is_featured=True)

    stdout, _ = sync(companies_file({"name": "토스", "aliases": ["비바리퍼블리카", "Toss"]}))

    assert Company.objects.get().aliases == ["비바리퍼블리카", "Toss", "토스뱅크"]
    assert "UPDATE 토스" in stdout


def test_marks_user_added_company_as_featured(companies_file):
    Company.objects.create(name="LG  CNS", aliases=[])

    sync(companies_file({"name": "LG CNS", "aliases": ["엘지씨엔에스"]}))

    company = Company.objects.get()
    assert company.name == "LG  CNS"
    assert company.is_featured and company.aliases == ["엘지씨엔에스"]


def test_reports_missing_without_deleting(companies_file):
    Company.objects.create(name="옛 기업", is_featured=True)
    Company.objects.create(name="사용자 추가 기업")

    stdout, stderr = sync(companies_file({"name": "토스", "aliases": []}))

    assert Company.objects.count() == 3
    assert "MISSING 옛 기업" in stderr and "사용자 추가 기업" not in stderr
    assert "MISSING=1" in stdout


def test_dry_run_writes_nothing(companies_file):
    stdout, _ = sync(companies_file({"name": "토스", "aliases": []}), dry_run=True)

    assert not Company.objects.exists()
    assert "CREATE 토스" in stdout and "dry-run=true" in stdout


@pytest.mark.parametrize(
    ("companies", "message"),
    [
        ([], "비어 있습니다"),
        ([{"aliases": []}], "name이 필요합니다"),
        ([{"name": "LG CNS"}, {"name": "lg cns"}], "같은 기업"),
        ([{"name": "토스", "aliases": "Toss"}], "문자열 목록"),
    ],
)
def test_invalid_file_changes_nothing(companies_file, companies, message):
    Company.objects.create(name="기존 기업", is_featured=True)

    with pytest.raises(CommandError, match=message):
        sync(companies_file(*companies))

    assert snapshot() == [("기존 기업", "기존기업", [], True)]


def test_broken_yaml_is_command_error(tmp_path):
    path = tmp_path / "companies.yaml"
    path.write_text("companies: [\n", encoding="utf-8")

    with pytest.raises(CommandError, match="ERROR"):
        sync(path)


def test_real_seed_file_loads():
    companies = load_companies(default_path())

    assert default_path().name == "companies.yaml"
    assert len(companies) == 31
    assert {"네이버", "카카오", "토스"} <= {company["name"] for company in companies}
