"""이미 있는 개인 위키의 취준 현황 아래에 보유 기술 하위 섹션을 만들어 준다.

12/13부터 보유 기술을 추가하면 하위 섹션이 생긴다 (apps.wiki.services.add_skill_subsections).
그 전에 가입한 사람의 기술도 같은 모양이 되게 한 번 채운다. 서비스 함수를 가져오지 않고
그 시점 규칙을 여기에 복사해 둔다 (나중에 규칙이 바뀌어도 이 결과는 바뀌지 않게).
- 같은 제목(대소문자 무시)의 하위 섹션이 있으면 만들지 않는다
- 하위 섹션은 40개까지, 숨긴 취준 현황 · 삭제된 위키는 건너뛴다
- 편집 수 · 최근 편집 시각은 건드리지 않는다 (사람이 고친 것이 아니라서)
되돌려도 만든 섹션은 지우지 않는다.
"""

from django.db import migrations
from django.db.models import Max

SUBSECTION_LIMIT = 40
SUMMARY = "보유 기술 추가"


def backfill(apps, schema_editor):
    """개인 위키마다 주인의 보유 기술 중 없는 것을 하위 섹션으로 붙인다."""
    db = schema_editor.connection.alias
    WikiSection = apps.get_model("wiki", "WikiSection")
    WikiRevision = apps.get_model("wiki", "WikiRevision")
    UserSkill = apps.get_model("profiles", "UserSkill")

    parents = WikiSection.objects.using(db).filter(
        template_key="job_status",
        parent__isnull=True,
        is_hidden=False,
        document__doc_type="personal",
        document__deleted_at__isnull=True,
        document__owner__isnull=False,
    )

    for parent in parents.select_related("document").order_by("id"):
        document = parent.document
        names = list(
            UserSkill.objects.using(db)
            .filter(user_id=document.owner_id)
            .order_by("-level", "skill__name")
            .values_list("skill__name", flat=True)
        )
        if not names:
            continue

        children = WikiSection.objects.using(db).filter(parent=parent)
        # 제목 중복 검사용. 같은 제목이 여러 개일 수 있어 개수는 따로 센다
        existing = {heading.casefold() for heading in children.values_list("heading", flat=True)}
        room = SUBSECTION_LIMIT - children.count()
        last_order = children.aggregate(last=Max("sort_order"))["last"]
        next_order = 0 if last_order is None else last_order + 1

        for name in names:
            if room <= 0:
                break
            if name.casefold() in existing:
                continue
            existing.add(name.casefold())
            room -= 1
            section = WikiSection.objects.using(db).create(
                document=document,
                parent=parent,
                heading=name,
                sort_order=next_order,
                edit_scope=parent.edit_scope,
                last_edited_by_id=document.owner_id,
            )
            WikiRevision.objects.using(db).create(
                section=section,
                document=document,
                version=section.version,
                heading=section.heading,
                body=section.body,
                editor_id=document.owner_id,
                summary=SUMMARY,
            )
            next_order += 1


class Migration(migrations.Migration):
    dependencies = [
        ("wiki", "0002_backfill_personal_wikis"),
        ("profiles", "0002_seed_job_roles"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
