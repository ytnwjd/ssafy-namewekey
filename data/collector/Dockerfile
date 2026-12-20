# 운영용 뉴스 수집기: main.py가 수집원마다 수집 → 뉴스 DB 저장을 주기적으로 반복한다
# 빌드 컨텍스트는 data/ (루트 docker-compose.yml의 news-collector가 쓴다)
# Kafka · Flink 경로는 쓰지 않는다. 수집 → DB 저장(main.py)만 담는다
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# main.py가 쓰는 패키지만 설치한다 (confluent-kafka · reportlab 등 배치 · 스트림용은 뺀다)
RUN pip install --no-cache-dir requests feedparser "psycopg[binary]" python-dotenv PyYAML

COPY main.py ./
COPY common/ ./common/
COPY collector/ ./collector/
COPY storage/ ./storage/
# 저장할 때 분류 · 키워드를 붙이는 규칙 기반 가공 (Flink 없이 쓰는 순수 함수만)
COPY consumer/__init__.py consumer/enrich.py ./consumer/
COPY config/ ./config/

# root가 아닌 사용자로 실행한다. 파일 로그(logs/collector.log)를 쓸 폴더만 쓰기 권한을 준다
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/logs \
    && chown app:app /app/logs
USER app

CMD ["python", "main.py"]
