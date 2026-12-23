from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("jobs", "0003_jobposting_location_education_length")]

    operations = [
        migrations.AddField(
            model_name="jobpostingskill",
            name="alternative_group",
            field=models.PositiveIntegerField("선택 기술 그룹", blank=True, null=True),
        ),
    ]
