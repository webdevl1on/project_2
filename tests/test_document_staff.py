from datetime import date
from types import SimpleNamespace

import pytest

from app.models import Person, PersonAssignment, PersonName, PersonRank
from app.services.document_staff import staff_data, within
from tests.test_person_positions import make_position, make_rank


def test_candidates_follow_selected_positions_only(db):
    positions = [
        make_position(i, "Рота" if i != 5 else "Інша", "Посада", name)
        for i, name in enumerate(
            [
                "Командир роти",
                "Заступник",
                "Заступник з тилу",
                "Командир взводу",
                "Стрілець",
                "Заступник",
                "Вакансія",
            ]
        )
    ]
    positions[0].name_genitive = "командира роти"
    positions[0].name_dative = "Командиру роти"
    rank = make_rank()
    people = [Person() for _ in positions[:-1]]
    db.add_all([*people, *positions, rank])
    db.flush()
    for i, person in enumerate(people):
        db.add_all(
            [
                PersonAssignment(
                    person_id=person.person_id,
                    staff_position_id=positions[i].position_id,
                ),
                PersonName(person_id=person.person_id, name="Іван", surname=f"Тест{i}"),
                PersonRank(person_id=person.person_id, rank_id=rank.rank_id),
            ]
        )
    db.commit()
    target, *ids = [p.position_id for p in positions]
    normal = staff_data(db, target=target)
    assert normal["values"]["position:dative"] == "Командиру роти"
    assert normal["values"]["surname:nominative"] == "Тест0"
    assert normal["values"]["surname:dative"] == ""
    assert not staff_data(db, target=ids[-1])["selected"]
    data = staff_data(
        db, target=target, candidates=[*ids[:3], ids[4]], acting=True, query="тЕсТ4"
    )
    assert [row["position"] for row in data["recommended"]] == ids[:3]
    assert data["unavailable"] == 1
    assert not data["selected"]
    assert data["matches"][0]["id"] == people[4].person_id
    chosen = staff_data(db, target=target, acting=True, person=people[4].person_id)
    assert chosen["values"]["position:dative"] == "Т.в.о. командира роти"
    assert chosen["values"]["rank:dative"] == "Солдату"
    assert chosen["values"]["surname:nominative"] == "Тест4"
    with pytest.raises(ValueError):
        staff_data(db, target=target, person=people[5].person_id)
    assert not db.new and not db.dirty and not db.deleted
    assert staff_data(db, target=target) == normal
    assert staff_data(db, target=ids[3])["values"]["surname:nominative"] == "Тест4"
    assert not staff_data(db, target=target, acting=True)["recommended"]
    assignment = db.query(PersonAssignment).filter_by(staff_position_id=ids[0]).one()
    assignment.assigned_to = date(2001, 1, 1)
    replacement = Person()
    db.add(replacement)
    db.flush()
    db.add(
        PersonAssignment(
            person_id=replacement.person_id,
            staff_position_id=ids[0],
            assigned_from=date(2001, 1, 2),
        )
    )
    db.flush()
    assert (
        staff_data(db, target=target, candidates=ids[:1], acting=True)["recommended"][
            0
        ]["id"]
        == replacement.person_id
    )


def test_company_tree_excludes_neighbour():
    office = SimpleNamespace(position_id=1, managed_unit_id=2, org_unit_id=1)
    platoon = SimpleNamespace(position_id=3, org_unit_id=3)
    assert within(platoon, office, {3: 2, 2: 1})
    assert not within(platoon, office, {3: 4, 4: 1})
