"""Show what the stored mineral names will become: run before upgrading.

``python -m petroapi.mineral_report``. Only reads the database.
"""

from sqlalchemy import column, func, inspect, select, table

from petroapi import ima
from petroapi.database import engine
from petroapi.minerals import stored_mineral


def describe(name: str) -> str:
    """What happens to a stored name."""
    new = stored_mineral(name)
    if new is None:
        return "empty"
    if not ima.is_symbol(new):
        return f"{new!r}, not a known mineral, kept"
    changed = "" if new == name else " (changed)"
    return f"{new} = {ima.name(new)}{changed}"


def main() -> None:
    with engine.connect() as connection:
        # before the analyses table, the minerals were in two tables
        old = inspect(connection).has_table("spots")
        for name in ("spots", "profiles") if old else ("analyses", "grains"):
            rows = table(name, column("mineral"))
            counts = connection.execute(
                select(rows.c.mineral, func.count())
                .where(rows.c.mineral.is_not(None))
                .group_by(rows.c.mineral)
                .order_by(rows.c.mineral)
            ).all()
            print(f"{name}: {len(counts)} different mineral names")
            for mineral, count in counts:
                print(f"  {mineral!r} ({count}) -> {describe(mineral)}")


if __name__ == "__main__":
    main()
