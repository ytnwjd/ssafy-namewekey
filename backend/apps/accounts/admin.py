"""Django admin 등록."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm

from apps.accounts.models import Classroom, User


class UserCreationForm(AdminUserCreationForm):
    """username 대신 email을 쓰는 사용자 추가 폼."""

    class Meta:
        model = User
        fields = ("email",)

    def clean_email(self):
        """대소문자만 다른 이메일도 중복 검사에 걸리게 미리 소문자로 바꾼다."""
        return User.objects.normalize_email(self.cleaned_data["email"])


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    """반 관리."""

    list_display = ("name", "cohort", "region", "class_number", "is_active")
    list_filter = ("is_active", "cohort", "region")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """사용자 관리."""

    add_form = UserCreationForm
    list_display = ("email", "name", "classroom", "role", "status", "is_active")
    list_filter = ("status", "role", "classroom", "is_active")
    search_fields = ("email", "name")
    ordering = ("-created_at",)
    list_select_related = ("classroom",)
    raw_id_fields = ("reviewed_by",)
    readonly_fields = ("last_login", "created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("반 · 권한", {"fields": ("name", "classroom", "role", "is_active", "is_staff")}),
        ("가입", {"fields": ("status", "rejected_reason", "reviewed_at", "reviewed_by")}),
        ("프로필", {"fields": ("headline", "profile_image", "github_url")}),
        ("동의", {"fields": ("terms_agreed_at", "is_demo_consented")}),
        ("Django 권한", {"fields": ("is_superuser", "groups", "user_permissions")}),
        ("기록", {"fields": ("last_login", "created_at", "updated_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "fields": (
                    "email",
                    "usable_password",
                    "password1",
                    "password2",
                    "name",
                    "classroom",
                    "role",
                    "status",
                    "terms_agreed_at",
                )
            },
        ),
    )
