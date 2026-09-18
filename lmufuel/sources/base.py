"""The contract every telemetry source implements."""
from __future__ import annotations

from typing import Optional

from ..model import Snapshot


class SourceError(RuntimeError):
    """The source is not usable right now (game not running, plugin absent...)."""


class TelemetrySource:
    name = "base"

    def open(self) -> None:
        """Connect. Raises SourceError if the game or plugin is not there."""

    def read(self) -> Optional[Snapshot]:
        """Latest snapshot, or None if there is nothing fresh to report."""
        raise NotImplementedError

    def close(self) -> None:
        """Release handles."""

    def describe(self) -> str:
        return self.name

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()
        return False
