"""위키 · 자료 · 공고 저장 · 삭제를 ES에 반영한다 (커밋 뒤, indexing.schedule).

queryset.update처럼 시그널이 없는 변경은 부르는 쪽에서 schedule을 직접 부르거나,
search-sync의 주기 재색인이 맞춘다. 결과는 검색할 때 DB 권한으로 다시 확인하므로
반영이 늦어도 숨긴 글이 다른 사람에게 보이지는 않는다.
"""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.companies.models import Company
from apps.jobs.models import JobPosting
from apps.posts.models import Post
from apps.search.client import is_enabled
from apps.search.indexing import schedule
from apps.wiki.models import WikiDocument, WikiSection


@receiver([post_save, post_delete], sender=WikiDocument, dispatch_uid="search_wiki_document")
def _wiki_document_changed(sender, instance, **kwargs):
    schedule("wiki", instance.pk)


@receiver([post_save, post_delete], sender=WikiSection, dispatch_uid="search_wiki_section")
def _wiki_section_changed(sender, instance, **kwargs):
    schedule("wiki", instance.document_id)


@receiver(post_save, sender=Company, dispatch_uid="search_company")
def _company_changed(sender, instance, **kwargs):
    # 기업을 숨기거나 되살리면 그 기업 위키가 검색에서 빠지거나 다시 들어간다
    if not is_enabled():
        return
    for pk in WikiDocument.objects.filter(company=instance).values_list("pk", flat=True):
        schedule("wiki", pk)


@receiver([post_save, post_delete], sender=Post, dispatch_uid="search_post")
def _post_changed(sender, instance, **kwargs):
    schedule("posts", instance.pk)


@receiver([post_save, post_delete], sender=JobPosting, dispatch_uid="search_job")
def _job_changed(sender, instance, **kwargs):
    schedule("jobs", instance.pk)
