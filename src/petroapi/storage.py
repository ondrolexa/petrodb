"""Uploaded files, each stored once under the SHA-256 of its bytes.

A file is never changed or overwritten, so copying the new ones is a complete
backup. Deleting a record leaves the bytes, which another record or an older
database dump may still name; ``python -m petroapi.files_gc`` removes those no
record names.
"""

import hashlib
import os
import tempfile
from pathlib import Path
from typing import BinaryIO

from petroapi.settings import get_settings

_CHUNK = 1024 * 1024


class TooLarge(Exception):
    pass


def root() -> Path:
    return Path(get_settings().files_dir)


def path(sha256: str) -> Path:
    return root() / sha256[:2] / sha256


def save(stream: BinaryIO) -> tuple[str, int]:
    """Store the bytes of `stream`; return their SHA-256 and number.

    Raises:
        TooLarge: If there are more than ``MAX_FILE_MB``; nothing is stored.
    """
    limit = get_settings().max_file_mb * 1024 * 1024
    root().mkdir(parents=True, exist_ok=True)
    digest, size = hashlib.sha256(), 0
    handle, temporary = tempfile.mkstemp(dir=root(), prefix=".upload-")
    try:
        with os.fdopen(handle, "wb") as out:
            while chunk := stream.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise TooLarge
                digest.update(chunk)
                out.write(chunk)
        sha256 = digest.hexdigest()
        target = path(sha256)
        target.parent.mkdir(exist_ok=True)
        # readable by the backup job, whoever it runs as
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return sha256, size
