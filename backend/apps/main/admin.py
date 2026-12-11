"""메인 화면 admin."""

from django.contrib import admin

from apps.main.models import Notice


@admin.register(Notice)
class NoticeAdmin(admin.ModelAdmin):
    """공지."""

    list_display = ["id", "title", "classroom", "is_pinned", "is_active", "created_at"]
    list_filter = ["is_active", "is_pinned", "classroom"]
    search_fields = ["title"]
    raw_id_fields = ["author"]
