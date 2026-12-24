"""Crash-safe replacement of the two files a station cannot boot without (ADR 0187).

``radio.toml`` and ``radio-secrets.toml`` were rewritten in place: truncate, then write. A power cut
or a full disk between those two steps leaves an empty or half-written file, and both are read at
startup — so an interrupted *settings save* could keep the station off the air, or lose its secrets.
"""

from __future__ import annotations

import contextlib
import logging
import os
import stat
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


def write_text_atomic(path: str | Path, text: str, *, mode: int | None = None) -> None:
    """Replace ``path``'s content with ``text``; a reader sees the old file or the new, never a mix.

    ``mode`` forces the permission bits (the secrets file passes ``0o600``); ``None`` keeps an
    existing file's, or applies the umask to a new one. Ownership is kept where the process may set
    it, so running a tool as root does not take the file away from the service user. A symlink is
    followed, not replaced.

    A replace needs write permission on the *directory*. A hardened layout may grant only the file,
    so that case falls back to writing in place — no worse than before, and logged.
    """
    target = Path(os.path.realpath(path))
    data = text.encode("utf-8")
    try:
        existing = target.stat()
    except FileNotFoundError:
        existing = None
    if mode is None:
        if existing is not None:
            mode = stat.S_IMODE(existing.st_mode)
        else:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask

    try:
        # mkstemp creates 0600, so a secret is never briefly readable while the mode is settled.
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    except PermissionError:
        logger.warning("%s: directory is not writable, so saving in place (not crash-safe)", target)
        _write_in_place(target, data, mode)
        return
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if existing is not None and hasattr(os, "chown"):
            with contextlib.suppress(OSError):
                os.chown(tmp, existing.st_uid, existing.st_gid)
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _write_in_place(target: Path, data: bytes, mode: int) -> None:
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    with contextlib.suppress(PermissionError):
        os.chmod(target, mode)
