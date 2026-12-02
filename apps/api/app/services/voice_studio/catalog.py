"""Voice catalog (Phase 11.2), ADR-1101.

The catalog is the provider's **premade** voice list (`GET /v2/voices?voice_type=default`),
cached platform-wide with a TTL. Only premade voices are offered: the platform key is
shared by every workspace, so cloned/generated voices on that account (someone's
likeness) are never exposed. Metadata is normalised from what the provider returns; no
field is invented (missing accent/gender stays missing). Provider sample URLs stay
server-side; browsers fetch samples through our endpoint.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from urllib.parse import urlparse

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.db.models_voice_studio import VoiceCatalogEntry, VoiceCatalogRefresh
from app.services.voice_studio import registry

MAX_PAGES: Final = 10
PAGE_SIZE: Final = 100
MAX_SAMPLE_BYTES: Final = 3 * 1024 * 1024
SAMPLE_HOSTS: Final = ("storage.googleapis.com", "elevenlabs.io")
_LABELS: Final = ("accent", "gender", "age", "description", "use_case")

# Test hook: contract tests inject an httpx MockTransport (never used in production).
_TEST_TRANSPORT: dict[str, httpx.BaseTransport | None] = {"elevenlabs": None, "kvl_local": None}


class CatalogError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _client(timeout: float = 10.0) -> httpx.Client:
    return httpx.Client(
        base_url=get_settings().elevenlabs_api_base,
        timeout=timeout,
        transport=_TEST_TRANSPORT["elevenlabs"],
        follow_redirects=False,
    )


def _status_error(status: int) -> CatalogError:
    if status in (401, 403):
        return CatalogError("auth_failed", "ElevenLabs rejected the API key.")
    if status == 429:
        return CatalogError("rate_limited", "ElevenLabs rate limit reached. Try again shortly.")
    return CatalogError("unavailable", "ElevenLabs did not return the voice list.")


def _str(v: Any, limit: int = 200) -> str | None:
    return v.strip()[:limit] if isinstance(v, str) and v.strip() else None


def normalise(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Provider voice → stored entry. Returns None for anything not premade/invalid."""
    vid = _str(raw.get("voice_id"), 64)
    name = _str(raw.get("name"), 120)
    if not vid or not vid.isalnum() or not name or raw.get("category") != "premade":
        return None
    labels_raw: dict[str, Any] = raw["labels"] if isinstance(raw.get("labels"), dict) else {}
    labels = {k: v for k in _LABELS if (v := _str(labels_raw.get(k), 60))}
    languages = []
    for lang in raw.get("verified_languages") or []:
        if isinstance(lang, dict) and (code := _str(lang.get("language"), 8)):
            languages.append(
                {
                    "language": code.lower(),
                    "locale": _str(lang.get("locale"), 16),
                    "accent": _str(lang.get("accent"), 40),
                    "model_id": _str(lang.get("model_id"), 64),
                }
            )
    models = [m for m in raw.get("high_quality_base_model_ids") or [] if isinstance(m, str)][:10]
    sample = _str(raw.get("preview_url"), 500)
    return {
        "voice_id": vid,
        "name": name,
        "category": "premade",
        "description": _str(raw.get("description"), 300),
        "labels": labels,
        "languages": languages,
        "models": models,
        "sample_url": sample if sample and _sample_url_ok(sample) else None,
    }


def _sample_url_ok(url: str) -> bool:
    u = urlparse(url)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in SAMPLE_HOSTS)


@dataclass(frozen=True)
class RefreshResult:
    ok: bool
    voice_count: int
    error_code: str | None
    message: str | None


def _fetch_all(key: str) -> list[dict[str, Any]]:
    voices: list[dict[str, Any]] = []
    token: str | None = None
    with _client() as client:
        for _ in range(MAX_PAGES):
            params: dict[str, Any] = {"page_size": PAGE_SIZE, "voice_type": "default"}
            if token:
                params["next_page_token"] = token
            try:
                res = client.get("/v2/voices", params=params, headers={"xi-api-key": key})
            except httpx.TimeoutException:
                raise CatalogError("timeout", "ElevenLabs did not answer in time.") from None
            except httpx.HTTPError:
                raise CatalogError("unavailable", "Could not reach ElevenLabs.") from None
            if res.status_code != 200:
                raise _status_error(res.status_code)
            try:
                body = res.json()
            except ValueError:
                raise CatalogError(
                    "protocol_error", "ElevenLabs sent an unreadable list."
                ) from None
            page = body.get("voices") if isinstance(body, dict) else None
            if not isinstance(page, list):
                raise CatalogError("protocol_error", "ElevenLabs sent an unreadable list.")
            voices.extend(v for v in page if isinstance(v, dict))
            token = body.get("next_page_token") if body.get("has_more") else None
            if not token:
                break
    return voices


def normalise_local(raw: dict[str, Any]) -> dict[str, Any] | None:
    """kvl-tts voice → stored entry (licence and commercial flag kept verbatim)."""
    vid = _str(raw.get("id"), 48)
    name = _str(raw.get("name"), 120)
    lang = _str(raw.get("language"), 8)
    if not vid or not vid.isalnum() or not name or not lang or raw.get("source") == "custom":
        return None  # custom (own-voice) models are workspace-scoped: added by the own-voice studio
    labels = {k: v for k, v in (("gender", _str(raw.get("gender"), 20)),) if v}
    return {
        "voice_id": vid,
        "name": name,
        "category": "self_hosted",
        "description": _str(raw.get("description"), 300),
        "labels": labels,
        "languages": [
            {"language": lang.lower(), "locale": None, "accent": None, "model_id": "piper"}
        ],
        "models": ["piper"],
        "sample_url": None,
        "licence": _str(raw.get("licence"), 300) or "Unknown licence",
        "commercial": raw.get("commercial") is True,
        "source": "custom" if raw.get("source") == "custom" else "builtin",
    }


def _fetch_local(token: str) -> list[dict[str, Any]]:
    try:
        with httpx.Client(base_url=get_settings().kvl_tts_url, timeout=10.0,
                          transport=_TEST_TRANSPORT["kvl_local"]) as client:  # fmt: skip
            res = client.get("/v1/voices", headers={"Authorization": f"Bearer {token}"})
    except httpx.TimeoutException:
        raise CatalogError("timeout", "The local TTS service did not answer in time.") from None
    except httpx.HTTPError:
        raise CatalogError(
            "unavailable", "Could not reach the local TTS service (kvl-tts)."
        ) from None
    if res.status_code == 401:
        raise CatalogError("auth_failed", "The local TTS service rejected KVL_TTS_TOKEN.")
    if res.status_code != 200:
        raise CatalogError("unavailable", "The local TTS service did not return its voices.")
    try:
        body = res.json()
    except ValueError:
        raise CatalogError(
            "protocol_error", "The local TTS service sent an unreadable list."
        ) from None
    voices = body.get("voices") if isinstance(body, dict) else None
    if not isinstance(voices, list):
        raise CatalogError("protocol_error", "The local TTS service sent an unreadable list.")
    return [v for v in voices if isinstance(v, dict)]


def refresh(db: Session, provider_key: str = "elevenlabs") -> RefreshResult:
    key = registry.api_key(provider_key)
    if not key or not registry.configured(provider_key):
        p = registry.provider(provider_key)
        return RefreshResult(
            False,
            0,
            "not_configured",
            f"{p.secret_env if p else provider_key} is not set on the server.",
        )
    started = time.monotonic()
    now = datetime.now(UTC)
    state = db.get(VoiceCatalogRefresh, provider_key) or VoiceCatalogRefresh(
        provider_key=provider_key
    )
    try:
        raw = _fetch_local(key) if provider_key == "kvl_local" else _fetch_all(key)
    except CatalogError as exc:
        state.refreshed_at, state.ok, state.error_code = now, False, exc.code
        state.duration_ms = int((time.monotonic() - started) * 1000)
        db.add(state)
        db.commit()
        return RefreshResult(False, 0, exc.code, exc.message)
    norm = normalise_local if provider_key == "kvl_local" else normalise
    entries = {e["voice_id"]: e for v in raw if (e := norm(v))}
    existing = {
        e.voice_id: e
        for e in db.scalars(
            select(VoiceCatalogEntry).where(
                VoiceCatalogEntry.provider_key == provider_key,
                VoiceCatalogEntry.tenant_id.is_(None),
            )
        )
    }
    for vid, data in entries.items():
        row = existing.get(vid) or VoiceCatalogEntry(provider_key=provider_key, voice_id=vid)
        row.name, row.data, row.status, row.verified_at = data["name"], data, "available", now
        db.add(row)
    gone = [vid for vid in existing if vid not in entries]
    if gone:
        db.execute(
            update(VoiceCatalogEntry)
            .where(
                VoiceCatalogEntry.provider_key == provider_key,
                VoiceCatalogEntry.voice_id.in_(gone),
                VoiceCatalogEntry.tenant_id.is_(None),
            )
            .values(status="removed")
        )
    state.refreshed_at, state.ok, state.error_code = now, True, None
    state.voice_count = len(entries)
    state.duration_ms = int((time.monotonic() - started) * 1000)
    db.add(state)
    db.commit()
    return RefreshResult(True, len(entries), None, None)


def state(db: Session, provider_key: str = "elevenlabs") -> VoiceCatalogRefresh | None:
    return db.get(VoiceCatalogRefresh, provider_key)


def ensure_fresh(db: Session, provider_key: str = "elevenlabs") -> None:
    """Refresh when the cache is older than VOICE_CATALOG_CACHE_TTL_S (or never filled).
    A failed refresh keeps the previous entries and records the error."""
    if not registry.configured(provider_key):
        return
    st = state(db, provider_key)
    ttl = timedelta(seconds=get_settings().voice_catalog_cache_ttl_s)
    if st is None or datetime.now(UTC) - st.refreshed_at > ttl:
        refresh(db, provider_key)


def entries(
    db: Session, provider_key: str = "elevenlabs", tenant_id: uuid.UUID | None = None
) -> list[VoiceCatalogEntry]:
    """Available voices: platform voices plus, when `tenant_id` is given, that workspace's own."""
    scope: ColumnElement[bool] = VoiceCatalogEntry.tenant_id.is_(None)
    if tenant_id is not None:
        scope = or_(scope, VoiceCatalogEntry.tenant_id == tenant_id)
    return list(
        db.scalars(
            select(VoiceCatalogEntry)
            .where(
                VoiceCatalogEntry.provider_key == provider_key,
                VoiceCatalogEntry.status == "available",
                scope,
            )
            .order_by(VoiceCatalogEntry.name)
        )
    )


def entry(db: Session, voice_id: str, provider_key: str | None = "elevenlabs",
          tenant_id: uuid.UUID | None = None) -> VoiceCatalogEntry | None:  # fmt: skip
    """A catalog voice; `provider_key=None` finds it under any provider. A workspace's own
    voice is returned only to that workspace (never across tenants)."""
    stmt = select(VoiceCatalogEntry).where(VoiceCatalogEntry.voice_id == voice_id)
    if provider_key is not None:
        stmt = stmt.where(VoiceCatalogEntry.provider_key == provider_key)
    row: VoiceCatalogEntry | None = db.scalar(stmt.order_by(VoiceCatalogEntry.status).limit(1))
    if row is not None and row.tenant_id is not None and row.tenant_id != tenant_id:
        return None
    return row


def public(e: VoiceCatalogEntry) -> dict[str, Any]:
    d = {k: v for k, v in e.data.items() if k != "sample_url"}
    d["has_sample"] = bool(e.data.get("sample_url"))
    d["provider"] = e.provider_key
    d["status"] = e.status
    d["verified_at"] = e.verified_at.isoformat()
    return d


def matches(d: dict[str, Any], *, q: str | None, language: str | None, model: str | None,
            gender: str | None, accent: str | None) -> bool:  # fmt: skip
    if q:
        hay = " ".join([d["name"], d.get("description") or "", *d["labels"].values()]).lower()
        if q.lower().strip() not in hay:
            return False
    if (
        language
        and language != "multi"
        and not any(x["language"] == language for x in d["languages"])
    ):
        return False
    if model and d["models"] and model not in d["models"]:
        return False
    if gender and d["labels"].get("gender", "").lower() != gender.lower():
        return False
    return not (accent and accent.lower() not in (d["labels"].get("accent") or "").lower())


def sample(db: Session, voice_id: str) -> bytes:
    """The provider's own sample clip for a catalog voice (free; no characters spent)."""
    e = entry(db, voice_id, None)
    url = e.data.get("sample_url") if e and e.status == "available" else None
    if not url or not _sample_url_ok(url):
        raise CatalogError("no_sample", "The provider has no sample for this voice.")
    try:
        with (
            httpx.Client(timeout=10.0, transport=_TEST_TRANSPORT["elevenlabs"]) as client,
            client.stream("GET", url) as res,
        ):
            if res.status_code != 200:
                raise CatalogError("unavailable", "The provider sample is not available.")
            data = b""
            for chunk in res.iter_bytes():
                data += chunk
                if len(data) > MAX_SAMPLE_BYTES:
                    raise CatalogError("too_large", "The provider sample is too large.")
            return data
    except httpx.HTTPError:
        raise CatalogError("unavailable", "Could not fetch the provider sample.") from None
