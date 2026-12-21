"""자료 공유 admin. 신고 처리 화면이 생기기 전까지 숨김 · 삭제를 여기서 한다."""

from django.contrib import admin
from django.utils import timezone

from apps.posts.models import Post
from apps.search.indexing import schedule

# admin에서 바꿀 수 있는 필드. 나머지는 작성자가 API로 고치는 내용이라 보기만 한다
EDITABLE_FIELDS = ("is_hidden",)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    """자료 공유 글. 숨김만 바꾸고, 저장할 때도 숨김 필드만 쓴다.

    화면을 열어 둔 사이 작성자가 본문을 고쳐도 숨김만 바꿔 저장하면 본문은 그대로 남는다.
    """

    list_display = ["id", "title", "category", "status", "classroom", "author", "is_hidden"]
    list_filter = ["status", "category", "is_hidden", "classroom"]
    search_fields = ["title"]
    actions = ["hide_posts", "unhide_posts"]

    def get_readonly_fields(self, request, obj=None):
        """숨김 말고는 모두 읽기 전용."""
        return [field.name for field in Post._meta.fields if field.name not in EDITABLE_FIELDS]

    def has_add_permission(self, request):
        """글은 화면 · API로만 쓴다."""
        return False

    def save_model(self, request, obj, form, change):
        """바뀐 숨김 필드만 저장한다. 다른 필드는 그사이 바뀐 값을 덮어쓰지 않는다."""
        changed = [name for name in form.changed_data if name in EDITABLE_FIELDS]
        if changed:
            obj.save(update_fields=[*changed, "updated_at"])

    @admin.action(description="선택한 글 숨기기")
    def hide_posts(self, request, queryset):
        """목록에서 여러 글을 한 번에 숨긴다. 숨김 필드만 바꾼다."""
        pks = list(queryset.values_list("pk", flat=True))
        count = queryset.update(is_hidden=True, updated_at=timezone.now())
        self._reindex(pks)
        self.message_user(request, f"{count}개 글을 숨겼어요.")

    @admin.action(description="선택한 글 숨김 해제")
    def unhide_posts(self, request, queryset):
        """숨긴 글을 다시 보이게 한다."""
        pks = list(queryset.values_list("pk", flat=True))
        count = queryset.update(is_hidden=False, updated_at=timezone.now())
        self._reindex(pks)
        self.message_user(request, f"{count}개 글의 숨김을 풀었어요.")

    @staticmethod
    def _reindex(pks):
        """queryset.update는 시그널이 없어 검색 색인에 직접 알린다."""
        for pk in pks:
            schedule("posts", pk)
