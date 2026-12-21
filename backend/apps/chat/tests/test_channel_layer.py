"""운영 채널 레이어(Redis) 설정 테스트.

테스트는 메모리 채널 레이어(dev 설정)로 돌아서, 운영의 Redis 설정은 따로 확인한다.
메시지 없는 채팅 연결이 Redis 읽기 시간 제한(redis-py 8 기본 5초)에 걸려
5초마다 죽던 문제의 회귀 테스트.
"""

import asyncio
import os

import pytest
from channels_redis.core import RedisChannelLayer

from config.settings import base

# 실제 Redis로 확인할 때만 준다. 예: CHAT_TEST_REDIS_URL=redis://localhost:6379/15
TEST_REDIS_URL = os.environ.get("CHAT_TEST_REDIS_URL")


def production_hosts(address=None):
    hosts = base.CHANNEL_LAYERS["default"]["CONFIG"]["hosts"]
    hosts = [{"address": host} if isinstance(host, str) else host for host in hosts]
    return [{**host, "address": address or host["address"]} for host in hosts]


def test_redis_read_timeout_is_longer_than_the_channel_layer_wait():
    [host] = production_hosts()

    assert host["address"] == base.REDIS_URL
    assert host.get("socket_timeout", 0) > RedisChannelLayer.brpop_timeout


@pytest.mark.skipif(
    not TEST_REDIS_URL, reason="CHAT_TEST_REDIS_URL이 없으면 실제 Redis 확인은 건너뛴다"
)
def test_idle_receive_does_not_time_out_on_redis():
    async def wait_idle():
        layer = RedisChannelLayer(hosts=production_hosts(TEST_REDIS_URL))
        channel = await layer.new_channel()
        try:
            # 채널 레이어가 기다리는 시간(5초)을 넘겨도 Redis 오류 없이 계속 기다려야 한다
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(layer.receive(channel), RedisChannelLayer.brpop_timeout + 2)
        finally:
            await layer.flush()

    asyncio.run(wait_idle())
