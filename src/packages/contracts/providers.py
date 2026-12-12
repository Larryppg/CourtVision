"""Providers can read their inputs and return candidates for server review."""

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol

Record = Mapping[str, Any]


class MediaProvider(Protocol):
    def probe(self, path: Path) -> tuple[Record, Iterable[Record]]: ...


class VisionProvider(Protocol):
    def analyze(self, *, path: Path, media: Record, frames: Iterable[Record],
                calibration: Record | None, config: Record,
                cancelled: Callable[[], bool]) -> Iterable[Record]: ...
