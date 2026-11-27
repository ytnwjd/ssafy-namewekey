"""환경 변수(.env) 로딩.

실제로 그 값이 필요한 지점에서 비어 있으면 그 호출이 실패하고, 호출부가 이를 에러로 처리한다.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """.env에서 읽은 설정 값. 기본값이 있는 항목은 비어 있어도 동작한다."""

    naver_client_id: str | None
    naver_client_secret: str | None
    collect_interval_seconds: int
    log_level: str
    postgres_host: str
    postgres_port: int
    postgres_db: str | None
    postgres_user: str | None
    postgres_password: str | None
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_topic_news: str = "news.raw"
    kafka_topic_dlq: str = "news.dlq"
    gms_api_key: str | None = None
    gms_base_url: str = "https://gms.ssafy.io/gmsapi/api.openai.com/v1"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536
    report_dir: str = "output/reports"
    report_font_path: str | None = None
    gms_chat_model: str = "gpt-6-luna"
    report_commentary: bool = True


def _env_flag(name: str, default: bool) -> bool:
    """on/off 환경 변수. 비어 있으면 default."""
    value = (os.getenv(name) or "").strip().lower()
    if not value:
        return default
    return value in {"1", "true", "on", "yes"}


def load_settings(env_path: str | Path | None = None) -> Settings:
    """.env를 로드해 Settings를 반환한다.

    env_path를 지정하면 그 파일을, 아니면 기본 탐색 경로(.env)를 사용한다.
    이미 설정된 OS 환경 변수는 .env보다 우선한다(override=False).
    """
    load_dotenv(dotenv_path=env_path, override=False)

    return Settings(
        naver_client_id=os.getenv("NAVER_CLIENT_ID") or None,
        naver_client_secret=os.getenv("NAVER_CLIENT_SECRET") or None,
        collect_interval_seconds=int(os.getenv("COLLECT_INTERVAL_SECONDS", "600")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
        postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
        postgres_db=os.getenv("POSTGRES_DB") or None,
        postgres_user=os.getenv("POSTGRES_USER") or None,
        postgres_password=os.getenv("POSTGRES_PASSWORD") or None,
        kafka_bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS") or "localhost:9092",
        kafka_topic_news=os.getenv("KAFKA_TOPIC_NEWS") or "news.raw",
        kafka_topic_dlq=os.getenv("KAFKA_TOPIC_DLQ") or "news.dlq",
        gms_api_key=os.getenv("GMS_API_KEY") or None,
        gms_base_url=os.getenv("GMS_BASE_URL") or "https://gms.ssafy.io/gmsapi/api.openai.com/v1",
        embedding_model=os.getenv("EMBEDDING_MODEL") or "text-embedding-3-small",
        embedding_dim=int(os.getenv("EMBEDDING_DIM") or "1536"),
        report_dir=os.getenv("REPORT_DIR") or "output/reports",
        report_font_path=os.getenv("REPORT_FONT_PATH") or None,
        gms_chat_model=os.getenv("GMS_CHAT_MODEL") or "gpt-6-luna",
        report_commentary=_env_flag("REPORT_COMMENTARY", True),
    )
