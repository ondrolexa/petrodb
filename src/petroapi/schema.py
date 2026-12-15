from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

# Numbers, also as numeric strings; JSONB cannot store NaN or infinity
Number = Annotated[float, Field(allow_inf_nan=False)]
Uncertainty = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Correlation = Annotated[float, Field(ge=-1, le=1)]

# Names and labels are String(32) columns
Name = Annotated[str, Field(max_length=32)]

LongName = Annotated[str, Field(max_length=64)]

Coordinate = Annotated[float, Field(allow_inf_nan=False)]
Distance = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
# the routers turn names into symbols, see petroapi.minerals
Mineral = Annotated[str | None, AfterValidator(lambda v: (v or "").strip() or None)]
# the routers turn names into symbols, see petroapi.minerals
Mineral = Annotated[str | None, AfterValidator(lambda v: (v or "").strip() or None)]

Role = Literal["owner", "editor", "viewer"]
Password = Annotated[str, Field(min_length=12)]


Unit = Literal["wt%", "ppm", "ppb", "ppt", "fraction"]
DetectionLimit = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Method = Literal[
    "EMPA", "SEM-EDS", "LA-ICP-MS", "SIMS", "TIMS", "ICP-MS", "XRF", "other"
]
Quantity = Literal["concentration", "ratio", "age", "other"]
Kind = Literal["spot", "profile", "bulk"]
Quality = Literal["ok", "suspect", "rejected"]
Setting = Literal[
    "matrix",
    "inclusion",
    "corona",
    "symplectite",
    "pseudomorph",
    "overgrowth",
    "vein",
    "other",
]


class ColumnMetaSchema(BaseModel):
    """Units, detection limits and methods of measured columns, by name."""

    units: dict[str, Unit] = {}
    detection_limits: dict[str, DetectionLimit] = {}
    methods: dict[str, str] = {}


class ProvenanceSchema(BaseModel):
    created_at: datetime | None = None
    updated_at: datetime | None = None
    created_by: str | None = None


class ChannelSchema(BaseModel):
    """A measured column of an analytical session."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    quantity: Quantity = "concentration"
    unit: Unit | None = None
    detection_limit: DetectionLimit | None = None
    method: str | None = None
    standard: str | None = None
    isotope: Annotated[str, Field(max_length=16)] | None = None


class SessionCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "name": "2026-03-12",
                "analysis_date": "2026-03-12",
                "method": "EMPA",
                "instrument": "JEOL JXA-8530F",
                "conditions": {"accelerating_voltage_kV": 15, "beam_current_nA": 20},
                "channels": [
                    {"name": "SiO2", "unit": "wt%"},
                    {"name": "Cr", "unit": "ppm", "detection_limit": 120},
                ],
            }
        },
    )

    name: Name
    analysis_date: date | None = None
    method: Method | None = None
    instrument: str | None = None
    laboratory: str | None = None
    analyst: str | None = None
    comment: str | None = None
    conditions: dict | None = None
    channels: list[ChannelSchema] = []

    @field_validator("channels")
    @classmethod
    def unique_channels(cls, channels: list[ChannelSchema]) -> list[ChannelSchema]:
        if len({c.name for c in channels}) != len(channels):
            raise ValueError("channel names must be unique")
        return channels


class SessionSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    analysis_date: date | None = None
    method: str | None = None
    instrument: str | None = None
    laboratory: str | None = None
    analyst: str | None = None
    comment: str | None = None
    conditions: dict | None = None
    channels: list[ChannelSchema] = []


class ImportCreateSchema(BaseModel):
    session_id: int | None = None
    filename: str | None = None
    sha256: Annotated[str, Field(pattern="^[0-9a-f]{64}$")] | None = None
    reader: str | None = None
    reader_version: str | None = None
    source: dict | None = None


class ImportSchema(ImportCreateSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    imported_at: datetime
    # earlier imports of the same file
    duplicate_of: list[int] = []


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


FileKind = Literal["bse", "xray_map", "photomicrograph", "scan", "report"]
PixelSize = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class FileUpdateSchema(BaseModel):
    """What can be said about a file. Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    kind: FileKind | None = None
    sample_id: int | None = None
    session_id: int | None = None
    element: Annotated[str, Field(max_length=16)] | None = None
    pixel_size_um: PixelSize | None = None
    origin_x_um: Number | None = None
    origin_y_um: Number | None = None
    rotation_deg: Number | None = None
    comment: str | None = None


class FileSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sample_id: int | None = None
    session_id: int | None = None
    kind: FileKind
    filename: str
    sha256: str
    size: int
    media_type: str | None = None
    element: str | None = None
    pixel_size_um: float | None = None
    origin_x_um: float | None = None
    origin_y_um: float | None = None
    rotation_deg: float | None = None
    comment: str | None = None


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
    elevation_m: Number | None = None
    locality: str | None = None
    unit: str | None = None
    lithology: str | None = None
    igsn: Annotated[str, Field(max_length=64)] | None = None
    collected_on: date | None = None
    collector: str | None = None
    is_reference: bool = False
    extra: dict | None = None


class SampleSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    elevation_m: float | None = None
    locality: str | None = None
    unit: str | None = None
    lithology: str | None = None
    igsn: str | None = None
    collected_on: date | None = None
    collector: str | None = None
    is_reference: bool = False
    extra: dict | None = None


class GrainCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "label": "grt1",
                "mineral": "Grt",
                "setting": "matrix",
            }
        },
    )

    label: LongName
    mineral: Mineral = None
    setting: Setting | None = None
    host_grain_id: int | None = None
    host_mineral: Mineral = None
    generation: Name | None = None
    description: str | None = None


class GrainSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    mineral: str | None = None
    setting: str | None = None
    host_grain_id: int | None = None
    host_mineral: str | None = None
    generation: str | None = None
    description: str | None = None


class ProfileCreateSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={"example": {"label": "profile-1"}},
    )

    label: Name
    grain_id: int | None = None
    comment: str | None = None


class ProfileSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    grain_id: int | None = None
    comment: str | None = None
    # the minerals of its points
    minerals: list[str] = []


class AnalysisFields(BaseModel):
    """What an analysis holds besides its identity."""

    mineral: Mineral = None
    grain_id: int | None = None
    distance: Distance | None = None
    x: Coordinate | None = None
    y: Coordinate | None = None
    z: Coordinate | None = None
    session_id: int | None = None
    import_id: int | None = None
    point_no: int | None = None
    analysed_at: datetime | None = None
    quality: Quality = "ok"
    comment: str | None = None
    uncertainties: dict[str, Uncertainty] | None = None
    below_dl: dict[str, DetectionLimit | None] | None = None
    correlations: dict[str, Correlation] | None = None
    reported_total: Number | None = None
    overrides: ColumnMetaSchema | None = None
    extra: dict | None = None


class AnalysisCreateSchema(AnalysisFields):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "kind": "spot",
                "label": "pl-1",
                "mineral": "Pl",
                "values": {"SiO2": 65.9, "Al2O3": 19.45, "CaO": 0.61, "Na2O": 7.12},
                "below_dl": {"BaO": 0.02},
            }
        },
    )

    kind: Kind
    label: LongName | None = None
    profile_id: int | None = None
    point_index: int | None = None
    values: dict[str, Number]

    @model_validator(mode="after")
    def check_kind(self):
        on_profile = self.kind == "profile"
        if (self.profile_id is not None) != on_profile or (
            self.point_index is not None
        ) != on_profile:
            raise ValueError("profile_id and point_index go with kind 'profile' only")
        if not on_profile and not self.label:
            raise ValueError(f"a {self.kind} needs a label")
        return self


class AnalysisUpdateSchema(AnalysisFields):
    """Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    label: LongName | None = None
    point_index: int | None = None
    values: dict[str, Number] | None = None


class AnalysisSchema(ProvenanceSchema):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sample_id: int
    sample_name: str = ""
    kind: Kind
    label: str | None = None
    mineral: str | None = None
    grain_id: int | None = None
    profile_id: int | None = None
    profile_label: str | None = None
    point_index: int | None = None
    distance: float | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    session_id: int | None = None
    import_id: int | None = None
    point_no: int | None = None
    analysed_at: datetime | None = None
    quality: str = "ok"
    comment: str | None = None
    values: dict[str, float]
    uncertainties: dict[str, float] | None = None
    below_dl: dict[str, float | None] | None = None
    correlations: dict[str, float] | None = None
    reported_total: float | None = None
    overrides: ColumnMetaSchema | None = None
    extra: dict | None = None


class AnalysisPageSchema(BaseModel):
    items: list[AnalysisSchema]
    # the sessions the items point to
    sessions: list[SessionSchema]
    # pass as `after` to get the following page, null on the last one
    next: str | None = None
