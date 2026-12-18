# 백엔드 이미지. daphne(ASGI)로 HTTP와 WebSocket(채팅)을 같이 받는다.
# migrate · sync_skills · sync_companies · collectstatic은 compose의 backend-init이 실행한다.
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

# 공통 사전 파일은 스킬 로더 · 스킬 YAML · 기업 시드 YAML(기업 목록 · 위키 기본 내용)만 이미지에 포함한다.
# 현재 data는 __init__.py가 없는 네임스페이스 패키지로 불러온다.
# 로더가 data.common의 다른 모듈에 의존하게 되면 COPY 범위와 이미지 검증 조건을 함께 갱신한다.
COPY data/common/skill_dictionary.py ./data/common/
COPY data/config/skills.yaml ./data/config/
COPY data/config/companies.yaml data/config/company_wiki.yaml ./data/config/

# root가 아닌 사용자로 실행한다. 볼륨을 붙일 폴더는 미리 만들어 소유자를 맞춘다
RUN useradd --create-home --uid 1000 app \
    && mkdir -p media staticfiles \
    && chown -R app:app media staticfiles
USER app

EXPOSE 8000

# 이 이미지를 빌드한 커밋. deploy.sh · restore-db.sh가 서비스 중인 버전을 확인하고 롤백 기준으로 쓴다
# 맨 끝에 두어 커밋이 바뀌어도 위 레이어(패키지 설치 등) 캐시는 그대로 쓴다
ARG GIT_SHA=unknown
LABEL org.wekey.commit=$GIT_SHA

# daphne 액세스 로그는 쿼리까지 남겨 WebSocket 토큰(?token=)이 찍힐 수 있어 끈다 (/dev/null).
# 접속 기록은 쿼리를 뺀 nginx 액세스 로그로 본다. Django 앱 로그 · 오류 로그는 그대로 나온다
CMD ["daphne", "--bind", "0.0.0.0", "--port", "8000", "--proxy-headers", "--access-log", "/dev/null", \
     "config.asgi:application"]
