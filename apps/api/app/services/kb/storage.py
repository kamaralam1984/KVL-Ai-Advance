"""Original-file storage for the knowledge base (ADR-901).

`KnowledgeStorage` is the interface; `LocalStorage` keeps files on a server volume as
`<root>/<tenant_id>/<document_id>/v<version>/<content_hash>`. Keys are built only from
UUIDs, an integer and a hex digest, never from user-supplied names, so a key cannot
escape its tenant's directory. An S3-compatible adapter can implement the same methods.
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Final, Protocol

from app.core.config import get_settings

_HEX64: Final = re.compile(r"^[0-9a-f]{64}$")
_KEY: Final = re.compile(r"^[0-9a-f-]{36}/[0-9a-f-]{36}/v[0-9]{1,6}/[0-9a-f]{64}$")


class StorageError(RuntimeError):
    """Safe message; never includes filesystem paths."""


class KnowledgeStorage(Protocol):
    def put(
        self,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        version: int,
        content_hash: str,
        data: bytes,
    ) -> str: ...
    def get(self, tenant_id: uuid.UUID, key: str) -> bytes: ...
    def delete_document(self, tenant_id: uuid.UUID, document_id: uuid.UUID) -> int: ...
    def usage_bytes(self, tenant_id: uuid.UUID) -> int: ...


def make_key(tenant_id: uuid.UUID, document_id: uuid.UUID, version: int, content_hash: str) -> str:
    if not _HEX64.match(content_hash) or not 1 <= version <= 999_999:
        raise StorageError("Invalid storage key parts.")
    return f"{tenant_id}/{document_id}/v{version}/{content_hash}"


class LocalStorage:
    def __init__(self, root: str | os.PathLike[str] | None = None) -> None:
        self.root = Path(root or get_settings().kb_storage_dir).resolve()

    def _path(self, tenant_id: uuid.UUID, key: str) -> Path:
        # The key must be well-formed AND belong to the caller's tenant.
        if not _KEY.match(key) or not key.startswith(f"{tenant_id}/"):
            raise StorageError("File not found.")
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root / str(tenant_id)):
            raise StorageError("File not found.")
        return path

    def put(
        self,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        version: int,
        content_hash: str,
        data: bytes,
    ) -> str:
        key = make_key(tenant_id, document_id, version, content_hash)
        path = self._path(tenant_id, key)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        os.chmod(tmp, 0o600)
        tmp.replace(path)  # atomic on the same filesystem
        return key

    def get(self, tenant_id: uuid.UUID, key: str) -> bytes:
        path = self._path(tenant_id, key)
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise StorageError("File not found.") from None

    def delete_document(self, tenant_id: uuid.UUID, document_id: uuid.UUID) -> int:
        directory = (self.root / str(tenant_id) / str(document_id)).resolve()
        if not directory.is_relative_to(self.root / str(tenant_id)) or not directory.exists():
            return 0
        count = sum(1 for p in directory.rglob("*") if p.is_file())
        shutil.rmtree(directory)
        return count

    def usage_bytes(self, tenant_id: uuid.UUID) -> int:
        base = self.root / str(tenant_id)
        if not base.exists():
            return 0
        return sum(p.stat().st_size for p in base.rglob("*") if p.is_file())


def get_storage() -> KnowledgeStorage:
    return LocalStorage()
