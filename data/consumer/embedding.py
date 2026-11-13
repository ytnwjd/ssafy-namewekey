"""기사 임베딩 생성 (GMS, OpenAI 호환 embeddings API).

Flink에 의존하지 않는 순수 모듈이라 단위 테스트로 확인한다.

    embedding_text(title, summary) -> str
    embed(texts) -> list[list[float]]      # 실패하면 EmbeddingError

- 엔드포인트: POST {GMS_BASE_URL}/embeddings  (기본 https://gms.ssafy.io/gmsapi/api.openai.com/v1)
  인증: Authorization: Bearer {GMS_API_KEY}
- 모델·차원: EMBEDDING_MODEL(text-embedding-3-small), EMBEDDING_DIM(1536)
- 입력은 BATCH_SIZE개씩 나눠 한 번에 요청한다
- 재시도: timeout·연결 오류·429·5xx는 1초·2초 대기 후 최대 3회 시도.
  400·401·403 같은 요청 자체의 오류는 다시 보내도 같으므로 바로 실패
- 실패하면 EmbeddingError. 가짜 벡터나 일부만 채운 결과를 반환하지 않는다
  -> 호출 측(Flink Job)이 embedding_status='failed'로 기록하고 backfill로 재처리
"""

import logging
import time
from dataclasses import dataclass
from typing import Callable

import requests

from common.config import load_settings

logger = logging.getLogger(__name__)

BATCH_SIZE = 64
MAX_ATTEMPTS = 3
TIMEOUT_SECONDS = 20
MAX_INPUT_CHARS = 8000  # 제목+요약은 이보다 훨씬 짧다. 비정상적으로 긴 입력만 자른다
_RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}


class EmbeddingError(RuntimeError):
    """임베딩을 만들지 못했을 때 (설정 누락, API 오류, 응답 형식·차원 불일치)."""


def embedding_text(title: str, summary: str | None) -> str:
    """임베딩 입력 텍스트: 제목 + 요약, 요약이 없으면 제목만."""
    title = (title or "").strip()
    summary = (summary or "").strip()
    return f"{title}\n{summary}" if summary else title


@dataclass
class EmbeddingClient:
    api_key: str | None
    base_url: str
    model: str
    dim: int
    session: requests.Session | None = None
    sleep: Callable[[float], None] = time.sleep

    def embed(self, texts: list[str]) -> list[list[float]]:
        """texts와 같은 순서·개수의 벡터를 반환한다. 하나라도 실패하면 EmbeddingError."""
        if not texts:
            return []
        if not self.api_key:
            raise EmbeddingError("GMS_API_KEY is not set")
        for i, text in enumerate(texts):
            if not isinstance(text, str) or not text.strip():
                raise EmbeddingError(f"texts[{i}] is empty")

        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = [t[:MAX_INPUT_CHARS] for t in texts[start : start + BATCH_SIZE]]
            vectors.extend(self._request_with_retry(batch))
        return vectors

    def _request_with_retry(self, batch: list[str]) -> list[list[float]]:
        last_error = "unknown error"
        for attempt in range(MAX_ATTEMPTS):
            try:
                return self._request(batch)
            except _Retryable as exc:
                last_error = str(exc)
                if attempt < MAX_ATTEMPTS - 1:
                    logger.warning(
                        "embedding request failed (attempt %d/%d), retrying: %s",
                        attempt + 1,
                        MAX_ATTEMPTS,
                        exc,
                    )
                    self.sleep(2**attempt)
        raise EmbeddingError(f"embedding failed after {MAX_ATTEMPTS} attempts: {last_error}")

    def _request(self, batch: list[str]) -> list[list[float]]:
        session = self.session or requests
        try:
            resp = session.post(
                f"{self.base_url.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "input": batch},
                timeout=TIMEOUT_SECONDS,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise _Retryable(f"{type(exc).__name__}: {exc}") from exc

        if resp.status_code in _RETRY_STATUS:
            raise _Retryable(f"HTTP {resp.status_code}: {_short(resp.text)}")
        if resp.status_code != 200:
            raise EmbeddingError(f"HTTP {resp.status_code}: {_short(resp.text)}")

        try:
            data = sorted(resp.json()["data"], key=lambda item: item["index"])
            vectors = [item["embedding"] for item in data]
        except (ValueError, KeyError, TypeError) as exc:
            raise EmbeddingError(f"unexpected response format: {_short(resp.text)}") from exc

        if len(vectors) != len(batch):
            raise EmbeddingError(f"expected {len(batch)} vectors, got {len(vectors)}")
        for vector in vectors:
            if len(vector) != self.dim:
                raise EmbeddingError(f"expected {self.dim}-dim vector, got {len(vector)}")
        return vectors


class _Retryable(Exception):
    pass


def _short(text: str, limit: int = 200) -> str:
    return text if len(text) <= limit else text[:limit] + "..."


_default_client: EmbeddingClient | None = None


def default_client() -> EmbeddingClient:
    """.env 설정으로 만든 클라이언트 (처음 호출할 때 한 번 만든다)."""
    global _default_client
    if _default_client is None:
        settings = load_settings()
        _default_client = EmbeddingClient(
            api_key=settings.gms_api_key,
            base_url=settings.gms_base_url,
            model=settings.embedding_model,
            dim=settings.embedding_dim,
            session=requests.Session(),
        )
    return _default_client


def embed(texts: list[str]) -> list[list[float]]:
    """.env 설정의 GMS 모델로 임베딩한다. 실패하면 EmbeddingError."""
    return default_client().embed(texts)


def model_name() -> str:
    """embedding_model 컬럼에 저장할 모델명."""
    return default_client().model
