import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, JSON, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

DEFAULT_DAILY_LIKE_TARGET_MIN = 0
DEFAULT_DAILY_LIKE_TARGET_MAX = 2


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    multilogin_profile_id: Mapped[str] = mapped_column(String(255), nullable=False)
    multilogin_folder_id: Mapped[str] = mapped_column(String(255), nullable=False)
    timezone: Mapped[str] = mapped_column(String(50), default="UTC")
    active_window_start: Mapped[int] = mapped_column(Integer, default=9)
    active_window_end: Mapped[int] = mapped_column(Integer, default=17)
    active_days: Mapped[list] = mapped_column(
        JSON, default=["mon", "tue", "wed", "thu", "fri"]
    )
    daily_like_target_min: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_DAILY_LIKE_TARGET_MIN
    )
    daily_like_target_max: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_DAILY_LIKE_TARGET_MAX
    )
    persona_type: Mapped[str] = mapped_column(String(50), default="casual_browser")
    persona_config: Mapped[dict] = mapped_column(JSON, default=dict)
    warmup_week: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="active")
    persona_seed: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cooldown_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    quarantined_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_checkpoint_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now(), nullable=True
    )

    jobs = relationship("WarmupJob", back_populates="account", cascade="all, delete-orphan")
    action_logs = relationship("ActionLog", back_populates="account", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="account", cascade="all, delete-orphan")
