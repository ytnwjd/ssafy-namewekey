"""초기 직군 시드. 되돌려도 직군 데이터는 보존한다."""

from django.db import migrations

JOB_ROLES = (
    ("backend", "백엔드", 1),
    ("frontend", "프론트엔드", 2),
    ("mobile", "모바일", 3),
    ("data", "데이터", 4),
    ("ai", "AI", 5),
    ("devops", "DevOps", 6),
)


def seed_job_roles(apps, schema_editor):
    job_roles = apps.get_model("profiles", "JobRole").objects.using(schema_editor.connection.alias)
    for slug, name, sort_order in JOB_ROLES:
        job_roles.get_or_create(
            slug=slug,
            defaults={"name": name, "sort_order": sort_order, "saramin_codes": []},
        )


class Migration(migrations.Migration):
    dependencies = [("profiles", "0001_initial")]

    operations = [migrations.RunPython(seed_job_roles, migrations.RunPython.noop)]
