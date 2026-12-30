"""How a document is named: its slug, and a title when only the file's name is known."""

import hashlib
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path

SLUG_MAX_LENGTH = 80


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slugify(text: str) -> str:
    """Kebab-case ASCII slug matching the `documents.slug` check constraint."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    slug = slug[:SLUG_MAX_LENGTH].rstrip("-")
    return slug or "document"


def title_from_filename(path: Path) -> str:
    words = re.sub(r"[-_.]+", " ", path.stem).split()
    return " ".join(w if w.isupper() else w.capitalize() for w in words) or path.stem


def free_slug(base: str, is_taken: Callable[[str], bool]) -> str:
    """The first of `base`, `base-2`, `base-3`, ... that is not taken."""
    candidate, n = base, 1
    while is_taken(candidate):
        n += 1
        candidate = f"{base[: SLUG_MAX_LENGTH - len(str(n)) - 1].rstrip('-')}-{n}"
    return candidate
