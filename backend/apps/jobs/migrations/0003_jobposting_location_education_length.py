from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0002_jobposting_posted_at_nullable"),
    ]

    operations = [
        migrations.AlterField(
            model_name="jobposting",
            name="education",
            field=models.CharField(
                blank=True,
                default="",
                max_length=200,
                verbose_name="학력 조건",
            ),
        ),
        migrations.AlterField(
            model_name="jobposting",
            name="location",
            field=models.CharField(
                blank=True,
                default="",
                max_length=100,
                verbose_name="근무 지역",
            ),
        ),
    ]
