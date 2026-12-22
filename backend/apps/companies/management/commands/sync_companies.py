"""시드 기업 목록(data/config/companies.yaml)을 company 테이블에 동기화한다.

- yaml에 있는 기업은 is_featured로 만들거나 고친다.
  같은 기업은 name_key(공백 제거 · 소문자)로 찾는다.
- 별칭은 yaml 별칭 뒤에 DB에만 있던 별칭을 이어 붙인다.
  관리자가 합치기로 더한 별칭을 지우지 않기 위해서다.
- 업종(industry) · 홈페이지(homepage_url) · 로고(logo_image)는 DB 값이 비어 있을 때만 채운다.
- yaml에서 빠진 시드 기업은 지우지 않고 MISSING으로만 알린다.
- 같은 폴더의 company_wiki.yaml이 있으면 기업 위키 기본 내용(면접 후기를 뺀 섹션)을 넣는다.
  위키가 없으면 내용을 넣어 만들고, 있으면 아무도 고치지 않은 빈 섹션만 채운다.
- 전체를 한 트랜잭션으로 저장하므로 중간에 실패하면 아무것도 바뀌지 않는다.

CLI:
  python manage.py sync_companies [--path PATH] [--wiki-path PATH] [--dry-run]
"""

import re
from collections import Counter
from pathlib import Path

import yaml
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import URLValidator
from django.db import DatabaseError, transaction

from apps.companies.models import Company, make_name_key
from apps.companies.services import lock_company_names
from apps.wiki.services import COMPANY_SECTIONS, seed_company_wiki

RELATIVE_PATH = Path("data") / "config" / "companies.yaml"
WIKI_FILE = "company_wiki.yaml"

# Company 모델 · 위키 섹션 API와 같은 길이 제한
INDUSTRY_MAX = 30
HOMEPAGE_MAX = 200
# 로고는 FE 정적 파일(frontend/public/company-logos/)만 쓴다 (외부 주소 · 경로 조작 막기)
LOGO_PATTERN = re.compile(r"/company-logos/[a-z0-9-]+\.(?:png|svg)")
WIKI_BODY_MAX = 20000
WIKI_KEYS = {key for key, _ in COMPANY_SECTIONS}


def default_path():
    """기본 yaml 경로. 컨테이너는 /app/data, 로컬 저장소는 backend 옆 data 폴더를 쓴다."""
    for base in (settings.BASE_DIR, settings.BASE_DIR.parent):
        path = base / RELATIVE_PATH

        if path.is_file():
            return path

    return settings.BASE_DIR.parent / RELATIVE_PATH


def load_companies(path):
    """yaml을 읽어 [{name, name_key, aliases}]로 정리한다. 형식이 틀리면 CommandError."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise CommandError(f"ERROR: {path}: {exc}") from exc

    companies = data.get("companies") if isinstance(data, dict) else None

    if not isinstance(companies, list) or not companies:
        raise CommandError(f"ERROR: {path}: companies 목록이 비어 있습니다.")

    cleaned = []
    seen = {}

    for index, item in enumerate(companies):
        name = item.get("name") if isinstance(item, dict) else None
        name = name.strip() if isinstance(name, str) else ""

        if not name:
            raise CommandError(f"ERROR: companies[{index}]: name이 필요합니다.")

        key = make_name_key(name)

        if key in seen:
            raise CommandError(
                f"ERROR: companies[{index}]: {name!r}이 {seen[key]!r}와 같은 기업입니다."
            )

        seen[key] = name
        aliases = item.get("aliases") or []

        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise CommandError(f"ERROR: companies[{index}] ({name}): aliases는 문자열 목록입니다.")

        cleaned.append(
            {
                "name": name,
                "name_key": key,
                "aliases": _unique(aliases),
                "industry": _industry(item, index, name),
                "homepage_url": _homepage(item, index, name),
                "logo_image": _logo(item, index, name),
            }
        )

    return cleaned


def _industry(item, index, name):
    """업종. 없으면 빈 문자열. 30자를 넘으면 CommandError."""
    industry = item.get("industry") or ""

    if not isinstance(industry, str) or len(industry.strip()) > INDUSTRY_MAX:
        raise CommandError(
            f"ERROR: companies[{index}] ({name}): industry는 {INDUSTRY_MAX}자까지인 문자열입니다."
        )

    return industry.strip()


def _logo(item, index, name):
    """로고 주소. 없으면 빈 문자열. /company-logos/파일 이름 꼴이 아니면 CommandError."""
    logo = item.get("logo_image") or ""

    if not isinstance(logo, str) or (logo and not LOGO_PATTERN.fullmatch(logo.strip())):
        raise CommandError(
            f"ERROR: companies[{index}] ({name}): logo_image는 /company-logos/이름.png(svg)입니다."
        )

    return logo.strip()


def _homepage(item, index, name):
    """홈페이지 주소. 없으면 빈 문자열. http(s) 주소가 아니면 CommandError."""
    url = item.get("homepage_url") or ""
    error = f"ERROR: companies[{index}] ({name}): homepage_url은 http(s) 주소입니다."

    if not isinstance(url, str) or len(url.strip()) > HOMEPAGE_MAX:
        raise CommandError(error)

    url = url.strip()

    if url:
        try:
            URLValidator(schemes=["http", "https"])(url)
        except ValidationError as exc:
            raise CommandError(error) from exc

    return url


def load_wiki(path, entries):
    """기업 위키 기본 내용 yaml을 읽어 {name_key: {template_key: 본문}}으로 정리한다.

    path가 없으면 빈 dict. 형식이 틀리거나 companies.yaml에 없는 기업이면 CommandError.
    """
    if path is None or not Path(path).is_file():
        return {}

    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise CommandError(f"ERROR: {path}: {exc}") from exc

    companies = data.get("companies") if isinstance(data, dict) else None

    if not isinstance(companies, dict):
        raise CommandError(f"ERROR: {path}: companies는 기업 이름 → 섹션 내용입니다.")

    known = {entry["name_key"] for entry in entries}
    result = {}

    for name, sections in companies.items():
        key = make_name_key(str(name))

        if key not in known:
            raise CommandError(f"ERROR: {path}: {name!r}은 companies.yaml에 없는 기업입니다.")

        if not isinstance(sections, dict) or not sections:
            raise CommandError(f"ERROR: {path}: {name!r}의 섹션 내용이 비어 있습니다.")

        unknown = set(sections) - WIKI_KEYS

        if unknown:
            raise CommandError(f"ERROR: {path}: {name!r}에 없는 섹션 {sorted(unknown)}이 있습니다.")

        bodies = {}

        for section, body in sections.items():
            if not isinstance(body, str) or len(body.strip()) > WIKI_BODY_MAX:
                raise CommandError(
                    f"ERROR: {path}: {name!r}의 {section}는 {WIKI_BODY_MAX}자까지인 문자열입니다."
                )

            bodies[section] = body.strip()

        result[key] = bodies

    return result


def _unique(values):
    """공백을 정리하고 빈 값 · 중복을 뺀다. 처음 나온 순서를 지킨다."""
    result = []

    for value in values:
        value = value.strip()

        if value and value not in result:
            result.append(value)

    return result


class Command(BaseCommand):
    help = "시드 기업 목록 yaml을 읽어 기업을 동기화합니다."

    def add_arguments(self, parser):
        parser.add_argument("--path", type=Path, default=None)
        # 기본값: --path와 같은 폴더의 company_wiki.yaml (없으면 위키는 건너뛴다)
        parser.add_argument("--wiki-path", type=Path, default=None)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        path = options["path"] or default_path()
        entries = load_companies(path)
        wiki_path = options["wiki_path"]

        if wiki_path is not None and not wiki_path.is_file():
            raise CommandError(f"ERROR: {wiki_path}: 파일이 없습니다.")

        wiki = load_wiki(wiki_path or Path(path).with_name(WIKI_FILE), entries)

        try:
            with transaction.atomic():
                # 사용자 기업 추가와 겹치지 않게 같은 잠금을 쓴다
                lock_company_names()
                results = self.sync(entries, dry_run)
                wiki_results = self.sync_wiki(entries, wiki, dry_run)
        except DatabaseError as exc:
            raise CommandError(f"ERROR: {exc}") from exc

        self.report(results, len(entries), dry_run)
        self.report_wiki(wiki_results)

    def sync(self, entries, dry_run):
        """기업마다 CREATE · UPDATE · SKIP을 정하고 dry-run이 아니면 저장한다."""
        companies = {company.name_key: company for company in Company.objects.select_for_update()}
        results = {}

        for entry in entries:
            company = companies.get(entry["name_key"])

            if company is None:
                results[entry["name"]] = "CREATE"

                if not dry_run:
                    Company.objects.create(
                        name=entry["name"],
                        aliases=entry["aliases"],
                        industry=entry["industry"],
                        homepage_url=entry["homepage_url"],
                        logo_image=entry["logo_image"],
                        is_featured=True,
                    )

                continue

            # 사용자가 먼저 추가했으면 이름은 그대로 두고 시드 기업으로 표시만 한다
            changes = {}
            aliases = _unique([*entry["aliases"], *company.aliases])

            if aliases != company.aliases:
                changes["aliases"] = aliases

            if not company.is_featured:
                changes["is_featured"] = True

            # 사용자 · 관리자가 이미 넣은 값은 덮어쓰지 않는다
            for field in ("industry", "homepage_url", "logo_image"):
                if entry[field] and not getattr(company, field):
                    changes[field] = entry[field]

            results[company.name] = "UPDATE" if changes else "SKIP"

            if changes and not dry_run:
                for field, value in changes.items():
                    setattr(company, field, value)

                company.save(update_fields=[*changes, "updated_at"])

        keys = {entry["name_key"] for entry in entries}

        for company in companies.values():
            if company.is_featured and company.name_key not in keys:
                results[company.name] = "MISSING"

        return results

    def sync_wiki(self, entries, wiki, dry_run):
        """기업마다 위키에 넣은(넣을) 섹션 key 목록. 넣을 게 없으면 빈 목록."""
        companies = {company.name_key: company for company in Company.objects.all()}
        results = {}

        for entry in entries:
            bodies = wiki.get(entry["name_key"])

            if not bodies:
                continue

            company = companies.get(entry["name_key"])

            if company is None:
                # dry-run이라 아직 만들지 않은 기업. 만들면 위키도 새로 생긴다
                results[entry["name"]] = [key for key, _ in COMPANY_SECTIONS if bodies.get(key)]
            else:
                results[company.name] = seed_company_wiki(company, bodies, dry_run=dry_run)

        return results

    def report_wiki(self, results):
        """위키 결과. 채운 섹션이 있으면 WIKI FILL, 이미 내용이 있으면 WIKI SKIP."""
        for name, keys in results.items():
            if keys:
                self.stdout.write(f"WIKI FILL {name} {','.join(keys)}")
            else:
                self.stdout.write(f"WIKI SKIP {name}")

        filled = sum(1 for keys in results.values() if keys)
        self.stdout.write(f"WIKI SUMMARY total={len(results)} FILL={filled}")

    def report(self, results, total, dry_run):
        """기업별 결과와 요약 한 줄을 출력한다. MISSING은 stderr 경고로 쓴다."""
        for name, action in results.items():
            if action == "MISSING":
                self.stderr.write(self.style.WARNING(f"MISSING {name}"))
            else:
                self.stdout.write(f"{action} {name}")

        counts = Counter(results.values())
        self.stdout.write(
            f"SUMMARY total={total} CREATE={counts['CREATE']} UPDATE={counts['UPDATE']} "
            f"SKIP={counts['SKIP']} MISSING={counts['MISSING']} dry-run={str(dry_run).lower()}"
        )
