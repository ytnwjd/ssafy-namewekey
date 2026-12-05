# 백엔드 이미지. daphne(ASGI)로 HTTP와 WebSocket(채팅)을 같이 받는다.
# migrate · sync_skills · collectstatic은 compose의 backend-init이 실행한다.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod

WORKDIR /app

# 패키지가 바뀔 때만 다시 설치하도록 코드보다 먼저 복사한다
COPY backend/requirements.txt .
RUN pip install -r requirements.txt

COPY backend/ ./
COPY data/common/skill_dictionary.py ./data/common/
COPY data/config/skills.yaml ./data/config/

# root가 아닌 사용자로 실행한다. 볼륨을 붙일 폴더는 미리 만들어 소유자를 맞춘다
RUN useradd --create-home --uid 1000 app \
    && mkdir -p media staticfiles \
    && chown -R app:app media staticfiles
USER app

EXPOSE 8000

CMD ["daphne", "--bind", "0.0.0.0", "--port", "8000", "--proxy-headers", "config.asgi:application"]
