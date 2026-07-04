"""Local filesystem document storage.

Supabase Storage is not used in this project (DB-only decision, see CLAUDE.md) -- this is a
small provider abstraction so uploaded files (invoices today, receipts/statements later) have
somewhere durable to live, with a narrow enough interface that swapping to real object storage
(S3, Supabase Storage) later only touches this file, not any component that uploads documents.
"""
from __future__ import annotations

import hashlib
import uuid
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class LocalFileStorage:
    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root) if root is not None else Path(get_settings().storage_root)

    def save(self, *, category: str, filename: str, content: bytes) -> str:
        """Writes content under <root>/<category>/<uuid>_<sanitized filename> and returns the
        path RELATIVE to root -- the value persisted in documents.storage_path. Never store an
        absolute path: the storage root can differ between environments (local dev vs a
        mounted container volume).
        """
        safe_name = "".join(c for c in filename if c.isalnum() or c in "._-") or "file"
        relative = Path(category) / f"{uuid.uuid4()}_{safe_name}"

        absolute = self.root / relative
        absolute.parent.mkdir(parents=True, exist_ok=True)
        absolute.write_bytes(content)
        return relative.as_posix()

    def read(self, relative_path: str) -> bytes:
        return (self.root / relative_path).read_bytes()

    def absolute_path(self, relative_path: str) -> Path:
        return self.root / relative_path


@lru_cache
def get_storage() -> LocalFileStorage:
    return LocalFileStorage()
