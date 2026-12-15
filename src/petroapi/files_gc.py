"""Delete stored files that no record names: ``python -m petroapi.files_gc``.

Restoring an older dump can bring such a record back, so keep a backup of the
files before running it.
"""

import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from petroapi import storage
from petroapi.database import engine
from petroapi.models import StoredFile

# an upload stores the bytes before it commits the record
_MIN_AGE = 3600


def main() -> None:
    with Session(engine) as db:
        named = set(db.scalars(select(StoredFile.sha256)))
    removed = 0
    for file in storage.root().glob("??/*"):
        if file.name not in named and time.time() - file.stat().st_mtime > _MIN_AGE:
            file.unlink()
            removed += 1
    print(f"Removed {removed} files that no record names")


if __name__ == "__main__":
    main()
