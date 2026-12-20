"""1인 하루 호출 한도.

한도 검사와 기록을 한 번에 하려고, LLM을 부르기 전에 pending 기록을 먼저 만들어 자리를 잡는다.
응답을 받으면 success · failed · timeout으로 바꾼다. 실패한 호출은 한도에 세지 않는다.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.llm.models import LlmUsageLog

# 서버가 응답 도중 죽어 pending으로 남은 기록은 이 시간이 지나면 세지 않는다
PENDING_EXPIRES = timedelta(minutes=10)


def today_start():
    """오늘 0시 (서버 시간대 Asia/Seoul)."""
    return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)


def used_today(user, feature):
    """오늘 쓴 횟수. 성공한 호출과 아직 응답을 기다리는 호출만 센다."""
    now = timezone.now()
    logs = LlmUsageLog.objects.filter(user=user, feature=feature, created_at__gte=today_start())
    return (
        logs.filter(status=LlmUsageLog.Status.SUCCESS).count()
        + logs.filter(
            status=LlmUsageLog.Status.PENDING, created_at__gte=now - PENDING_EXPIRES
        ).count()
    )


def reserve(user, feature, model, limit):
    """한도가 남았으면 pending 기록을 만들어 돌려주고, 없으면 None.

    같은 사용자의 동시 요청이 한도를 넘지 않게 사용자 행을 잠근다.
    """
    with transaction.atomic():
        get_user_model().objects.select_for_update().filter(pk=user.pk).first()
        if used_today(user, feature) >= limit:
            return None
        return LlmUsageLog.objects.create(
            user=user, feature=feature, model=model, status=LlmUsageLog.Status.PENDING
        )


def finish(
    log, status, *, model=None, prompt_tokens=0, completion_tokens=0, latency_ms=0, error_code=""
):
    """pending 기록을 결과로 바꾼다."""
    log.status = status
    log.model = model or log.model
    log.prompt_tokens = prompt_tokens
    log.completion_tokens = completion_tokens
    log.latency_ms = latency_ms
    log.error_code = error_code[:50]
    log.save(
        update_fields=[
            "status",
            "model",
            "prompt_tokens",
            "completion_tokens",
            "latency_ms",
            "error_code",
        ]
    )
