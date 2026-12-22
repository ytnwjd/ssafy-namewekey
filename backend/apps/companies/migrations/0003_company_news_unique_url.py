# 뉴스 DB를 다시 만들면 기사 id가 재사용될 수 있어, 기업 뉴스 중복 기준을 원문 주소로 바꾼다.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('companies', '0002_company_news'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='companynews',
            name='uq_company_news_article',
        ),
        migrations.AddConstraint(
            model_name='companynews',
            constraint=models.UniqueConstraint(fields=('company', 'url'), name='uq_company_news_url'),
        ),
    ]
