"""Profile data for reports. All records are synthetic, in the isolated test database."""

from datetime import date

import pytest
from sqlalchemy import event, select

from app.models import (
    DocumentType,
    Passport,
    Person,
    PersonAddress,
    PersonContact,
    PersonDocument,
    PersonServiceBasis,
    TccOffice,
)
from app.models.access import AccessRule
from app.services import document_staff
from app.services.document_generator.catalog import (
    CATALOG,
    REGISTERS,
    Choice,
    ChoiceError,
)
from app.services.document_staff import (
    PROFILE_CATEGORIES,
    PROFILE_FIELDS,
    person_fields,
)
from tests.access_helpers import legacy_user


@pytest.fixture
def profile(db):
    person = Person(birth_year=1990, birth_month=2, tax_number="0000000001", personal_number="АА-000001")
    office = TccOffice(
        official_name="Установа з довідника", normalized_name="тест", type="city"
    )
    db.add_all([person, office])
    db.flush()
    pid = person.person_id
    db.add_all(
        [
            Passport(
                person_id=pid,
                passport_series="АА",
                passport_number="000003",
                passport_issued_by="Тест",
                passport_issued_year=2010,
                passport_issued_day=1,
            ),
            Passport(person_id=pid, passport_number="old", is_active=False),
            PersonAddress(
                person_id=pid,
                kind="actual",
                settlement_type="місто",
                settlement="Зразкове",
                street_type="вулиця",
                street="Тестова",
                house="1",
                note="Приховано",
            ),
            PersonAddress(
                person_id=pid, kind="actual", settlement="Історія", is_active=False
            ),
            PersonAddress(
                person_id=pid, kind="registration", settlement="Інше", note="Приховано"
            ),
            PersonAddress(
                person_id=pid, kind="correspondence", settlement="Листування"
            ),
            PersonServiceBasis(
                person_id=pid,
                service_type="mobilization",
                is_current=True,
                mobilization_date=date(2022, 3, 1),
                document_tcc_name="З документа",
                tcc_office_id=office.id,
            ),
            PersonServiceBasis(
                person_id=pid,
                service_type="mobilization",
                is_current=False,
                mobilization_date=date(2002, 1, 1),
                document_tcc_name="Історія",
            ),
        ]
    )
    for value, kind, active, primary in [
        ("002", "phone", True, False),
        ("001", "phone", True, True),
        ("003", "phone", True, False),
        ("004", "phone", False, False),
        ("mail@example.invalid", "email", True, True),
    ]:
        db.add(
            PersonContact(
                person_id=pid,
                contact_type=kind,
                value=value,
                normalized_value=value,
                is_active=active,
                is_primary=primary,
            )
        )
    db.commit()
    return pid


@pytest.fixture
def statements(db):
    sql = []

    def collect(conn, cursor, statement, *args):
        sql.append(statement.lower())

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", collect)
    try:
        yield sql
    finally:
        event.remove(engine, "before_cursor_execute", collect)


def test_profile_as_admin_and_render_every_source(db, profile, statements):
    admin = legacy_user(db, "reports_admin", "Admin", "synthetic-password", "admin")
    db.info["access_actor"] = admin
    statements.clear()
    result = person_fields(db, profile, PROFILE_FIELDS, role="Автор")
    expected = {
        "rank_short": "",
        "birth_date": "_.02.1990",
        "personal_number": "АА-000001",
        "tax_number": "0000000001",
        "passport": "АА 000003",
        "issued": "Тест, 01._.2010",
        "actual": "м. Зразкове, вул. Тестова, буд. 1",
        "registration": "Інше",
        "phones": "001, 002, 003",
        "mob_date": "01.03.2022",
        "tcc": "З документа",
    }
    assert result["values"] == {"Автор:" + k: v for k, v in expected.items()}
    assert result["warnings"].keys() == {"rank_short"}
    for code, value in expected.items():
        choice = Choice("Автор", code, "plain", "", "keep")
        assert next(choice.sources("A"))["key"] == "Автор:" + code
        if code == "rank_short":
            with pytest.raises(ChoiceError):
                choice.render("A", result["values"], False)
            assert choice.render("A", {"Автор:rank_short": "Вручну"}, False) == "Вручну"
        else:
            assert choice.render("A", result["values"], False) == value
        fmt = CATALOG[code]["formats"]["plain"]
        assert not fmt["cases"]
        letters = code in {"rank_short", "issued", "actual", "registration", "tcc"}
        assert fmt["registers"] == (list(REGISTERS) if letters else ["keep"])
    assert all(s.startswith("select") for s in statements)
    assert not db.new and not db.dirty and not db.deleted


def test_missing_and_fallback(db, profile):
    empty = Person()
    db.add(empty)
    db.flush()
    data = person_fields(db, empty.person_id, PROFILE_FIELDS)
    assert data["values"] == dict.fromkeys(PROFILE_FIELDS, "")
    for code in PROFILE_FIELDS:
        assert CATALOG[code]["label"] in data["warnings"][code]
    basis = (
        db.query(PersonServiceBasis).filter_by(person_id=profile, is_current=True).one()
    )
    basis.document_tcc_name = "  "
    passport = db.query(Passport).filter_by(person_id=profile, is_active=True).one()
    passport.passport_series = None
    passport.passport_issued_month = 9
    db.flush()
    assert person_fields(db, profile, {"tcc", "passport", "issued"})["values"] == {
        "tcc": "Установа з довідника",
        "passport": "000003",
        "issued": "Тест, 01.09.2010",
    }
    basis.is_current = False
    db.flush()
    assert person_fields(db, profile, {"tcc", "mob_date"})["values"] == {
        "mob_date": "",
        "tcc": "",
    }


def test_multiple_passports_keep_tax_and_archived_link_is_excluded(db, profile):
    duplicate = Passport(person_id=profile, passport_number="Другий")
    db.add(duplicate)
    db.flush()
    data = person_fields(db, profile, PROFILE_CATEGORIES["documents"])
    assert data["values"] == {"passport": "", "issued": "", "tax_number": "0000000001"}
    assert set(data["warnings"]) == {"passport", "issued"}
    assert all("Кілька чинних" in message for message in data["warnings"].values())
    kind = db.scalar(select(DocumentType.id).where(DocumentType.code == "passport"))
    db.add(
        PersonDocument(
            person_id=profile,
            document_type_id=kind,
            passport_id=duplicate.passport_id,
            is_current=False,
        )
    )
    db.flush()
    assert person_fields(db, profile, {"passport"})["values"] == {
        "passport": "АА 000003"
    }


def test_ambiguous_addresses_and_service_keep_unaffected_fields(
    db, profile, monkeypatch
):
    # The schema prevents duplicates. Simulate inconsistent results at the repository boundary.
    other = Person()
    db.add(other)
    db.flush()
    db.add(PersonAddress(person_id=other.person_id, kind="actual", settlement="Інше"))
    db.flush()
    rows = document_staff.personal_rows
    service = document_staff.service_rows
    monkeypatch.setattr(
        document_staff,
        "personal_rows",
        lambda db, pid, codes: (
            rows(db, pid, codes) + rows(db, other.person_id, {"actual"})
        ),
    )
    monkeypatch.setattr(
        document_staff, "service_rows", lambda *args: service(*args) * 2
    )
    data = person_fields(db, profile, {"actual", "registration", "mob_date", "tcc"})
    assert data["values"] == {
        "actual": "",
        "registration": "Інше",
        "mob_date": "",
        "tcc": "",
    }
    assert data["warnings"].keys() == {"actual", "mob_date", "tcc"}
    assert all("Кілька чинних" in message for message in data["warnings"].values())


@pytest.mark.parametrize("denied", PROFILE_CATEGORIES)
def test_denied_categories_are_not_queried(db, profile, denied, statements):
    admin = legacy_user(db, "reports_admin", "Admin", "synthetic-password", "admin")
    viewer = legacy_user(
        db, "reports_viewer", "Viewer", "synthetic-password", "viewer", actor_id=admin
    )
    db.add(
        AccessRule(
            user_id=viewer,
            scope_type="person",
            person_id=profile,
            category=denied,
            action="read",
            effect="DENY",
            created_by=admin,
        )
    )
    db.commit()
    db.info["access_actor"] = viewer
    document_staff.scoped(db)
    statements.clear()
    denied_fields = PROFILE_CATEGORIES[denied]
    result = person_fields(db, profile, denied_fields)
    assert result == {
        "values": {},
        "warnings": dict.fromkeys(denied_fields, "Доступ обмежено"),
    }
    assert not statements
    result = person_fields(db, profile, PROFILE_FIELDS)
    assert set(result["values"]) == PROFILE_FIELDS - denied_fields


def test_requested_projections_and_constant_query_count(db, profile, statements):
    statements.clear()
    assert person_fields(db, profile, set()) == {"values": {}, "warnings": {}}
    with pytest.raises(ValueError):
        person_fields(db, profile, {"unknown"})
    assert not statements
    for category, fields in PROFILE_CATEGORIES.items():
        for requested in [*({field} for field in sorted(fields)), fields]:
            statements.clear()
            result = person_fields(db, profile, requested)
            assert result["values"].keys() == requested
            assert len(statements) == (0 if category == "basic" else 1)
            sql = " ".join(statements)
            for other, columns in {
                "documents": ("tax_number", "passports"),
                "service": ("person_service_bases", "tcc_offices"),
                "personal": ("person_addresses", "person_contacts", "birth_year", "personal_number"),
            }.items():
                if category != other:
                    assert not any(col in sql for col in columns)
            assert "note" not in sql


def test_staff_loads_only_bound_profile_sources(db, profile, statements):
    from app.models import PersonAssignment, PersonName
    from tests.test_person_positions import make_position

    office = make_position(1, "Рота", "С", "Синтетична посада")
    db.add(office)
    db.flush()
    db.add_all(
        [
            PersonName(person_id=profile, surname="Тест", name="Іван"),
            PersonAssignment(person_id=profile, staff_position_id=office.position_id),
        ]
    )
    db.commit()
    statements.clear()
    result = document_staff.staff_data(
        db, person=profile, fields={"birth_date", "rank_short"}
    )
    assert result["values"]["birth_date"] == "_.02.1990"
    assert result["warnings"].keys() == {"rank_short"}
    assert "tax_number" not in result["values"]
    assert not any(
        "tax_number" in s or "passports" in s or "person_contacts" in s
        for s in statements
    )
    statements.clear()
    search = document_staff.staff_data(db, query="Іван", fields={"tax_number"})
    assert search["matches"][0]["id"] == profile
    assert "tax_number" not in search["values"]
    assert not any("tax_number" in s or "birth_year" in s for s in statements)
