"""Rank on a date, event completion order, dates, dog-tag number and address lookup."""
import re
from datetime import date
from pathlib import Path
import pytest
from jinja2 import Environment, FileSystemLoader, meta
from sqlalchemy import event, select
from app.database.db import get_db
from app.models import Person, PersonEvent, PersonRank
from app.models.reference_book import Rank
from app.repositories.person_repository import PersonRepository
from app.services import person_events as editor
from app.services.person_read import full_profile
from app.services.service_person_create import ServicePersonCreate as People
from tests.http_auth import AuthenticatedClient as TestClient
from tests.test_service_transactions import factory, data
from tests.test_person_events import person
from tests.test_geography import directory
from tests.test_geography import service as geography

TEMPLATES = Path(__file__).parents[1] / 'app/templates'


@pytest.fixture
def web(factory):
    from app.main import app

    def session():
        with factory() as db:
            yield db
    previous = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = session
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


@pytest.mark.parametrize('on,expected', [
    (date(2026, 12, 31), 2),   # Current order is already in force.
    (date(2026, 6, 15), 1),    # Current order is later: the previous rank was held.
    (date(2026, 11, 1), 2),    # The order day itself belongs to the new rank.
    (date(2024, 1, 1), 2),     # Nothing dated earlier is known: the current rank stays.
])
def test_rank_is_the_one_held_on_the_chosen_date(factory, on, expected):
    with factory() as db:
        ranks = list(db.scalars(select(Rank).order_by(Rank.rank_id).limit(3)))
        person = People.create_person(data(), db)
        db.add_all([
            PersonRank(person_id=person.person_id, rank_id=ranks[1].rank_id, is_active=False, rank_order_year=2025),
            PersonRank(person_id=person.person_id, rank_id=ranks[2].rank_id, is_active=True, rank_order_year=2026, rank_order_month=11),
        ])
        db.commit()
        row = PersonRepository.picker_rows(db, on)[0]
        assert row[2].rank_id == ranks[expected].rank_id


def test_undated_current_rank_is_used_for_every_date(factory):
    with factory() as db:
        ranks = list(db.scalars(select(Rank).order_by(Rank.rank_id).limit(2)))
        person = People.create_person(data(), db)
        db.add_all([PersonRank(person_id=person.person_id, rank_id=ranks[0].rank_id, is_active=False, rank_order_year=2020),
                    PersonRank(person_id=person.person_id, rank_id=ranks[1].rank_id, is_active=True)])
        db.commit()
        assert PersonRepository.picker_rows(db, date(2022, 1, 1))[0][2].rank_id == ranks[1].rank_id


def test_completion_order_is_optional_and_never_completes_the_event(factory, person):
    pid, kind = person
    values = {'event_type_id': str(kind), 'date_start': '2026-10-01', 'order_number': '10', 'order_date': '2026-09-30',
              'end_order_number': ' 25/к ', 'end_order_date': '2026-10-20'}
    with factory() as db:
        editor.save(db, pid, values)
        row = db.scalar(select(PersonEvent))
        assert (row.order_number, row.end_order_number.strip(), row.end_order_date) == ('10', '25/к', date(2026, 10, 20))
        assert row.date_end is None
        shown = editor.serialize(row, *editor.dictionaries(db))
        assert shown['end_order_date'] == '2026-10-20'
        editor.save(db, pid, {**values, 'end_order_number': '', 'end_order_date': '', 'expected_state': shown['expected_state']}, row.event_id)
        db.expire_all()
        row = db.scalar(select(PersonEvent))
        assert not row.end_order_number and row.end_order_date is None and row.order_number == '10'


def test_dog_tag_number_on_creation_editing_and_duplicate_notice(factory, web):
    with factory() as db:
        first = People.create_person({**data(), 'personal_number': ' АА-1 '}, db).person_id
        second = People.create_person({**data(), 'tax_number': None}, db).person_id
        assert db.get(Person, first).personal_number == 'АА-1'
        assert full_profile(db, first)['personal_number_shared'] is False
    form = data(name='Петро')
    form['tax_number'] = ''
    page = web.post(f'/persons/{second}/edit', data={**form, 'personal_number': 'АА-1'})
    assert page.status_code == 200 and page.url.path == f'/person_full_info/{second}'
    assert 'Такий самий номер жетона' in page.text
    # A form without the field (an older open page) keeps the stored number.
    web.post(f'/persons/{second}/edit', data=form)
    with factory() as db:
        assert db.get(Person, second).personal_number == 'АА-1'
    edit = web.get(f'/persons/{second}/edit').text
    assert 'value="АА-1"' in edit and f'href="/person_full_info/{second}"' in edit and '/person_detail/' not in edit
    assert web.post(f'/persons/{second}/edit', data={**form, 'personal_number': 'x' * 101}).status_code == 400
    assert 'АА-1' in web.get('/persons').text


def test_short_card_leads_to_the_full_profile(factory, web):
    with factory() as db:
        pid = People.create_person(data(), db).person_id
    moved = web.get(f'/person_detail/{pid}', follow_redirects=False)
    assert (moved.status_code, moved.headers['location']) == (303, f'/person_full_info/{pid}')
    assert 'Коротка картка' not in web.get(f'/person_full_info/{pid}').text


def test_suggestion_paths_use_one_query_per_level(factory):
    with factory() as db:
        directory(db)
        db.expire_all()
        statements = []
        listener = lambda *args: statements.append(args[2])
        event.listen(db.get_bind(), 'before_cursor_execute', listener)
        try:
            found = geography.suggestions(db, 'settlement', 'Тест')
        finally:
            event.remove(db.get_bind(), 'before_cursor_execute', listener)
        assert [row['context'] for row in found] == ['Україна, Перша', 'Україна, Друга']
        assert len(statements) <= 4, statements


def _sources(environment, name, seen):
    if name in seen:
        return
    seen.add(name)
    tree = environment.parse(environment.loader.get_source(environment, name)[0])
    for child in meta.find_referenced_templates(tree):
        if child:
            _sources(environment, child, seen)


def test_every_date_field_uses_the_shared_dd_mm_yyyy_control():
    """A bare browser control follows the computer's language and may show мм/дд/рррр."""
    environment = Environment(loader=FileSystemLoader(TEMPLATES), extensions=['jinja2.ext.do'])
    checked = 0
    for path in TEMPLATES.rglob('*.html'):
        name = path.relative_to(TEMPLATES).as_posix()
        if "{% extends 'layouts/" not in path.read_text(encoding='utf-8'):
            continue
        seen = set()
        _sources(environment, name, seen)
        text = '\n'.join((TEMPLATES / item).read_text(encoding='utf-8') for item in seen)
        if re.search(r'type="date"', text):
            checked += 1
            assert 'profile_dates' in text, name
        if 'type="datetime-local"' in text:
            assert 'profile_datetimes' in text, name
    assert checked >= 8


def test_no_page_formats_dates_by_browser_language_or_in_iso():
    for path in [*TEMPLATES.rglob('*.html'), *(TEMPLATES.parent / 'static/js').glob('*.js')]:
        source = path.read_text(encoding='utf-8')
        assert not re.search(r'toLocale(Date|Time)String\((?!\'en-CA\'|"en-CA")', source), path.name
        assert not re.search(r"new Date\([^)]*\)\.toLocaleString", source), path.name
        assert not re.search(r"strftime\(['\"]%(Y-%m|m[./-]%d)", source), path.name
