"""Embedding adapters (Phase 9.5, spec §3.8), ADR-901.

Voyage AI (docs.voyageai.com, checked 2026-11-30): `POST /v1/embeddings` with
`Authorization: Bearer <key>`, body `{input: [...], model, input_type: "document" |
"query", output_dimension, truncation}`; response `data[].embedding` + `data[].index`.
Limits: 1,000 inputs and 320K tokens per request; voyage-3.5 dimensions 256/512/1024/2048.

- Batches of `BATCH` inputs; results are reordered by `index` and checked for count and
  dimension, so a mismatched vector can never be stored.
- Errors are normalised; 429/5xx/timeouts are retryable (the ingestion job retries
  with backoff), 400/401/403 are not.
- No key configured = no embedder: the knowledge base runs keyword-only and says so.
- Hindi: the vendor does not list languages; Hindi quality is verified by our own
  retrieval tests before it is advertised.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, Protocol

import httpx

from app.core.config import get_settings

VOYAGE_URL: Final = "https://api.voyageai.com/v1/embeddings"
BATCH: Final = 64
InputType = Literal["document", "query"]


class EmbeddingError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


@dataclass(frozen=True)
class EmbedderInfo:
    provider: str
    model: str
    dimension: int


class Embedder(Protocol):
    def info(self) -> EmbedderInfo: ...
    def embed(self, texts: list[str], input_type: InputType) -> list[list[float]]: ...


class VoyageEmbedder:
    def __init__(
        self,
        api_key: str,
        *,
        model: str = "voyage-3.5",
        dimension: int = 1024,
        client: httpx.Client | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        if not api_key:
            raise ValueError("Voyage API key is required")
        if dimension not in (256, 512, 1024, 2048):
            raise ValueError("Unsupported embedding dimension")
        self._key = api_key
        self.model = model
        self.dimension = dimension
        self.client = client or httpx.Client(timeout=timeout_s)

    def info(self) -> EmbedderInfo:
        return EmbedderInfo("voyage", self.model, self.dimension)

    def _batch(self, texts: list[str], input_type: InputType) -> list[list[float]]:
        try:
            res = self.client.post(
                VOYAGE_URL,
                headers={"Authorization": f"Bearer {self._key}"},
                json={
                    "input": texts,
                    "model": self.model,
                    "input_type": input_type,
                    "output_dimension": self.dimension,
                    "truncation": True,
                },
            )
        except httpx.TimeoutException:
            raise EmbeddingError(
                "timeout", "The embedding service timed out.", retryable=True
            ) from None
        except httpx.HTTPError:
            raise EmbeddingError(
                "unavailable", "Could not reach the embedding service.", retryable=True
            ) from None
        if res.status_code in (401, 403):
            raise EmbeddingError(
                "auth_failed", "The embedding service rejected the API key.", retryable=False
            )
        if res.status_code == 429:
            raise EmbeddingError("rate_limited", "Embedding rate limit reached.", retryable=True)
        if res.status_code >= 500:
            raise EmbeddingError(
                "unavailable", "The embedding service is unavailable.", retryable=True
            )
        if res.status_code != 200:
            raise EmbeddingError(
                "invalid_request", "The embedding service rejected the request.", retryable=False
            )
        try:
            data = res.json()["data"]
            vectors = [item["embedding"] for item in sorted(data, key=lambda d: d["index"])]
        except (ValueError, KeyError, TypeError):
            raise EmbeddingError(
                "protocol_error", "Unexpected embedding response.", retryable=True
            ) from None
        if len(vectors) != len(texts) or any(len(v) != self.dimension for v in vectors):
            raise EmbeddingError(
                "protocol_error", "Embedding count or dimension mismatch.", retryable=False
            )
        return [[float(x) for x in v] for v in vectors]

    def embed(self, texts: list[str], input_type: InputType) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH):
            out.extend(self._batch(texts[i : i + BATCH], input_type))
        return out


def get_embedder() -> Embedder | None:
    s = get_settings()
    if not s.voyage_api_key:
        return None
    return VoyageEmbedder(
        s.voyage_api_key.get_secret_value(),
        model=s.kb_embedding_model,
        dimension=s.kb_embedding_dimension,
    )


def embedding_status() -> dict[str, object]:
    s = get_settings()
    configured = bool(s.voyage_api_key)
    return {
        "provider": "voyage",
        "model": s.kb_embedding_model,
        "dimension": s.kb_embedding_dimension,
        "configured": configured,
        "semantic_search": configured,
        "reason": None if configured else "VOYAGE_API_KEY is not set: search is keyword-only.",
    }
