"""이미 이름이 바뀐 사용자의 개인 위키 제목을 지금 이름으로 맞춘다.

개인 위키 제목은 만들 때의 이름으로 저장돼, 그 뒤 관리자 화면에서 바꾼 이름이 반영되지 않았다.
앞으로는 signals.py가 이름이 바뀔 때 맞춘다. 되돌려도 제목은 그대로 둔다.
"""

from django.db import migrations
from django.db.models import F


def sync_titles(apps, schema_editor):
    db = schema_editor.connection.alias
    WikiDocument = apps.get_model("wiki", "WikiDocument")

    documents = (
        WikiDocument.objects.using(db)
        .filter(doc_type="personal", owner__isnull=False)
        .exclude(title=F("owner__name"))
        .select_related("owner")
    )
    for document in documents:
        document.title = document.owner.name
        document.save(update_fields=["title"])


class Migration(migrations.Migration):
    dependencies = [
        ("wiki", "0003_backfill_skill_subsections"),
    ]

    operations = [
        migrations.RunPython(sync_titles, migrations.RunPython.noop),
    ]
