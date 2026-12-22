#!/usr/bin/env sh
# Kafka 토픽 생성 (담당: 유수정)
#
# docker-compose-kafka.yml의 kafka-init 컨테이너 안에서 실행된다.
#   - news.raw : 기업 뉴스
#   - news.dlq : 파싱·구조 오류 메시지
# 파티션 1, 복제 1. 이미 있으면 건너뛴다 (여러 번 실행해도 결과가 같다).
#
# 다시 실행:
#   docker compose -f docker-compose-kafka.yml run --rm kafka-init
set -eu

BOOTSTRAP="${KAFKA_BOOTSTRAP:-kafka:29092}"
TOPICS="${KAFKA_TOPIC_NEWS:-news.raw} ${KAFKA_TOPIC_DLQ:-news.dlq}"
# confluentinc/cp-kafka 이미지에서는 PATH의 kafka-topics, 공식 배포판에서는 kafka-topics.sh
KAFKA_TOPICS="$(command -v kafka-topics || command -v kafka-topics.sh)"

for topic in $TOPICS; do
  "$KAFKA_TOPICS" --bootstrap-server "$BOOTSTRAP" --create --if-not-exists \
    --topic "$topic" --partitions 1 --replication-factor 1
done


# Bluesky raw: 3 partitions, DLQ: 1 partition
"$KAFKA_TOPICS" --bootstrap-server "$BOOTSTRAP" --create --if-not-exists --topic "${KAFKA_TOPIC_BLUESKY:-bluesky.raw}" --partitions 3 --replication-factor 1

"$KAFKA_TOPICS" --bootstrap-server "$BOOTSTRAP" --create --if-not-exists --topic "${KAFKA_TOPIC_BLUESKY_DLQ:-bluesky.dlq}" --partitions 1 --replication-factor 1

echo "topics on $BOOTSTRAP:"
"$KAFKA_TOPICS" --bootstrap-server "$BOOTSTRAP" --list
