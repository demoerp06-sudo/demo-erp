"""Cloudflare R2 / Django Storage helper for media uploads."""
from __future__ import annotations

import os
import posixpath
import uuid
from typing import BinaryIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage


def save_uploaded_media(category: str, filename: str, content: bytes | BinaryIO) -> str:
    """Persist an uploaded file to Cloudflare R2 (or local storage in dev) and return its URL."""
    ext = posixpath.splitext(filename or "file.bin")[1].lower()[:16] or ".bin"
    key = f"{category.strip('/')}/{uuid.uuid4().hex}{ext}"
    if isinstance(content, (bytes, bytearray)):
        saved_path = default_storage.save(key, ContentFile(bytes(content)))
    else:
        saved_path = default_storage.save(key, content)

    public_base = os.environ.get("R2_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if getattr(settings, "R2_ENABLED", False) and public_base:
        return f"{public_base}/{saved_path.lstrip('/')}"
    return default_storage.url(saved_path)
