"""Add questionnaire details, mark photos and three document types. Existing rows stay as they are."""
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0016_profile_details"
down_revision = "0015_event_end_order"
branch_labels = depends_on = None

DOCUMENT_TYPES = (
    ("reserve_plus", "Резерв+"),
    ("vehicle_senior", "Свідоцтво старшого машини"),
    ("disability", "Підтвердження інвалідності"),
)


def _text(name, length, required=False):
    return sa.Column(name, sa.String(length), nullable=not required)


def _check(name, rule):
    return sa.CheckConstraint(rule, name=name)


def _table(name, *parts, single=False):
    person = sa.Column("person_id", sa.Integer(), sa.ForeignKey("persons.person_id"), nullable=False, unique=single)
    removed = [sa.Column("is_removed", sa.Boolean(), nullable=False, server_default=sa.text("false"))] if not single else []
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), primary_key=True),
        person,
        *parts,
        *removed,
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
    )
    if not single:
        op.create_index(f"ix_{name}_person_id", name, ["person_id"])


def _measure(name, low, high):
    return (
        sa.Column(name, sa.Float()),
        _check("appearance_" + name, f"{name} IS NULL OR {name} BETWEEN {low} AND {high}"),
    )


def upgrade():
    _table(
        "person_assets",
        _text("kind", 200, True), _text("number", 100, True),
        sa.Column("issued_on", sa.Date()), sa.Column("returned_on", sa.Date()), _text("note", 1000),
        _check("person_asset_identity", "length(trim(kind)) > 0 AND length(trim(number)) > 0"),
        _check("person_asset_dates", "returned_on IS NULL OR issued_on IS NULL OR returned_on >= issued_on"),
    )
    op.create_index("person_asset_number", "person_assets", ["number"])
    _table(
        "person_vehicles",
        _text("brand", 200, True), _text("plate_number", 50), _text("note", 1000),
        _check("person_vehicle_brand", "length(trim(brand)) > 0"),
    )
    _table(
        "person_imeis", _text("imei", 15, True), _text("note", 1000),
        _check("person_imei_length", "length(imei) = 15"),
    )
    op.create_index("person_imei_value", "person_imeis", ["imei"])
    op.create_index("person_imei_current", "person_imeis", ["person_id", "imei"], unique=True,
                    postgresql_where=sa.text("is_removed = false"))
    _table(
        "person_languages", _text("language", 100, True), _text("level", 20),
        _check("person_language_name", "length(trim(language)) > 0"),
        _check("person_language_level", "level IS NULL OR level IN ('native','fluent','intermediate','beginner')"),
    )
    _table(
        "person_additional",
        _text("army_id", 100), _text("personal_weapon", 10, True), _text("personal_weapon_note", 1000),
        _check("profile_personal_weapon_answer", "personal_weapon IN ('yes','no','unknown')"), single=True,
    )
    _table(
        "person_relatives_abroad", _text("relatives_abroad", 10, True), _text("note", 1000),
        _check("profile_relatives_abroad_answer", "relatives_abroad IN ('yes','no','unknown')"), single=True,
    )
    _table("person_religion", _text("religion", 200), single=True)
    _table(
        "person_appearance",
        sa.Column("measured_on", sa.Date()),
        *_measure("height_cm", 100, 250), *_measure("weight_kg", 30, 300), _text("build", 100),
        _text("size_top", 30), _text("size_bottom", 30),
        *_measure("chest_cm", 50, 200), *_measure("waist_cm", 40, 200), *_measure("hips_cm", 50, 200),
        _text("collar_size", 30), *_measure("head_cm", 40, 75), _text("shoe_size", 30),
        *_measure("foot_length_cm", 15, 40), _text("foot_width", 30), _text("glove_size", 30),
        _text("dominant_hand", 10), _text("eye_color", 100), _text("hair_color", 100), _text("piercing", 500),
        _text("general_description", 4000),
        _check("appearance_hand", "dominant_hand IS NULL OR dominant_hand IN ('right','left')"), single=True,
    )
    _table(
        "person_marks", _text("kind", 20, True), _text("body_place", 300, True), _text("description", 2000),
        sa.UniqueConstraint("id", "person_id", name="person_mark_owner"),
        _check("person_mark_kind", "kind IN ('tattoo','scar','birthmark','other')"),
        _check("person_mark_place", "length(trim(body_place)) > 0"),
    )
    _table(
        "person_mark_photos",
        sa.Column("mark_id", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(64), nullable=False, unique=True),
        _text("original_name", 250, True), _text("content_type", 100, True),
        sa.Column("size", sa.Integer(), nullable=False), _text("sha256", 64, True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["mark_id", "person_id"], ["person_marks.id", "person_marks.person_id"],
                                name="person_mark_photo_owner"),
        _check("person_mark_photo_size", "size > 0"),
        _check("person_mark_photo_type", "content_type IN ('image/jpeg','image/png')"),
    )
    op.create_index("ix_person_mark_photos_mark_id", "person_mark_photos", ["mark_id"])

    types = sa.table("document_types", sa.column("code"), sa.column("name"), sa.column("is_primary"),
                     sa.column("schema_key"), sa.column("is_active"), sa.column("created_at"),
                     sa.column("updated_at"), sa.column("revision"))
    present = set(op.get_bind().scalars(sa.select(types.c.code)))
    now = datetime.now(UTC).replace(tzinfo=None)
    rows = [{"code": code, "name": name, "is_primary": False, "schema_key": code, "is_active": True,
             "created_at": now, "updated_at": now, "revision": 1}
            for code, name in DOCUMENT_TYPES if code not in present]
    if rows:
        op.bulk_insert(types, rows)


def downgrade():
    raise RuntimeError("Preserve questionnaire details. Restore a verified backup in isolation.")
