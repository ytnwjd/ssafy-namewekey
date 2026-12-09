"""자료 공유 admin. 신고 처리 화면이 생기기 전까지 숨김 · 삭제를 여기서 한다."""

from django.contrib import admin

from apps.posts.models import Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    """자료 공유 글."""

    list_display = ["id", "title", "category", "status", "classroom", "author", "is_hidden"]
    list_filter = ["status", "category", "is_hidden", "classroom"]
    search_fields = ["title"]
    raw_id_fields = ["author", "company"]
