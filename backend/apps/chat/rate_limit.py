"""채팅 도배 제한. 사용자마다 짧은 시간에 보낼 수 있는 횟수를 정한다.

교실에서는 여러 명이 같은 IP를 써서 IP가 아니라 사용자로 센다. 방 · 창을 나눠 보내도 합쳐서 센다.
"""

import time

from django.core.cache import cache

from apps.common.exceptions import BusinessError

WINDOW_SECONDS = 10
MAX_PER_WINDOW = 10


def check_send_rate(user_id):
    """한 번 보낸 것으로 세고, 한도를 넘었으면 429 CHAT_RATE_LIMITED."""
    # 시간을 10초 칸으로 나눠 칸마다 센다. 지난 칸은 저절로 지워진다
    key = f"chat:rate:{user_id}:{int(time.time() // WINDOW_SECONDS)}"
    cache.add(key, 0, WINDOW_SECONDS * 2)

    if cache.incr(key) > MAX_PER_WINDOW:
        raise BusinessError(
            "CHAT_RATE_LIMITED", "메시지를 너무 빨리 보내고 있어요. 잠시 후 다시 보내 주세요.", 429
        )
