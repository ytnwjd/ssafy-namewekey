"""비밀번호 규칙."""

import re

from django.core.exceptions import ValidationError

# Django 기본 문구를 서비스 말투로 바꾼다
PASSWORD_MESSAGES = {
    "password_too_short": "비밀번호는 8자 이상이어야 해요.",
    "password_too_similar": "이메일과 비슷한 비밀번호는 쓸 수 없어요.",
    "password_too_common": "너무 흔한 비밀번호예요. 다른 비밀번호를 입력해 주세요.",
}


class LetterAndNumberValidator:
    """영문과 숫자를 모두 포함해야 한다. AUTH_PASSWORD_VALIDATORS에 등록한다."""

    message = "비밀번호는 영문과 숫자를 모두 포함해야 해요."

    def validate(self, password, user=None):
        """조건에 맞지 않으면 ValidationError를 낸다."""
        if not (re.search("[A-Za-z]", password) and re.search("[0-9]", password)):
            raise ValidationError(self.message, code="password_no_letter_or_number")

    def get_help_text(self):
        """Django admin에 보여 줄 안내."""
        return self.message


def password_error_messages(error):
    """validate_password의 오류를 화면에 보여 줄 문구 목록으로 바꾼다."""
    return [
        PASSWORD_MESSAGES.get(item.code, item.messages[0])
        for item in error.error_list
        # 숫자만 있는 경우는 영문 · 숫자 조합 문구와 겹친다
        if item.code != "password_entirely_numeric"
    ]
