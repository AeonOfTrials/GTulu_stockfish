"""Small filesystem helpers: atomic file replacement that survives crashes and Windows sharing violations."""
from __future__ import annotations

import contextlib
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import IO, Callable


def _replace_with_retry(src: Path, dst: Path, attempts: int = 6, delay_s: float = 0.05) -> None:
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            # Windows: antivirus / indexers can hold a freshly written file open for a few milliseconds.
            if i == attempts - 1:
                raise
            time.sleep(delay_s * (i + 1))


def atomic_write(
    path: str | os.PathLike,
    writer: Callable[[IO], None],
    *,
    binary: bool = True,
    encoding: str = "utf-8",
    backup: bool = False,
) -> None:
    """Write through a uniquely named temp file next to `path`, then os.replace() it over `path`.

    If anything fails the previous file is left untouched and the temp file is removed.
    With backup=True the previous file is copied to `<name>.bak` just before it is replaced.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with (open(tmp, "xb") if binary else open(tmp, "x", encoding=encoding)) as f:
            writer(f)
            f.flush()
            os.fsync(f.fileno())
        if backup and path.exists():
            with contextlib.suppress(OSError):
                shutil.copy2(path, path.with_name(path.name + ".bak"))
        _replace_with_retry(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def atomic_write_bytes(path: str | os.PathLike, data: bytes, **kw) -> None:
    atomic_write(path, lambda f: f.write(data), binary=True, **kw)


def atomic_write_text(path: str | os.PathLike, text: str, *, encoding: str = "utf-8", **kw) -> None:
    atomic_write(path, lambda f: f.write(text), binary=False, encoding=encoding, **kw)
