"""이미 승인된 사용자에게 개인 위키를 만들어 준다.

위키 모델보다 먼저 승인된 사용자가 있어서다. 새 승인은 승인 API가 만든다.
apps.wiki.services를 가져오지 않고 그 시점 기본 섹션을 여기에 복사해 둔다.
나중에 기본 섹션이 바뀌어도 이 마이그레이션 결과는 바뀌지 않게 하려는 것이다.
되돌려도 만든 위키는 지우지 않는다.
"""

from django.db import migrations

PERSONAL_SECTIONS = (
    ("profile", "프로필", "class"),
    ("job_status", "취준 현황", "owner"),
    ("quotes", "어록", "class"),
    ("tmi", "TMI", "class"),
)


def backfill(apps, schema_editor):
    """반이 있는 승인 사용자 중 개인 위키가 없는 사람에게 만든다."""
    db = schema_editor.connection.alias
    User = apps.get_model("accounts", "User")
    WikiDocument = apps.get_model("wiki", "WikiDocument")
    WikiSection = apps.get_model("wiki", "WikiSection")
    WikiRevision = apps.get_model("wiki", "WikiRevision")

    users = User.objects.using(db).filter(
        status="approved", classroom__isnull=False, wiki_documents__isnull=True
    )

    for user in users.order_by("id"):
        document = WikiDocument.objects.using(db).create(
            doc_type="personal", title=user.name, owner=user, classroom_id=user.classroom_id
        )

        for sort_order, (template_key, heading, edit_scope) in enumerate(PERSONAL_SECTIONS):
            section = WikiSection.objects.using(db).create(
                document=document,
                template_key=template_key,
                heading=heading,
                sort_order=sort_order,
                edit_scope=edit_scope,
                last_edited_by=user,
            )
            WikiRevision.objects.using(db).create(
                section=section,
                document=document,
                version=1,
                heading=heading,
                body="",
                editor=user,
                summary="개인 위키 생성",
            )


class Migration(migrations.Migration):
    dependencies = [("wiki", "0001_initial")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
