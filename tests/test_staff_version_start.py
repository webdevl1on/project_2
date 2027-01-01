"""Correcting a version start moves imported positions, sources and units with it."""
from datetime import date as D
import pytest
from sqlalchemy import select
from app.models import OrgAudit, Person, PersonAssignment, Position, StaffVersion
from app.models.organization import OrgUnit
from app.models.organization_staff import OrgCoverage
from app.services import organization_import
from app.services.organization import OrganizationService
from app.services.staff_service import StaffService
from tests.test_position_details import BASE, db, excel  # noqa: F401
from tests.access_helpers import legacy_user
from app.validators.position_validator import POSITION_ATTRIBUTES

HEADER = ["parent", "child_1", "child_1_kind", *POSITION_ATTRIBUTES]
START, EARLIER = D(2026, 5, 1), D(2026, 4, 1)


@pytest.fixture
def staffed(db):
    actor = legacy_user(db, "admin", "Admin", "synthetic-password", "admin")
    battalion = OrganizationService.create(db, actor, "battalion", "Батальйон", D(2026, 4, 15))
    company = OrganizationService.create(db, actor, "company", "Рота", START, parent_id=battalion)
    content = excel(HEADER, ["Рота", "Взвод", "platoon", *BASE], ["Рота", None, None, 2, "POS-2", *BASE[2:]])
    prepared = organization_import.preview(db, actor, content, company, "official", START, name="Штат")
    organization_import.confirm(db, actor, prepared, [row["row_number"] for row in prepared["rows"]])
    db.add(Person()); db.commit()
    return db, actor, battalion, company


def correct(db, actor, start, **values):
    version = db.scalar(select(StaffVersion))
    return StaffService.correct_version(db, version.id, version.revision, "Штат", start, None, actor_id=actor, **values)


def starts(db):
    db.expire_all()
    return ({v.valid_from for v in db.scalars(select(StaffVersion))}, {p.valid_from for p in db.scalars(select(Position))},
            {c.valid_from for c in db.scalars(select(OrgCoverage))})


def assign(db, start, position=None):
    person = db.scalar(select(Person)); position = position or db.scalar(select(Position))
    return StaffService.create_assignment(db, person.person_id, position.position_id, start, D(2026, 11, 6))


def test_earlier_start_moves_everything_and_allows_the_assignment(staffed):
    db, actor, battalion, company = staffed
    with pytest.raises(ValueError, match="виходить за період"): assign(db, D(2026, 4, 20))
    assert correct(db, actor, EARLIER) == 2
    assert starts(db) == ({EARLIER}, {EARLIER}, {EARLIER})
    assert {u.formed_on for u in db.scalars(select(OrgUnit))} == {EARLIER}
    assign(db, D(2026, 4, 20))
    assert len(OrganizationService.tree(db, EARLIER)["units"]) == 3
    assert db.query(OrgAudit).filter_by(operation="state").count() == 3


def test_version_already_moved_alone_is_repaired_by_saving_again(staffed):
    db, actor, *_ = staffed
    assign(db, D(2026, 5, 3))
    version = db.scalar(select(StaffVersion)); version.valid_from = EARLIER; db.commit()
    assert starts(db)[1] == {START}
    assert correct(db, actor, EARLIER) == 2
    assert starts(db) == ({EARLIER}, {EARLIER}, {EARLIER})
    assert db.scalar(select(PersonAssignment.assigned_from)) == D(2026, 5, 3)
    assert correct(db, actor, EARLIER) == 0


def test_later_start_keeps_units_and_refuses_existing_people(staffed):
    db, actor, *_ = staffed
    assert correct(db, actor, D(2026, 5, 10)) == 2
    assert starts(db) == ({D(2026, 5, 10)},) * 3
    assert START in {u.formed_on for u in db.scalars(select(OrgUnit))}
    assign(db, D(2026, 5, 12))
    with pytest.raises(ValueError, match="Неможливо змінити період"): correct(db, actor, D(2026, 6, 1))
    assert starts(db) == ({D(2026, 5, 10)},) * 3


def test_later_additions_keep_their_dates(staffed):
    db, actor, _, company = staffed
    content = excel(HEADER, ["Рота", None, None, 3, "POS-3", *BASE[2:]])
    prepared = organization_import.preview(db, actor, content, company, "add", D(2026, 6, 1))
    organization_import.confirm(db, actor, prepared, [3])
    assert correct(db, actor, EARLIER) == 2
    assert dict(db.execute(select(Position.position_number, Position.valid_from)).all()) == {1: EARLIER, 2: EARLIER, 3: D(2026, 6, 1)}


def test_previous_official_version_blocks_the_overlap(staffed):
    db, actor, _, company = staffed
    content = excel(HEADER, ["Рота", "Взвод", "platoon", *BASE])
    first = db.scalar(select(StaffVersion))
    StaffService.close_version(db, first.id, first.revision, D(2026, 7, 31), actor_id=actor)
    prepared = organization_import.preview(db, actor, content, company, "official", D(2026, 8, 1), name="Штат 2")
    organization_import.confirm(db, actor, prepared, [3])
    second = db.scalar(select(StaffVersion).where(StaffVersion.id != first.id))
    with pytest.raises(ValueError, match="з іншою версією"):
        StaffService.correct_version(db, second.id, second.revision, "Штат 2", D(2026, 7, 1), None, actor_id=actor)


def test_anonymous_change_is_refused_without_partial_result(staffed):
    db, *_ = staffed
    with pytest.raises(ValueError, match="особистим"): correct(db, None, EARLIER)
    assert starts(db) == ({START}, {START}, {START})
