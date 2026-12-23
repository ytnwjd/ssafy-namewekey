"""Django admin 등록."""

from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django.core.exceptions import ValidationError

from apps.accounts import login_limit
from apps.accounts.models import Classroom, User


class AdminLoginForm(AdminAuthenticationForm):
    """Django 관리자 로그인. 화면 로그인과 같은 실패 횟수를 함께 센다 (5회 실패하면 10분 잠금)."""

    def clean(self):
        """비밀번호를 확인하기 전에 시도를 먼저 세고, 성공하면 처음부터 다시 센다."""
        email = self.cleaned_data.get("username")
        if not email or not self.cleaned_data.get("password"):
            return super().clean()

        try:
            login_limit.start_attempt(email)
        except login_limit.LoginLocked as error:
            raise ValidationError(error.message, code="locked") from error

        cleaned_data = super().clean()
        login_limit.clear_attempts(email)
        return cleaned_data


admin.site.login_form = AdminLoginForm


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
