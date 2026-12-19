"""로그인 실패 제한. 같은 이메일로 5회 연속 실패하면 10분 동안 막는다."""

import hashlib
import math

from django.core.cache import cache
from django.utils import timezone

from apps.accounts.models import User
from apps.common.exceptions import BusinessError

MAX_FAILURES = 5
LOCK_SECONDS = 10 * 60
# 마지막 시도 이후 이 시간이 지나면 연속 실패로 세지 않는다
COUNT_SECONDS = 24 * 60 * 60


class LoginLocked(BusinessError):
    """연속 실패로 로그인이 잠겼다."""

    def __init__(self, retry_after):
        """남은 시간(초)을 문구와 details에 담는다."""
        minutes = math.ceil(retry_after / 60)
        super().__init__(
            "TOO_MANY_REQUESTS",
            f"로그인에 {MAX_FAILURES}번 실패했어요. {minutes}분 후 다시 시도해 주세요.",
            429,
            {"retry_after": retry_after},
        )


def _keys(email):
    """횟수와 잠금 해제 시각을 저장할 캐시 키. 이메일 원문은 캐시에 남기지 않는다."""
    digest = hashlib.sha256(User.objects.normalize_email(email).encode()).hexdigest()
    return f"login:count:{digest}", f"login:until:{digest}"


def start_attempt(email):
    """시도 1회를 먼저 센다. 이미 잠겼으면 LoginLocked, 아니면 이번이 몇 번째인지 돌려준다.

    비밀번호를 확인한 뒤에 세면 동시에 보낸 요청이 모두 제한을 통과하므로 먼저 센다.
    """
    count_key, until_key = _keys(email)
    cache.add(count_key, 0, COUNT_SECONDS)
    try:
        count = cache.incr(count_key)
    except ValueError:  # add와 incr 사이에 만료됨
        cache.set(count_key, 1, COUNT_SECONDS)
        count = 1

    if count > MAX_FAILURES:
        # 막힌 동안의 시도로 잠금 시간이 늘어나지 않게 만료 시각은 그대로 둔다
        until = cache.get(until_key)
        remaining = math.ceil(until - timezone.now().timestamp()) if until else LOCK_SECONDS
        raise LoginLocked(max(remaining, 1))

    if count == MAX_FAILURES:
        cache.touch(count_key, LOCK_SECONDS)
        cache.set(until_key, timezone.now().timestamp() + LOCK_SECONDS, LOCK_SECONDS)
    else:
        cache.touch(count_key, COUNT_SECONDS)
    return count


def clear_attempts(email):
    """로그인에 성공하면 처음부터 다시 센다."""
    cache.delete_many(_keys(email))
