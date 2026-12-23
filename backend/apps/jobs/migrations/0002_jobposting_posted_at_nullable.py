from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="jobposting",
            name="career_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("new", "신입"),
                    ("experienced", "경력"),
                    ("any", "무관"),
                ],
                max_length=20,
                null=True,
                verbose_name="경력 구분",
            ),
        ),
        migrations.AlterField(
            model_name="jobposting",
            name="posted_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="공고 등록 시각",
            ),
        ),
    ]
