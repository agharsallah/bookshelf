"""The library's files when two computers work on one database (docs/DEPLOY.md).

Postgres is shared, the files are not: a paper added on the site is downloaded and parsed on
the server, while the jobs that need a model run on the owner's computer. With
`BOOKSHELF_FILES_REMOTE` (and `BOOKSHELF_FILES_SSH`) set there, a file missing here is fetched
from the server the first time it is needed, and a new original is sent before its parse is
queued. Unset, which is every one-computer setup and the server itself, nothing here does anything.

Files go through `ssh` and `cat`: one at a time, and the server's copy gets the owner of its folder.
"""

import logging
import shlex
import subprocess
import tempfile
from pathlib import Path

from app.core.config import Settings, get_settings
from app.shared.errors import ServiceUnavailableError

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 120


def _remote_path(settings: Settings, file: Path) -> tuple[str, str] | None:
    """`(host, path there)` of a library or media file; None for any other file, or when no
    server is set."""
    host, sep, base = (settings.files_remote or "").partition(":")
    if not sep:
        return None
    resolved = file.resolve()
    for name, folder in (("library", settings.library_dir), ("media", settings.media_dir)):
        root = folder.resolve()
        if resolved != root and resolved.is_relative_to(root):
            return host, f"{base.rstrip('/')}/{name}/{resolved.relative_to(root).as_posix()}"
    return None


def _ssh(settings: Settings, host: str, command: str) -> list[str]:
    options = shlex.split(settings.files_ssh)
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", *options, host, command]


def fetch_missing(file: Path) -> bool:
    """Bring `file` over from the server when it is not here; whether it is here now."""
    if file.is_file():
        return True
    settings = get_settings()
    remote = _remote_path(settings, file)
    if remote is None:
        return False
    host, path = remote
    file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=file.parent, prefix=".fetch-", delete=False) as part:
        partial = Path(part.name)
        try:
            done = subprocess.run(  # noqa: S603  (argv; the path is quoted for the shell there)
                _ssh(settings, host, f"cat -- {shlex.quote(path)}"),
                stdout=part, stderr=subprocess.PIPE, timeout=TIMEOUT_SECONDS,
            )  # fmt: skip
            failed = done.stderr.decode(errors="replace").strip() if done.returncode else None
        except (OSError, subprocess.TimeoutExpired) as exc:
            failed = str(exc)
    if failed is not None:
        partial.unlink(missing_ok=True)
        logger.warning("File not fetched from the server", extra={"file": path, "error": failed})
        return False
    partial.replace(file)
    return True


def send(file: Path) -> None:
    """Copy a new original to the server, where its parse runs. Raises
    `ServiceUnavailableError` when it cannot: a parse queued without its file would fail."""
    settings = get_settings()
    remote = _remote_path(settings, file)
    if remote is None:
        return
    host, path = remote
    folder, target = shlex.quote(str(Path(path).parent)), shlex.quote(path)
    part = shlex.quote(f"{path}.part")
    root = shlex.quote(f"{(settings.files_remote or '').partition(':')[2].rstrip('/')}/library")
    command = (
        f"set -e; umask 027; mkdir -p {folder}; cat > {part}; "
        f"chown --reference={root} {folder} {part}; mv {part} {target}"
    )
    try:
        with file.open("rb") as source:
            done = subprocess.run(  # noqa: S603  (argv; the paths are quoted for the shell there)
                _ssh(settings, host, command),
                stdin=source, capture_output=True, timeout=TIMEOUT_SECONDS,
            )  # fmt: skip
        failed = done.stderr.decode(errors="replace").strip() if done.returncode else None
    except (OSError, subprocess.TimeoutExpired) as exc:
        failed = str(exc)
    if failed is not None:
        logger.warning("File not sent to the server", extra={"file": path, "error": failed})
        raise ServiceUnavailableError("The file could not be sent to the server; try again.")
