"""Jetstream v1 커서 저장 및 복구."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile


class CursorStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> int | None:
        if not self.path.exists():
            return None

        value = self.path.read_text(encoding="utf-8").strip()

        if not value.isascii() or not value.isdecimal():
            raise ValueError("invalid cursor file")

        return int(value)

    def save(self, cursor: int) -> None:
        if type(cursor) is not int or cursor < 0:
            raise ValueError("invalid cursor")

        self.path.parent.mkdir(parents=True, exist_ok=True)

        temporary = None

        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                delete=False,
            ) as file:
                temporary = Path(file.name)
                file.write(str(cursor))
                file.flush()
                os.fsync(file.fileno())

            os.replace(temporary, self.path)

        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
