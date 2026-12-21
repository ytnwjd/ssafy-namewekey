"""개인 위키 제목을 주인 이름과 맞춘다.

개인 위키 제목은 만들 때 주인 이름으로 저장된다. 이름은 관리자 화면 등에서 바뀔 수 있어서,
사용자가 저장될 때 제목이 다르면 새 이름으로 바꾼다.
"""

from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.accounts.models import User
from apps.wiki.models import WikiDocument


@receiver(post_save, sender=User, dispatch_uid="wiki.sync_personal_wiki_title")
def sync_personal_wiki_title(sender, instance, created, update_fields=None, **kwargs):
    """이름이 바뀌었을 수 있으면 개인 위키 제목을 맞춘다. 새 사용자는 아직 위키가 없다."""
    if created:
        return
    # 로그인 시각처럼 이름과 상관없는 저장은 건너뛴다
    if update_fields is not None and "name" not in update_fields:
        return
    WikiDocument.objects.filter(owner=instance, doc_type=WikiDocument.DocType.PERSONAL).exclude(
        title=instance.name
    ).update(title=instance.name)
