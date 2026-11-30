"""초기 반 시드 (16기 대전 5반). 되돌려도 반은 지우지 않는다."""

from django.db import migrations


def seed(apps, schema_editor):
    """초기 반이 없으면 만든다."""
    Classroom = apps.get_model("accounts", "Classroom")
    Classroom.objects.using(schema_editor.connection.alias).get_or_create(
        cohort=16,
        region="대전",
        class_number=5,
        defaults={"name": "16기 대전 5반"},
    )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
