"""The running agent as the watcher sees it: a process id, and whether it has ended."""

from typing import Protocol


class Process(Protocol):
    @property
    def pid(self) -> int: ...
    def poll(self) -> int | None: ...
