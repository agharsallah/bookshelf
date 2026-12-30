"""The machine this process runs on, asked which tools it has."""

import shutil
import subprocess
from collections.abc import Sequence


class RealProbe:
    """The machine this process runs on."""

    def which(self, binary: str) -> str | None:
        return shutil.which(binary)

    def run(self, argv: Sequence[str], timeout: float) -> tuple[int, str, str]:
        try:
            done = subprocess.run(  # noqa: S603 - argv from settings, never a shell
                list(argv), capture_output=True, text=True, timeout=timeout, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return 127, "", str(exc)
        return done.returncode, done.stdout, done.stderr
