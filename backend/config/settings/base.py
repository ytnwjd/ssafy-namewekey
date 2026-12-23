"""개발 · 운영 공통 설정."""

from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
# OS 환경 변수가 이미 있으면 .env 값으로 덮어쓰지 않는다
environ.Env.read_env(BASE_DIR / ".env")

INSTALLED_APPS = [
    "daphne",  # runserver를 ASGI로 바꾸므로 staticfiles보다 앞에 둔다
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "apps.common",
    "apps.accounts",
    "apps.wiki",
    "apps.chat",
    "apps.posts",
    "apps.search",
    "apps.feedback",
    "apps.adminpanel",
    "apps.profiles",
    "apps.jobs",
    "apps.cover_letters",
    "apps.trends",
    "apps.companies",
    "apps.notifications",
    "apps.main",
    "apps.llm",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# 서비스 DB. 뉴스 DB(data/postgres)와 따로 두고 스키마는 Django 마이그레이션이 관리한다
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": env("POSTGRES_HOST", default="localhost"),
        "PORT": env("POSTGRES_PORT", default="5432"),
        "NAME": env("POSTGRES_DB", default="wekey"),
        "USER": env("POSTGRES_USER", default="wekey"),
        "PASSWORD": env("POSTGRES_PASSWORD", default=""),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# 뉴스 DB(data/postgres). sync_company_news가 기사를 서비스 DB(company_news)로 복사할 때만 쓴다.
# 비워 두면 명령이 바로 멈추고, 서비스는 이미 복사한 기사만 보여 준다
NEWS_POSTGRES = {
    "host": env("NEWS_POSTGRES_HOST", default=""),
    "port": env("NEWS_POSTGRES_PORT", default="5432"),
    "dbname": env("NEWS_POSTGRES_DB", default=""),
    "user": env("NEWS_POSTGRES_USER", default=""),
    "password": env("NEWS_POSTGRES_PASSWORD", default=""),
}

REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/0")

# 채팅 이벤트(chat_outbox)를 보낼 Kafka. 비어 있으면 publish_chat_events가 돌지 않는다
KAFKA_BOOTSTRAP_SERVERS = env("KAFKA_BOOTSTRAP_SERVERS", default="")

# LLM (SSAFY GMS, OpenAI 호환). 키가 없으면 AI 기능은 502 LLM_UNAVAILABLE
GMS_API_KEY = env("GMS_API_KEY", default="")
# 빈 값으로 남겨 둔 .env 줄도 기본값을 쓰게 or로 받는다
GMS_BASE_URL = env("GMS_BASE_URL", default="") or "https://gms.ssafy.io/gmsapi/api.openai.com/v1"
GMS_CHAT_MODEL = env("GMS_CHAT_MODEL", default="") or "gpt-6-luna"
# nginx가 API 응답을 60초까지 기다리므로 그보다 짧게
GMS_TIMEOUT = int(env("GMS_TIMEOUT", default="") or 50)

# 통합 검색 (Elasticsearch).
# 주소가 비어 있으면 검색 API는 503 SEARCH_UNAVAILABLE, 색인 동기화는 건너뛴다
ELASTICSEARCH_URL = env("ELASTICSEARCH_URL", default="")
# 인덱스 별칭 앞에 붙인다 ({prefix}-wiki · {prefix}-posts · {prefix}-jobs)
SEARCH_INDEX_PREFIX = env("SEARCH_INDEX_PREFIX", default="") or "wekey"
# 검색 요청이 nginx 60초에 걸리지 않게 짧게
ELASTICSEARCH_TIMEOUT = int(env("ELASTICSEARCH_TIMEOUT", default="") or 5)

# 채널 레이어는 Redis에 메시지를 최대 5초(BZPOPMIN, brpop_timeout) 기다려 달라고 한다.
# redis-py 8부터 읽기 시간 제한 기본값이 5초라,
# 메시지 없는 채팅 연결이 5초마다 TimeoutError로 죽었다.
# 기다리는 시간보다 넉넉하게 준다 (Redis가 정말 멈추면 10초 뒤 오류)
CHANNEL_LAYER_SOCKET_TIMEOUT = 10

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [{"address": REDIS_URL, "socket_timeout": CHANNEL_LAYER_SOCKET_TIMEOUT}]
        },
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
] + [{"NAME": "apps.accounts.validators.LetterAndNumberValidator"}]

# 저장은 UTC, API 응답은 +09:00
LANGUAGE_CODE = "ko-kr"
TIME_ZONE = "Asia/Seoul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["apps.common.permissions.IsApproved"],
    # DRF 기본값에서 JSON만 우리 것으로 바꿨다 (지나치게 깊은 JSON을 400으로 거절)
    "DEFAULT_PARSER_CLASSES": [
        "apps.common.parsers.JSONParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "DEFAULT_RENDERER_CLASSES": ["apps.common.renderers.EnvelopeJSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.PageNumberPagination",
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # ScopedRateThrottle을 쓰는 view만 적용된다
    "DEFAULT_THROTTLE_RATES": {"feedback": "10/hour"},
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
}

# 개발은 http라 끈다. 운영에서 켠다
REFRESH_COOKIE_SECURE = False

SPECTACULAR_SETTINGS = {
    "TITLE": "남의 WeKey API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v1",  # 다음 경로(auth, wiki 등)를 태그로 쓴다
    # 필드 이름이 같은 선택지(status 등)는 모델별 이름을 붙인다
    "ENUM_NAME_OVERRIDES": {
        "UserStatusEnum": [("pending", "승인 대기"), ("approved", "승인"), ("rejected", "거절")],
        "FeedbackStatusEnum": [("new", "새로 옴"), ("checked", "확인함"), ("done", "반영함")],
        # 반장 지정 요청은 root를 빼서 사용자 role과 따로 이름을 정한다
        "UserRoleEnum": [("member", "일반"), ("leader", "반장"), ("root", "루트 관리자")],
        "ClassMemberRoleEnum": [("leader", "반장"), ("member", "일반")],
        # 스킬 category와 겹치지 않게 미리 이름을 정한다
        "FeedbackCategoryEnum": [("bug", "버그"), ("inconvenience", "불편"), ("idea", "제안")],
        # 위키 섹션 편집 권한: 조회는 세 가지, 개인 위키 주인이 바꿀 때는 두 가지
        "WikiEditScopeEnum": "apps.wiki.models.WikiSection.EditScope",
        "WikiEditScopeChangeEnum": [("owner", "주인만"), ("class", "같은 반 누구나")],
        "PostStatusEnum": [("draft", "임시 저장"), ("published", "게시")],
        "PostCategoryEnum": [
            ("coding_test", "코테"),
            ("interview", "면접"),
            ("cover_letter", "자소서"),
            ("tech", "기술"),
            ("etc", "기타"),
        ],
    },
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "apps.common.schema.wrap_responses",
    ],
}

# 시연 · 발표 마스킹: 켜면 시연 활용에 동의하지 않은 사용자의 이름 · 사진을 응답에서 가린다
# (apps/accounts/masking.py). 시연 때만 서버 .env에 DEMO_MASKING=true를 넣고 backend를 다시 띄운다
DEMO_MASKING = env.bool("DEMO_MASKING", default=False)
