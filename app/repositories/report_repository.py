"""Persistence queries for reports. Transactions are owned by the service."""

from sqlalchemy import select

from app.database.locking import locked_get
from app.models import Position, Rank, ReportActing, ReportLayout, ReportOfficial


def layouts(db):
    return db.scalars(
        select(ReportLayout)
        .where(ReportLayout.is_active)
        .order_by(ReportLayout.normalized_name)
    ).all()


def officials(db):
    return db.scalars(
        select(ReportOfficial).order_by(
            ReportOfficial.name_nominative, ReportOfficial.id
        )
    ).all()


def ranks(db):
    return db.scalars(select(Rank).order_by(Rank.rank_id)).all()


def current(db):
    return db.scalars(
        select(ReportActing)
        .where(ReportActing.ended_at.is_(None))
        .order_by(ReportActing.id)
    ).all()


def lock_target(db, source, key):
    # The target survives a vacancy and serializes changes even before the first appointment.
    target = locked_get(db, Position if source == "staff" else ReportOfficial, key)
    if target is None:
        raise ValueError("Посаду не знайдено.")
    column = ReportActing.position_id if source == "staff" else ReportActing.office_id
    return db.scalars(
        select(ReportActing)
        .where(column == key, ReportActing.ended_at.is_(None))
        .with_for_update()
    ).one_or_none()
