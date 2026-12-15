"""One partition of `analyses` per sample, so that a sample is dropped as a whole.

Called by the mapper events of `Sample` (see `models.py`), inside the
transaction that inserts or deletes the sample.
"""

from sqlalchemy import Connection, text

PARENT = "analyses"
PREFIX = f"{PARENT}_s"

# Attaching a partition locks the referenced tables. Two transactions that have
# each inserted a sample would deadlock on that, so they take turns.
_LOCK_KEY = 0x616E616C  # "anal"


def name(sample_id: int) -> str:
    return f"{PREFIX}{int(sample_id)}"


def lock(connection: Connection) -> None:
    """Hold the partition lock until the transaction ends."""
    connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})


def create(connection: Connection, sample_id: int) -> None:
    partition = name(sample_id)
    # attaching an existing table locks `analyses` less than PARTITION OF does
    connection.execute(
        text(
            f"CREATE TABLE {partition} "
            f"(LIKE {PARENT} INCLUDING DEFAULTS INCLUDING CONSTRAINTS)"
        )
    )
    connection.execute(
        text(
            f"ALTER TABLE {PARENT} ATTACH PARTITION {partition} "
            f"FOR VALUES IN ({int(sample_id)})"
        )
    )


def drop(connection: Connection, sample_id: int) -> None:
    lock(connection)
    partition = name(sample_id)
    if connection.scalar(text("SELECT to_regclass(:name)"), {"name": partition}):
        connection.execute(text(f"ALTER TABLE {PARENT} DETACH PARTITION {partition}"))
        connection.execute(text(f"DROP TABLE {partition}"))
