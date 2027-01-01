"""Report settings. Completed reports and one-off selections are never persisted."""

from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.database.base import Base
from app.models.staff import SystemTimestamps


class ReportLayout(SystemTimestamps, Base):
    __tablename__ = "report_layouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    normalized_name: Mapped[str] = mapped_column(String(480))
    layout: Mapped[dict] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(default=True)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        UniqueConstraint("normalized_name", name="report_layout_name"),
        CheckConstraint(
            "length(trim(name)) > 0 AND revision > 0", name="report_layout_valid"
        ),
    )

    @validates("name")
    def normalize(self, key, name):
        self.normalized_name = name.strip().casefold()
        return name.strip()


class ReportOfficial(SystemTimestamps, Base):
    __tablename__ = "report_officials"
    id: Mapped[int] = mapped_column(primary_key=True)
    name_nominative: Mapped[str] = mapped_column(String(500))
    name_dative: Mapped[str] = mapped_column(String(500))
    name_genitive: Mapped[str] = mapped_column(String(500))
    rank_id: Mapped[int | None] = mapped_column(ForeignKey("ranks.rank_id"))
    surname: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str | None] = mapped_column(String(100))
    patronymic: Mapped[str | None] = mapped_column(String(100))
    sex: Mapped[str | None] = mapped_column(String(6))
    manual_forms: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(default=True)
    holder_version: Mapped[int] = mapped_column(default=1)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        CheckConstraint(
            "(rank_id IS NULL AND surname IS NULL AND name IS NULL AND patronymic IS NULL AND sex IS NULL) OR "
            "(rank_id IS NOT NULL AND surname IS NOT NULL AND name IS NOT NULL AND sex IS NOT NULL AND sex IN ('male','female'))",
            name="report_official_holder",
        ),
    )


class ReportActing(Base):
    __tablename__ = "report_acting"
    id: Mapped[int] = mapped_column(primary_key=True)
    position_id: Mapped[int | None] = mapped_column(ForeignKey("positions.position_id"))
    office_id: Mapped[int | None] = mapped_column(ForeignKey("report_officials.id"))
    person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.person_id"))
    official_id: Mapped[int | None] = mapped_column(ForeignKey("report_officials.id"))
    holder_version: Mapped[int | None]
    started_at: Mapped[datetime]
    started_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    ended_at: Mapped[datetime | None]
    ended_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        CheckConstraint(
            "(position_id IS NULL) <> (office_id IS NULL)", name="report_acting_target"
        ),
        CheckConstraint(
            "(person_id IS NULL) <> (official_id IS NULL) AND (official_id IS NULL) = (holder_version IS NULL)",
            name="report_acting_holder",
        ),
        CheckConstraint("office_id <> official_id", name="report_acting_other"),
        CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)", name="report_acting_closed"
        ),
        Index(
            "report_one_acting_staff",
            "position_id",
            unique=True,
            sqlite_where=text("ended_at IS NULL"),
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index(
            "report_one_acting_directory",
            "office_id",
            unique=True,
            sqlite_where=text("ended_at IS NULL"),
            postgresql_where=text("ended_at IS NULL"),
        ),
    )
