"""Optional ШПК, ВОС and tariff grade across validation, both imports and corrections."""
from datetime import date as D, datetime
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.models import Position
from app.services import organization, organization_excel, organization_import
from app.services.staff_import import import_version, preview_import, read_positions
from app.services.staff_service import StaffService
from app.table_fields import FIELDS
from app.validators.position_validator import POSITION_ATTRIBUTES, POSITION_FIELDS, POSITION_REQUIRED, validate_position
from tests.access_helpers import legacy_user

ON = D(2026, 1, 1)
BASE = [1, "pos-1", "1 ВзвТ", "Оператор БпЛА", *["Оператор"] * 7]


def excel(header, *rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "positions"
    sheet.append(header)
    sheet.append(["пояснення"])
    for row in rows:
        sheet.append(row)
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def values(**extra):
    return {**dict(zip(POSITION_ATTRIBUTES, BASE)), **extra}


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as session:
        yield session
    engine.dispose()


def test_abbreviations_survive_and_plain_words_are_lowered():
    row = validate_position(values(unit_short="  1  ВзвТ ", name_short="Заступник Командира з ОС", name_nominative="КОМАНДИР РОТИ"))
    assert row["unit_short"] == "1 ВзвТ"
    assert row["name_short"] == "заступник командира з ОС"
    assert row["name_nominative"] == "командир роти"
    assert set(row) == set(POSITION_ATTRIBUTES)


@pytest.mark.parametrize("raw,stored", [
    ((" Старший  Солдат ", "001234а", "5"), ("старший солдат", "001234А", "5")),
    (("солдат", 100915.0, 12.0), ("солдат", "100915", "12")),
    (("солдат", None, " 5 / 2 "), ("солдат", None, "5/2")),
    (("", " ", None), (None, None, None)),
])
def test_details_are_normalized(raw, stored):
    row = validate_position(values(**dict(zip(("shpk", "vos", "tariff"), raw))))
    assert (row["shpk"], row["vos"], row["tariff"]) == stored


@pytest.mark.parametrize("extra,message", [
    ({"tariff": datetime(2027, 2, 5)}, "Тарифний розряд: Excel перетворив"),
    ({"vos": datetime(2027, 2, 5)}, "ВОС: Excel перетворив"),
    ({"tariff": "5" * 21}, "до 20 символів"),
])
def test_invalid_details_are_reported(extra, message):
    with pytest.raises(ValueError, match=message):
        validate_position(values(**extra))


def test_date_cell_is_reported_by_both_imports():
    row = [*BASE, "солдат", "100", datetime(2027, 2, 5)]
    plain = read_positions(BytesIO(excel(list(POSITION_FIELDS), row)))
    scoped = organization_excel.read_positions(excel(["parent", *POSITION_FIELDS], ["Рота", *row]), "Рота")
    assert all(any("Excel перетворив" in text for text in result["errors"]) for result in (plain, scoped))


def test_plain_import_accepts_ukrainian_headers_and_warns(db):
    content = excel([*POSITION_ATTRIBUTES, "ШПК", "ВОС", "Тариф", "оклад"],
                    [*BASE, "Солдат", "100А", "5/2", 1], [2, *BASE[1:], "солдат", None, None, 1])
    prepared = preview_import(db, BytesIO(content), None, "Перша", ON, None, True)
    assert not prepared["errors"]
    assert any("оклад" in text for text in prepared["warnings"])
    assert any("ВОС не заповнено, кількість посад: 1 (№ 2)" in text for text in prepared["warnings"])
    version = import_version(db, prepared, "key")
    rows = list(db.scalars(select(Position).where(Position.staff_version_id == version).order_by(Position.position_number)))
    assert [(p.shpk, p.vos, p.tariff) for p in rows] == [("солдат", "100А", "5/2"), ("солдат", None, None)]
    assert (rows[0].unit_short, rows[0].name_short) == ("1 ВзвТ", "оператор БпЛА")


def test_previous_format_is_still_accepted():
    parsed = read_positions(BytesIO(excel(list(POSITION_ATTRIBUTES), BASE)))
    assert not parsed["errors"] and len(parsed["warnings"]) == 1
    assert parsed["positions"][0]["tariff"] is None


def test_scoped_import_correction_and_withdrawal_preserve_details(db):
    actor = legacy_user(db, "test-admin", "Admin", "synthetic-password", "admin")
    company = organization.OrganizationService.create(db, actor, "company", "Рота", D(2020, 1, 1))
    header = ["parent", *POSITION_FIELDS]

    def run(head, row, mode, **confirm):
        prepared = organization_import.preview(db, actor, excel(head, row), company, mode, ON, name="Штат")
        assert not prepared["errors"]
        key = organization_import.confirm(db, actor, prepared, [3], **confirm)
        db.expire_all()
        return prepared, key

    run(header, ["Рота", *BASE, "солдат", "100А", 3], "official")
    position = db.scalar(select(Position))
    assert (position.shpk, position.vos, position.tariff) == ("солдат", "100А", "3")

    prepared, key = run(header, ["Рота", *BASE, "сержант", None, 7], "correct", reason="Уточнення", confirm_removal=True)
    assert set(prepared["rows"][0]["diff"]) == {"shpk", "vos", "tariff"}
    assert (position.shpk, position.vos, position.tariff) == ("сержант", None, "7")
    organization_import.withdrawal(db, actor, key, "Повернення")
    db.expire_all()
    assert (position.shpk, position.vos, position.tariff) == ("солдат", "100А", "3")

    short = ["parent", *POSITION_ATTRIBUTES]
    prepared = organization_import.preview(db, actor, excel(short, ["Рота", *BASE]), company, "correct", ON)
    assert prepared["rows"][0]["status"] == "unchanged"

    coded = [BASE[0], *BASE[2:]]
    prepared = organization_import.preview(db, actor, excel(["parent", *POSITION_REQUIRED], ["Рота", *coded]), company, "correct", ON)
    assert prepared["rows"][0]["status"] == "unchanged" and position.code == "POS-1"
    prepared = organization_import.preview(db, actor, excel(["parent", *POSITION_REQUIRED], ["Рота", 2, *coded[1:]]), company, "add", ON)
    organization_import.confirm(db, actor, prepared, [3])
    assert db.scalar(select(Position.code).where(Position.position_number == 2)) == "POS-002"


def test_correction_form(db):
    prepared = preview_import(db, BytesIO(excel([*POSITION_FIELDS], [*BASE, "солдат", "100", 3])), None, "Перша", ON, None, True)
    import_version(db, prepared, "key")
    position = db.scalar(select(Position))
    StaffService.correct_position(db, position.position_id, position.revision, {"shpk": "", "tariff": "9"})
    db.expire_all()
    assert (position.shpk, position.vos, position.tariff) == (None, "100", "9")


def test_template_and_table_columns():
    sheet = load_workbook(BytesIO(organization_excel.empty_template(1)))["positions"]
    header = [cell.value for cell in sheet[1]]
    assert header[-3:] == ["shpk", "vos", "tariff"]
    assert [cell.value for cell in sheet[2]][-3:] == ["ШПК", "ВОС", "Тарифний розряд"]
    assert sheet.column_dimensions["N"].number_format == sheet.column_dimensions["O"].number_format == "@" and "code" not in header and header[13] == "vos"
    assert [FIELDS[key].label for key in header[-3:]] == ["ШПК", "ВОС", "Тарифний розряд"]


def test_code_is_optional_in_plain_import():
    without = read_positions(BytesIO(excel(list(POSITION_REQUIRED), [BASE[0], *BASE[2:]])))
    blank = read_positions(BytesIO(excel(list(POSITION_ATTRIBUTES), [236, None, *BASE[2:]])))
    assert not without["errors"] and without["positions"][0]["code"] == "POS-001"
    assert not blank["errors"] and blank["positions"][0]["code"] == "POS-236"
