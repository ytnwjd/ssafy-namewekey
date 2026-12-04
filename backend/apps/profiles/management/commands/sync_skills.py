"""정규 스킬 사전을 PostgreSQL에 동기화한다."""

from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from apps.profiles.models import Skill
from data.common.skill_dictionary import DEFAULT_PATH, DictionaryError, load_dictionary


class Command(BaseCommand):
    help = "스킬 사전 YAML을 읽어 스킬을 동기화합니다."

    def add_arguments(self, parser):
        parser.add_argument("--path", type=Path, default=DEFAULT_PATH)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        try:
            entries = load_dictionary(options["path"])
            if not entries:
                raise DictionaryError("스킬 목록이 비어 있습니다.")

            with transaction.atomic():
                results = self.sync(entries, dry_run)
                if not dry_run:
                    transaction.on_commit(lambda: self.report(results, len(entries), dry_run))
        except (DictionaryError, DatabaseError) as exc:
            raise CommandError(f"ERROR: {exc}") from exc

        if dry_run:
            self.report(results, len(entries), dry_run)

    def sync(self, entries, dry_run):
        """변경을 계획하고 기본 필드와 부모 FK를 순서대로 저장한다."""
        skills = Skill.objects.in_bulk(field_name="slug")
        slugs_by_pk = {skill.pk: slug for slug, skill in skills.items()}
        results = {}
        parent_changes = {}
        for entry in entries:
            slug = entry["slug"]
            parent_slug = entry["parent"]
            fields = {key: value for key, value in entry.items() if key not in ("slug", "parent")}
            skill = skills.get(slug)
            if skill is None:
                skill = skills[slug] = Skill(slug=slug, **fields)
                results[slug] = "CREATE"
                if not dry_run:
                    skill.save(force_insert=True)
            else:
                changes = {
                    name: value for name, value in fields.items() if getattr(skill, name) != value
                }
                results[slug] = "UPDATE" if changes else "SKIP"
                if changes and not dry_run:
                    for name, value in changes.items():
                        setattr(skill, name, value)
                    skill.save(update_fields=[*changes, "updated_at"])

            if slugs_by_pk.get(skill.parent_id) != parent_slug:
                parent_changes[slug] = parent_slug
                if results[slug] == "SKIP":
                    results[slug] = "UPDATE"

        if not dry_run:
            for slug, parent_slug in parent_changes.items():
                skill = skills[slug]
                skill.parent_id = skills[parent_slug].pk if parent_slug is not None else None
                skill.save(update_fields=["parent", "updated_at"])

        for slug in sorted(skills.keys() - results.keys()):
            results[slug] = "MISSING"
        return results

    def report(self, results, total, dry_run):
        for slug, action in results.items():
            if action == "MISSING":
                self.stderr.write(self.style.WARNING(f"MISSING {slug}"))
            else:
                self.stdout.write(f"{action} {slug}")

        counts = Counter(results.values())
        self.stdout.write(
            f"SUMMARY total={total} CREATE={counts['CREATE']} UPDATE={counts['UPDATE']} "
            f"SKIP={counts['SKIP']} MISSING={counts['MISSING']} dry-run={str(dry_run).lower()}"
        )
