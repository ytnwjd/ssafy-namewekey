"""사용자 매니저"""

from django.contrib.auth.base_user import BaseUserManager
from django.utils import timezone


class UserManager(BaseUserManager):
    """이메일로 로그인하는 사용자 매니저."""

    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        """대소문자만 다른 이메일이 따로 가입되지 않게 전체를 소문자로 바꾼다."""
        return (email or "").strip().lower()

    def get_by_natural_key(self, username):
        """로그인할 때 입력한 이메일도 같은 규칙으로 바꿔서 찾는다."""
        return super().get_by_natural_key(self.normalize_email(username))

    async def aget_by_natural_key(self, username):
        """get_by_natural_key의 비동기 버전."""
        return await super().aget_by_natural_key(self.normalize_email(username))

    def create_user(self, email, password=None, **extra_fields):
        """사용자를 만든다. 약관 동의 시각(terms_agreed_at)은 호출하는 쪽에서 넘긴다."""
        email = self.normalize_email(email)
        if not email:
            raise ValueError("이메일은 필수입니다.")
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """루트 관리자를 만든다. 반이 없고 바로 승인된 상태다."""
        extra_fields.setdefault("terms_agreed_at", timezone.now())
        extra_fields.update(
            is_staff=True,
            is_superuser=True,
            role=self.model.Role.ROOT,
            status=self.model.Status.APPROVED,
            classroom=None,
        )
        return self.create_user(email, password, **extra_fields)
