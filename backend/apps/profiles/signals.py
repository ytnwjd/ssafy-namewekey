"""계정이 지워지면 프로필 사진 파일도 지운다."""

from django.db.models.signals import pre_delete
from django.dispatch import receiver

from apps.accounts.models import User
from apps.profiles.images import delete_profile_image_on_commit


@receiver(pre_delete, sender=User, dispatch_uid="profiles.delete_profile_image")
def delete_image_of_deleted_user(sender, instance, **kwargs):
    """ORM 삭제(관리자 화면 · queryset.delete 포함)가 커밋되면 사진 파일을 지운다.

    삭제 트랜잭션 안에서 행을 잠그고 경로를 다시 읽는다. instance는 미리 읽어 둔 값이라
    그 사이 사진을 바꾼 요청이 있으면 옛 경로일 수 있다. 잠근 뒤 들어온 사진 변경은
    사용자가 없어 실패하고, 그 새 파일은 replace_profile_image가 지운다.
    삭제가 롤백되면 on_commit이 돌지 않아 파일은 그대로 남는다.
    """
    path = (
        User.objects.select_for_update()
        .filter(pk=instance.pk)
        .values_list("profile_image", flat=True)
        .first()
    )
    delete_profile_image_on_commit(instance.profile_image if path is None else path)
