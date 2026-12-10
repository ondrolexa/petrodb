from datetime import date, datetime
from math import isfinite
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

# Numbers (including numeric strings) become floats, any other text is kept as is
Value = Annotated[float | str, Field(union_mode="left_to_right")]


def _finite(value: float | str) -> float | str:
    if isinstance(value, float) and not isfinite(value):
        raise ValueError("NaN and infinity are not allowed")
    return value


# JSONB cannot store NaN or infinity
InputValue = Annotated[Value, AfterValidator(_finite)]

# Names and labels are String(32) columns
Name = Annotated[str, Field(max_length=32)]

Coordinate = Annotated[float, Field(allow_inf_nan=False)]
Distance = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
# the routers turn names into symbols, see petroapi.minerals
Mineral = Annotated[str | None, AfterValidator(lambda v: (v or "").strip() or None)]
# a profile's mineral is required, so nothing typed stays an empty string
ProfileMineral = Annotated[str, AfterValidator(str.strip)]

Role = Literal["owner", "editor", "viewer"]
Password = Annotated[str, Field(min_length=12)]


Unit = Literal["wt%", "ppm", "ppb", "ppt", "fraction"]
DetectionLimit = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class ColumnMetaSchema(BaseModel):
    """Units, detection limits and methods of measured columns, by name."""

    units: dict[str, Unit] = {}
    detection_limits: dict[str, DetectionLimit] = {}
    methods: dict[str, str] = {}


class ProvenanceSchema(BaseModel):
    created_at: datetime | None = None
    updated_at: datetime | None = None
    created_by: str | None = None


class SessionCreateSchema(ColumnMetaSchema):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "2026-03-12",
                "analysis_date": "2026-03-12",
                "method": "EMPA",
                "instrument": "JEOL JXA-8530F",
                "units": {"SiO2": "wt%", "Cr": "ppm"},
                "detection_limits": {"Cr": 120},
            }
        },
    )

    name: Name
    analysis_date: date | None = None
    method: Name | None = Field(None, description="e.g. EMPA, SEM or XRF")
    instrument: str | None = None
    analyst: str | None = None
    comment: str | None = None


class SessionSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    analysis_date: date | None = None
    method: str | None = None
    instrument: str | None = None
    analyst: str | None = None
    comment: str | None = None
    units: dict[str, str] | None = None
    detection_limits: dict[str, float] | None = None
    methods: dict[str, str] | None = None


class UserCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "username": "john",
                "email": "john.doe@email.com",
                "password": "SuperSecret123",
            }
        },
    )

    username: Name
    email: EmailStr
    password: Password


class UserSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: EmailStr
    is_active: bool


class UserUpdateSchema(BaseModel):
    email: EmailStr


class PasswordChangeSchema(BaseModel):
    current_password: str
    new_password: Password


class PasswordResetSchema(BaseModel):
    new_password: Password


class UserNameSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str


class MemberCreateSchema(UserNameSchema):
    role: Role = "viewer"


class MemberSchema(UserNameSchema):
    role: Role


class Token(BaseModel):
    access_token: str
    token_type: str


class ProjectCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "name": "Mnich",
                "description": "Reconstruction of UHP history",
            }
        },
    )

    name: Name
    description: str = ""


class ProjectSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None


class SampleCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "name": "SX17W",
                "description": "mylonite",
            }
        },
    )

    name: Name
    description: str = ""
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    locality: str | None = None
    lithology: str | None = None
    igsn: Annotated[str, Field(max_length=64)] | None = None


class SampleSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    locality: str | None = None
    lithology: str | None = None
    igsn: str | None = None


class SpotCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "label": "pl-1",
                "mineral": "Pl",
                "values": {
                    "SiO2": 65.9,
                    "Al2O3": 19.45,
                    "Fe2O3": 1.03,
                    "CaO": 0.61,
                    "Na2O": 7.12,
                    "K2O": 6.2,
                },
            }
        },
    )

    label: Name
    mineral: Mineral = None
    values: dict[str, InputValue]
    meta: ColumnMetaSchema | None = None
    session_id: int | None = None
    x: Coordinate | None = None
    y: Coordinate | None = None
    z: Coordinate | None = None


class SpotSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    mineral: str | None = None
    values: dict[str, Value]
    meta: ColumnMetaSchema | None = None
    session_id: int | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None


class BulkCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "label": "sp-1",
                "values": {
                    "Na2O": 4.891811,
                    "MgO": 0.254737,
                    "Al2O3": 14.71383,
                    "SiO2": 64.95177,
                    "K2O": 1.915395,
                    "CaO": 1.360331,
                    "TiO2": 0.1688591,
                    "MnO": 0.03100058,
                    "FeO": 1.413152,
                },
            }
        },
    )

    label: Name
    values: dict[str, InputValue]
    meta: ColumnMetaSchema | None = None
    session_id: int | None = None


class BulkSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    values: dict[str, Value]
    meta: ColumnMetaSchema | None = None
    session_id: int | None = None


class ProfileCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={"example": {"label": "profile-1", "mineral": "Grt"}},
    )

    label: Name
    mineral: ProfileMineral
    session_id: int | None = None


class ProfileSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    mineral: str | None = None
    session_id: int | None = None


class ProfileSpotCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "index": 6,
                "values": {
                    "Na2O": 0.052,
                    "P2O5": 0.061,
                    "Al2O3": 21.077,
                    "CaO": 10.325,
                    "FeO": 28.608,
                    "MnO": 0.945,
                    "TiO2": 0.07,
                    "SiO2": 38.071,
                    "MgO": 1.033,
                },
            }
        },
    )

    index: int
    values: dict[str, InputValue]
    meta: ColumnMetaSchema | None = None
    x: Coordinate | None = None
    y: Coordinate | None = None
    z: Coordinate | None = None
    distance: Distance | None = None


class ProfileSpotSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    index: int
    values: dict[str, Value]
    meta: ColumnMetaSchema | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    distance: float | None = None


class AnalysisSchema(ProvenanceSchema):
    """A spot or a profile spot, with what it takes from sample and profile."""

    kind: Literal["spot", "profile"]
    id: int
    sample_id: int
    sample_name: str
    profile_id: int | None = None
    label: str
    mineral: str | None = None
    index: int | None = None
    session_id: int | None = None
    values: dict[str, Value]
    meta: ColumnMetaSchema | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    distance: float | None = None
