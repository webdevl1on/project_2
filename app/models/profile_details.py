"""Issued assets, appearance and other questionnaire facts. Nothing is inferred or copied."""
from datetime import date
from sqlalchemy import (Boolean, CheckConstraint, Date, Float, ForeignKey, ForeignKeyConstraint,
                        Index, Integer, String, UniqueConstraint, text)
from sqlalchemy.orm import Mapped, mapped_column, validates
from app.database.base import Base
from app.models.profile_records import MODELS as BASE_MODELS
from app.models.staff import SystemTimestamps, exact_date

def _answer(name):
    return CheckConstraint(f"{name} IN ('yes','no','unknown')", name='profile_' + name + '_answer')


def _range(name, low, high):
    return CheckConstraint(f'{name} IS NULL OR {name} BETWEEN {low} AND {high}', name='appearance_' + name)


class ListRecord(SystemTimestamps):
    """Several records per person; a mistaken one is hidden, never deleted."""
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey('persons.person_id'), index=True)
    is_removed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))


class SingleRecord(SystemTimestamps):
    """At most one record per person."""
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey('persons.person_id'), unique=True)


class PersonAsset(ListRecord, Base):
    __tablename__ = 'person_assets'
    kind: Mapped[str] = mapped_column(String(200))
    number: Mapped[str] = mapped_column(String(100))
    issued_on: Mapped[date | None] = mapped_column(Date)
    returned_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(1000))
    __table_args__ = (
        CheckConstraint('length(trim(kind)) > 0 AND length(trim(number)) > 0', name='person_asset_identity'),
        CheckConstraint('returned_on IS NULL OR issued_on IS NULL OR returned_on >= issued_on', name='person_asset_dates'),
        Index('person_asset_number', 'number'),
    )

    @validates('issued_on', 'returned_on')
    def validate_date(self, key, value):
        return exact_date(value, False)


class PersonVehicle(ListRecord, Base):
    __tablename__ = 'person_vehicles'
    brand: Mapped[str] = mapped_column(String(200))
    plate_number: Mapped[str | None] = mapped_column(String(50))
    note: Mapped[str | None] = mapped_column(String(1000))
    __table_args__ = (CheckConstraint('length(trim(brand)) > 0', name='person_vehicle_brand'),)


class PersonImei(ListRecord, Base):
    __tablename__ = 'person_imeis'
    imei: Mapped[str] = mapped_column(String(15))
    note: Mapped[str | None] = mapped_column(String(1000))
    __table_args__ = (
        CheckConstraint('length(imei) = 15', name='person_imei_length'),
        Index('person_imei_current', 'person_id', 'imei', unique=True,
              sqlite_where=text('is_removed = false'), postgresql_where=text('is_removed = false')),
        Index('person_imei_value', 'imei'),
    )


class PersonLanguage(ListRecord, Base):
    __tablename__ = 'person_languages'
    language: Mapped[str] = mapped_column(String(100))
    level: Mapped[str | None] = mapped_column(String(20))
    __table_args__ = (
        CheckConstraint('length(trim(language)) > 0', name='person_language_name'),
        CheckConstraint("level IS NULL OR level IN ('native','fluent','intermediate','beginner')", name='person_language_level'),
    )


class PersonAdditional(SingleRecord, Base):
    __tablename__ = 'person_additional'
    army_id: Mapped[str | None] = mapped_column(String(100))
    personal_weapon: Mapped[str] = mapped_column(String(10), default='unknown')
    personal_weapon_note: Mapped[str | None] = mapped_column(String(1000))
    __table_args__ = (_answer('personal_weapon'),)


class PersonRelativesAbroad(SingleRecord, Base):
    __tablename__ = 'person_relatives_abroad'
    relatives_abroad: Mapped[str] = mapped_column(String(10), default='unknown')
    note: Mapped[str | None] = mapped_column(String(1000))
    __table_args__ = (_answer('relatives_abroad'),)


class PersonReligion(SingleRecord, Base):
    __tablename__ = 'person_religion'
    religion: Mapped[str | None] = mapped_column(String(200))  # Empty after a deliberate clearing.


class PersonAppearance(SingleRecord, Base):
    __tablename__ = 'person_appearance'
    measured_on: Mapped[date | None] = mapped_column(Date)
    height_cm: Mapped[float | None] = mapped_column(Float)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    build: Mapped[str | None] = mapped_column(String(100))
    size_top: Mapped[str | None] = mapped_column(String(30))
    size_bottom: Mapped[str | None] = mapped_column(String(30))
    chest_cm: Mapped[float | None] = mapped_column(Float)
    waist_cm: Mapped[float | None] = mapped_column(Float)
    hips_cm: Mapped[float | None] = mapped_column(Float)
    collar_size: Mapped[str | None] = mapped_column(String(30))
    head_cm: Mapped[float | None] = mapped_column(Float)
    shoe_size: Mapped[str | None] = mapped_column(String(30))
    foot_length_cm: Mapped[float | None] = mapped_column(Float)
    foot_width: Mapped[str | None] = mapped_column(String(30))
    glove_size: Mapped[str | None] = mapped_column(String(30))
    dominant_hand: Mapped[str | None] = mapped_column(String(10))
    eye_color: Mapped[str | None] = mapped_column(String(100))
    hair_color: Mapped[str | None] = mapped_column(String(100))
    piercing: Mapped[str | None] = mapped_column(String(500))
    general_description: Mapped[str | None] = mapped_column(String(4000))
    __table_args__ = (
        CheckConstraint("dominant_hand IS NULL OR dominant_hand IN ('right','left')", name='appearance_hand'),
        _range('height_cm', 100, 250), _range('weight_kg', 30, 300), _range('chest_cm', 50, 200),
        _range('waist_cm', 40, 200), _range('hips_cm', 50, 200), _range('head_cm', 40, 75),
        _range('foot_length_cm', 15, 40),
    )

    @validates('measured_on')
    def validate_date(self, key, value):
        return exact_date(value, False)


class PersonMark(ListRecord, Base):
    """Tattoos, scars, birthmarks and other distinctive marks, each with its own photographs."""
    __tablename__ = 'person_marks'
    kind: Mapped[str] = mapped_column(String(20))
    body_place: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(String(2000))
    __table_args__ = (
        UniqueConstraint('id', 'person_id', name='person_mark_owner'),
        CheckConstraint("kind IN ('tattoo','scar','birthmark','other')", name='person_mark_kind'),
        CheckConstraint('length(trim(body_place)) > 0', name='person_mark_place'),
    )


class PersonMarkPhoto(SystemTimestamps, Base):
    """Metadata only: bytes live in the same private storage as document copies."""
    __tablename__ = 'person_mark_photos'
    id: Mapped[int] = mapped_column(primary_key=True)
    mark_id: Mapped[int] = mapped_column(Integer, index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey('persons.person_id'), index=True)
    storage_key: Mapped[str] = mapped_column(String(64), unique=True)
    original_name: Mapped[str] = mapped_column(String(250))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    is_removed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))
    __table_args__ = (
        ForeignKeyConstraint(['mark_id', 'person_id'], ['person_marks.id', 'person_marks.person_id'], name='person_mark_photo_owner'),
        CheckConstraint('size > 0', name='person_mark_photo_size'),
        CheckConstraint("content_type IN ('image/jpeg','image/png')", name='person_mark_photo_type'),
    )


NEW_MODELS = {
    'assets': PersonAsset, 'vehicles': PersonVehicle, 'imei': PersonImei, 'languages': PersonLanguage,
    'additional': PersonAdditional, 'abroad': PersonRelativesAbroad, 'religion': PersonReligion,
    'appearance': PersonAppearance, 'marks': PersonMark,
}
MODELS = {**BASE_MODELS, **NEW_MODELS}
NEW_TABLE_NAMES = {model.__tablename__ for model in NEW_MODELS.values()} | {PersonMarkPhoto.__tablename__}
