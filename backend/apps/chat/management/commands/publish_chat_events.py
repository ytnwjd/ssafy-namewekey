"""chat_outbox에 쌓인 채팅 이벤트를 Kafka(chat.events)로 보낸다.

- 기본은 계속 돈다: 보낼 것이 없으면 --interval초 쉬고 다시 본다. --once는 한 번만 비우고 끝낸다.
- 여러 개를 띄워도 같은 이벤트를 나눠 갖지 않는다 (apps.chat.publisher 참고).
- KAFKA_BOOTSTRAP_SERVERS가 비어 있으면 돌지 않는다.

CLI:
  KAFKA_BOOTSTRAP_SERVERS=localhost:9092 python manage.py publish_chat_events [--once]
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.chat.publisher import BATCH_SIZE, ensure_topics, make_producer, publish_batch
from apps.chat.services import CHAT_TOPIC


class Command(BaseCommand):
    help = "chat_outbox 이벤트를 Kafka로 보냅니다."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="보낼 것을 다 보내면 끝낸다")
        parser.add_argument("--interval", type=float, default=1.0, help="보낼 것이 없을 때 쉬는 초")
        parser.add_argument("--batch", type=int, default=BATCH_SIZE)

    def handle(self, *args, **options):
        servers = settings.KAFKA_BOOTSTRAP_SERVERS
        if not servers:
            raise CommandError("KAFKA_BOOTSTRAP_SERVERS가 비어 있어요.")
        ensure_topics(servers, [CHAT_TOPIC])
        producer = make_producer(servers)
        total_sent = total_failed = 0
        try:
            while True:
                sent, failed = publish_batch(producer, batch_size=options["batch"])
                total_sent += sent
                total_failed += failed
                if sent or failed:
                    self.stdout.write(f"보냄 {sent}건, 실패 {failed}건")
                if sent + failed < options["batch"]:
                    if options["once"]:
                        break
                    time.sleep(options["interval"])
        except KeyboardInterrupt:
            pass
        finally:
            producer.flush(5)
        self.stdout.write(f"끝: 보냄 {total_sent}건, 실패 {total_failed}건")
