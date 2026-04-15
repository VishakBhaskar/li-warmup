from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.account import (
    DEFAULT_DAILY_LIKE_TARGET_MAX,
    DEFAULT_DAILY_LIKE_TARGET_MIN,
)
from app.services.personas import DEFAULT_PERSONA_TYPE, list_persona_types


def _validate_like_target_value(value: int | None) -> int | None:
    if value is None:
        return value
    if value < 0:
        raise ValueError("Daily like target values must be non-negative")
    return value


def _validate_like_target_range(min_value: int | None, max_value: int | None) -> None:
    if min_value is None or max_value is None:
        return
    if min_value > max_value:
        raise ValueError("Daily like target min must be less than or equal to max")


class AccountCreate(BaseModel):
    name: str
    email: str
    multilogin_profile_id: str
    multilogin_folder_id: str
    timezone: str = "UTC"
    active_window_start: int = 9
    active_window_end: int = 17
    active_days: list[str] = ["mon", "tue", "wed", "thu", "fri"]
    daily_like_target_min: int = DEFAULT_DAILY_LIKE_TARGET_MIN
    daily_like_target_max: int = DEFAULT_DAILY_LIKE_TARGET_MAX
    persona_type: str = DEFAULT_PERSONA_TYPE

    @field_validator("persona_type")
    @classmethod
    def validate_persona_type(cls, value: str) -> str:
        if value not in list_persona_types():
            raise ValueError("Invalid persona type")
        return value

    @field_validator("active_window_start", "active_window_end")
    @classmethod
    def validate_window(cls, value: int) -> int:
        if value < 0 or value > 23:
            raise ValueError("Window values must be between 0 and 23")
        return value

    @field_validator("active_days")
    @classmethod
    def validate_days(cls, value: list[str]) -> list[str]:
        allowed = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        if not value:
            raise ValueError("At least one active day is required")
        invalid = [day for day in value if day not in allowed]
        if invalid:
            raise ValueError(f"Invalid active day values: {', '.join(invalid)}")
        return value

    @field_validator("daily_like_target_min", "daily_like_target_max")
    @classmethod
    def validate_like_target(cls, value: int) -> int:
        result = _validate_like_target_value(value)
        assert result is not None
        return result

    @model_validator(mode="after")
    def validate_like_range(self) -> "AccountCreate":
        _validate_like_target_range(
            self.daily_like_target_min,
            self.daily_like_target_max,
        )
        return self


class AccountUpdate(BaseModel):
    name: str | None = None
    email: str | None = None
    multilogin_profile_id: str | None = None
    multilogin_folder_id: str | None = None
    timezone: str | None = None
    active_window_start: int | None = None
    active_window_end: int | None = None
    active_days: list[str] | None = None
    daily_like_target_min: int | None = None
    daily_like_target_max: int | None = None
    persona_type: str | None = None
    warmup_week: int | None = None
    status: str | None = None

    @field_validator("persona_type")
    @classmethod
    def validate_persona_type(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if value not in list_persona_types():
            raise ValueError("Invalid persona type")
        return value

    @field_validator("active_window_start", "active_window_end")
    @classmethod
    def validate_window(cls, value: int | None) -> int | None:
        if value is None:
            return value
        if value < 0 or value > 23:
            raise ValueError("Window values must be between 0 and 23")
        return value

    @field_validator("active_days")
    @classmethod
    def validate_days(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return value
        allowed = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        if not value:
            raise ValueError("At least one active day is required")
        invalid = [day for day in value if day not in allowed]
        if invalid:
            raise ValueError(f"Invalid active day values: {', '.join(invalid)}")
        return value

    @field_validator("daily_like_target_min", "daily_like_target_max")
    @classmethod
    def validate_like_target(cls, value: int | None) -> int | None:
        return _validate_like_target_value(value)

    @model_validator(mode="after")
    def validate_like_range(self) -> "AccountUpdate":
        _validate_like_target_range(
            self.daily_like_target_min,
            self.daily_like_target_max,
        )
        return self


class AccountResponse(BaseModel):
    id: UUID
    name: str
    email: str
    multilogin_profile_id: str
    multilogin_folder_id: str
    timezone: str
    active_window_start: int
    active_window_end: int
    active_days: list[str]
    daily_like_target_min: int = DEFAULT_DAILY_LIKE_TARGET_MIN
    daily_like_target_max: int = DEFAULT_DAILY_LIKE_TARGET_MAX
    persona_type: str
    persona_config: dict = Field(default_factory=dict)
    warmup_week: int
    status: str
    persona_seed: str | None = None
    cooldown_until: datetime | None = None
    quarantined_until: datetime | None = None
    last_checkpoint_at: datetime | None = None
    consecutive_failures: int = 0
    safety_warnings: list[dict] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}
