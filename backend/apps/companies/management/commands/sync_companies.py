"""시드 기업 목록(data/config/companies.yaml)을 company 테이블에 동기화한다.

- yaml에 있는 기업은 is_featured로 만들거나 고친다.
  같은 기업은 name_key(공백 제거 · 소문자)로 찾는다.
- 별칭은 yaml 별칭 뒤에 DB에만 있던 별칭을 이어 붙인다.
  관리자가 합치기로 더한 별칭을 지우지 않기 위해서다.
- yaml에서 빠진 시드 기업은 지우지 않고 MISSING으로만 알린다.
- 전체를 한 트랜잭션으로 저장하므로 중간에 실패하면 아무것도 바뀌지 않는다.

CLI:
  python manage.py sync_companies [--path PATH] [--dry-run]
"""

from collections import Counter
from pathlib import Path

import yaml
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from apps.companies.models import Company, make_name_key
from apps.companies.services import lock_company_names

RELATIVE_PATH = Path("data") / "config" / "companies.yaml"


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

        cleaned.append({"name": name, "name_key": key, "aliases": _unique(aliases)})

    return cleaned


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
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        entries = load_companies(options["path"] or default_path())

        try:
            with transaction.atomic():
                # 사용자 기업 추가와 겹치지 않게 같은 잠금을 쓴다
                lock_company_names()
                results = self.sync(entries, dry_run)
        except DatabaseError as exc:
            raise CommandError(f"ERROR: {exc}") from exc

        self.report(results, len(entries), dry_run)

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
                        name=entry["name"], aliases=entry["aliases"], is_featured=True
                    )

                continue

            # 사용자가 먼저 추가했으면 이름은 그대로 두고 시드 기업으로 표시만 한다
            changes = {}
            aliases = _unique([*entry["aliases"], *company.aliases])

            if aliases != company.aliases:
                changes["aliases"] = aliases

            if not company.is_featured:
                changes["is_featured"] = True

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
