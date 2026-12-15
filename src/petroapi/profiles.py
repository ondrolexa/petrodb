"""Profiles as they are returned: with the minerals of their points."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from petroapi.models import Analysis, Profile
from petroapi.schema import ProfileSchema


def read_profiles(db: Session, profiles: list[Profile]) -> list[ProfileSchema]:
    minerals: dict[int, list[str]] = {}
    if profiles:
        rows = db.execute(
            select(Analysis.profile_id, Analysis.mineral)
            .where(
                Analysis.sample_id.in_({p.sample_id for p in profiles}),
                Analysis.profile_id.in_([p.id for p in profiles]),
                Analysis.mineral.is_not(None),
            )
            .distinct()
            .order_by(Analysis.mineral)
        )
        for profile_id, mineral in rows:
            minerals.setdefault(profile_id, []).append(mineral)
    result = []
    for profile in profiles:
        item = ProfileSchema.model_validate(profile)
        item.minerals = minerals.get(profile.id, [])
        result.append(item)
    return result
