"""시드 기업 동기화 명령."""

from io import StringIO

import pytest
import yaml
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.companies.management.commands.sync_companies import (
    WIKI_FILE,
    default_path,
    load_companies,
    load_wiki,
)
from apps.companies.models import Company
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import create_company_wiki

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


@pytest.fixture
def wiki_file(tmp_path):
    def write(companies):
        path = tmp_path / WIKI_FILE
        path.write_text(
            yaml.safe_dump({"companies": companies}, allow_unicode=True), encoding="utf-8"
        )
        return path

    return write


def sections_of(name):
    document = WikiDocument.objects.get(company__name=name)
    return {
        section.template_key: (section.body, section.version)
        for section in WikiSection.objects.filter(document=document)
    }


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
        ([{"name": "토스", "industry": "가" * 31}], "industry"),
        ([{"name": "토스", "homepage_url": "toss.im"}], "homepage_url"),
        ([{"name": "토스", "homepage_url": "ftp://toss.im"}], "homepage_url"),
        ([{"name": "토스", "logo_image": "https://toss.im/logo.png"}], "logo_image"),
        ([{"name": "토스", "logo_image": "/company-logos/../secret.png"}], "logo_image"),
        ([{"name": "토스", "logo_image": "/company-logos/toss.gif"}], "logo_image"),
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


def test_fills_industry_and_homepage_only_when_empty(companies_file):
    Company.objects.create(name="토스", industry="금융", is_featured=True)
    path = companies_file(
        {"name": "토스", "industry": "핀테크", "homepage_url": "https://toss.im"},
        {"name": "네이버", "industry": "포털"},
    )

    stdout, _ = sync(path)

    toss = Company.objects.get(name="토스")
    # 이미 있던 업종은 그대로, 비어 있던 홈페이지만 채운다
    assert (toss.industry, toss.homepage_url) == ("금융", "https://toss.im")
    assert Company.objects.get(name="네이버").industry == "포털"
    assert "UPDATE 토스" in stdout and "CREATE 네이버" in stdout


def test_seeds_wiki_for_new_company(companies_file, wiki_file):
    path = companies_file({"name": "토스", "aliases": []})
    wiki_file({"토스": {"overview": "  간편송금 앱\n", "business": "- 송금"}})

    stdout, _ = sync(path)

    sections = sections_of("토스")
    assert sections["overview"] == ("간편송금 앱", 1)
    assert sections["business"] == ("- 송금", 1)
    assert sections["interview"] == ("", 1)
    # 편집이 아니라 처음 내용이다: 편집 수 0, version 1 이력에 같은 본문
    document = WikiDocument.objects.get(company__name="토스")
    assert document.edit_count == 0
    revision = WikiRevision.objects.get(section__template_key="overview", document=document)
    assert (revision.version, revision.body, revision.editor) == (1, "간편송금 앱", None)
    assert "WIKI FILL 토스 overview,business" in stdout
    assert "WIKI SUMMARY total=1 FILL=1" in stdout


def test_fills_only_untouched_empty_sections(companies_file, wiki_file):
    company = Company.objects.create(name="토스", is_featured=True)
    document = create_company_wiki(company)
    # 사용자가 사업 구조를 한 번 고쳤다 (version 2)
    WikiSection.objects.filter(document=document, template_key="business").update(
        body="사용자가 쓴 내용", version=2
    )
    path = companies_file({"name": "토스", "aliases": []})
    wiki_file({"토스": {"overview": "개요", "business": "시드 사업"}})

    stdout, _ = sync(path)

    sections = sections_of("토스")
    assert sections["overview"] == ("개요", 1)
    assert sections["business"] == ("사용자가 쓴 내용", 2)
    assert "WIKI FILL 토스 overview" in stdout

    # 다시 돌리면 채울 섹션이 없다
    stdout, _ = sync(path)
    assert "WIKI SKIP 토스" in stdout and "FILL=0" in stdout


def test_dry_run_does_not_touch_wiki(companies_file, wiki_file):
    Company.objects.create(name="네이버", is_featured=True)
    path = companies_file({"name": "토스"}, {"name": "네이버"})
    wiki_file({"토스": {"overview": "개요"}, "네이버": {"overview": "검색"}})

    stdout, _ = sync(path, dry_run=True)

    assert not WikiDocument.objects.exists()
    assert "WIKI FILL 토스 overview" in stdout and "WIKI FILL 네이버 overview" in stdout


def test_skips_wiki_when_file_is_missing(companies_file):
    stdout, _ = sync(companies_file({"name": "토스"}))

    assert not WikiDocument.objects.exists()
    assert "WIKI SUMMARY total=0 FILL=0" in stdout


@pytest.mark.parametrize(
    ("wiki", "message"),
    [
        ({"없는기업": {"overview": "개요"}}, "없는 기업"),
        ({"토스": {"salary": "연봉"}}, "없는 섹션"),
        ({"토스": {}}, "비어 있습니다"),
        ({"토스": {"overview": "가" * 20001}}, "20000자"),
        ([], "섹션 내용"),
    ],
)
def test_invalid_wiki_file_changes_nothing(companies_file, wiki_file, wiki, message):
    path = companies_file({"name": "토스"})
    wiki_file(wiki)

    with pytest.raises(CommandError, match=message):
        sync(path)

    assert not Company.objects.exists()


def test_explicit_wiki_path_must_exist(companies_file, tmp_path):
    with pytest.raises(CommandError, match="파일이 없습니다"):
        sync(companies_file({"name": "토스"}), wiki_path=tmp_path / "없음.yaml")


def test_real_wiki_file_covers_every_seed_company():
    entries = load_companies(default_path())
    wiki = load_wiki(default_path().with_name(WIKI_FILE), entries)

    assert set(wiki) == {entry["name_key"] for entry in entries}
    # 기업 개요 · 사업 구조는 모두 채우고, 면접 후기는 사용자가 쓰도록 비워 둔다
    assert all({"overview", "business"} <= set(bodies) for bodies in wiki.values())
    assert all("interview" not in bodies for bodies in wiki.values())
    assert all(entry["industry"] for entry in entries)


def test_fills_logo_only_when_empty(companies_file):
    Company.objects.create(name="토스", logo_image="/company-logos/custom.png", is_featured=True)
    path = companies_file(
        {"name": "토스", "logo_image": "/company-logos/toss.png"},
        {"name": "네이버", "logo_image": "/company-logos/naver.png"},
        {"name": "카카오페이"},
    )

    sync(path)

    logos = dict(Company.objects.values_list("name", "logo_image"))
    # 이미 있던 로고는 그대로, 새 기업은 yaml 값, 로고가 없으면 빈 값 (화면에서 첫 글자)
    assert logos == {
        "토스": "/company-logos/custom.png",
        "네이버": "/company-logos/naver.png",
        "카카오페이": "",
    }


def test_real_seed_logos_exist():
    """시드 yaml의 로고 주소마다 FE 정적 파일이 있어야 한다 (오타로 깨진 이미지 막기)."""
    public = default_path().parent.parent.parent / "frontend" / "public"
    logos = [c["logo_image"] for c in load_companies(default_path()) if c["logo_image"]]

    if not public.is_dir():
        pytest.skip("frontend 폴더가 없는 환경 (backend 컨테이너)")

    assert logos
    assert [logo for logo in logos if not (public / logo.lstrip("/")).is_file()] == []
