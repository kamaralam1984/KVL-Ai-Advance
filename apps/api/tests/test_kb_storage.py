"""Phase 9.1 — knowledge-base file storage (ADR-901): keys never come from user input,
cannot escape the tenant directory, and one tenant cannot read another's files."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest

from app.services.kb.storage import LocalStorage, StorageError, make_key

A, B = uuid.uuid4(), uuid.uuid4()
DOC = uuid.uuid4()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_put_get_delete_and_usage(tmp_path: Path) -> None:
    store = LocalStorage(tmp_path)
    data = b"%PDF-1.7 hello"
    key = store.put(A, DOC, 1, digest(data), data)
    assert key == f"{A}/{DOC}/v1/{digest(data)}"
    assert store.get(A, key) == data
    path = tmp_path / key
    assert oct(path.stat().st_mode)[-3:] == "600"  # private file
    assert not list(tmp_path.rglob("*.part"))  # atomic write leaves no temp file
    store.put(A, DOC, 2, digest(b"v2"), b"v2")
    assert store.usage_bytes(A) == len(data) + 2 and store.usage_bytes(B) == 0
    assert store.delete_document(A, DOC) == 2
    assert store.usage_bytes(A) == 0 and store.delete_document(A, DOC) == 0
    with pytest.raises(StorageError):
        store.get(A, key)


def test_cross_tenant_and_traversal_are_refused(tmp_path: Path) -> None:
    store = LocalStorage(tmp_path)
    key = store.put(A, DOC, 1, digest(b"x"), b"x")
    with pytest.raises(StorageError):
        store.get(B, key)  # tenant B cannot read tenant A's key
    for bad in (
        f"{A}/../{B}/{DOC}/v1/{digest(b'x')}",
        f"{A}/{DOC}/v1/../../etc/passwd",
        "/etc/passwd",
        f"{A}/{DOC}/v1/{'g' * 64}",
        "",
    ):
        with pytest.raises(StorageError) as exc:
            store.get(A, bad)
        assert str(tmp_path) not in str(exc.value)  # no paths in errors
    with pytest.raises(StorageError):
        make_key(A, DOC, 0, digest(b"x"))
    with pytest.raises(StorageError):
        make_key(A, DOC, 1, "../../evil")
