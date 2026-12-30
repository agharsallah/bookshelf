"""Files between the owner's computer and the server on the same database, with a stand-in
`ssh` that runs its command here (the "server" is a folder)."""

import os
from pathlib import Path

import pytest

from app.core.config import Settings, get_settings
from app.library.infrastructure import shared_files
from app.shared.errors import ServiceUnavailableError


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Settings]:
    remote = tmp_path / "it's the server"
    (remote / "library").mkdir(parents=True)
    (remote / "media").mkdir()
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "ssh").write_text('#!/bin/sh\nfor last; do :; done\nexec sh -c "$last"\n')
    (tools / "chown").write_text("#!/bin/sh\nexit 0\n")  # BSD's has no --reference
    for tool in tools.iterdir():
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    settings = get_settings().model_copy(
        update={
            "library_dir": tmp_path / "here" / "library",
            "media_dir": tmp_path / "here" / ".media",
            "files_remote": f"me@host:{remote}",
        }
    )
    monkeypatch.setattr(shared_files, "get_settings", lambda: settings)
    return remote, settings


def test_a_missing_figure_is_fetched_once(server: tuple[Path, Settings]):
    remote, settings = server
    (remote / "media" / "a-paper").mkdir()
    (remote / "media" / "a-paper" / "f 1.png").write_bytes(b"figure")
    here = settings.media_dir / "a-paper" / "f 1.png"

    assert shared_files.fetch_missing(here)
    (remote / "media" / "a-paper" / "f 1.png").write_bytes(b"changed there")

    assert shared_files.fetch_missing(here)
    assert here.read_bytes() == b"figure"


def test_a_file_the_server_lacks_leaves_nothing_behind(server: tuple[Path, Settings]):
    _, settings = server
    here = settings.library_dir / "gone.pdf"

    assert not shared_files.fetch_missing(here)
    assert list(settings.library_dir.iterdir()) == []


def test_files_outside_the_library_are_never_asked_for(server: tuple[Path, Settings]):
    remote, settings = server
    (remote / "secret").write_text("no")

    assert not shared_files.fetch_missing(settings.library_dir.parent / "secret")
    assert not shared_files.fetch_missing(settings.library_dir / ".." / "secret")


def test_a_new_original_is_sent_where_its_parse_runs(server: tuple[Path, Settings]):
    remote, settings = server
    original = settings.library_dir / "papers" / "new.pdf"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"%PDF")

    shared_files.send(original)

    assert (remote / "library" / "papers" / "new.pdf").read_bytes() == b"%PDF"
    assert [f.name for f in (remote / "library" / "papers").iterdir()] == ["new.pdf"]


def test_a_failed_send_is_an_error(server: tuple[Path, Settings], monkeypatch: pytest.MonkeyPatch):
    _, settings = server
    original = settings.library_dir / "new.pdf"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"%PDF")
    monkeypatch.setenv("PATH", "/nonexistent")

    with pytest.raises(ServiceUnavailableError):
        shared_files.send(original)
