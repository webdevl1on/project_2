"""People from Excel: synthetic rows only, preview without writes, one atomic save."""
from datetime import date, datetime
from io import BytesIO
import re

from openpyxl import load_workbook
import pytest
from sqlalchemy import func, select

from app.models import Person, PersonName, PersonRank
from app.services import person_import as people
from app.services.service_person_create import ServicePersonCreate
from tests.test_profile_and_roster_fixes import web
from tests.test_service_transactions import factory, data

URL = '/admin/people-import'
ROW = {'surname': 'Прикладенко', 'name': 'Тест', 'patronymic': 'Зразкович', 'sex': 'ч'}


def tax(birth, tail):
    """A number with a valid check digit for a synthetic birthday; tail is three free digits and the sex digit."""
    body = f'{(birth - date(1899, 12, 31)).days:05d}{tail}'
    return body + str(sum(a * int(b) for a, b in zip((-1, 5, 7, 9, 4, 6, 10, 5, 7), body)) % 11 % 10)


def workbook(db, *rows):
    book = load_workbook(BytesIO(people.template(db)))
    sheet = book['Люди']
    rank = book['Звання']['A2'].value
    for row in rows:
        row = {**ROW, 'rank': rank, **row}
        sheet.append([row.get(key) for key, *_ in people.COLUMNS])
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def check(db, *rows):
    return people.preview(db, workbook(db, *rows))


def test_template_is_ready_to_fill_and_an_empty_one_is_refused(factory):
    with factory() as db:
        content = people.template(db)
        book = load_workbook(BytesIO(content))
        assert book.sheetnames == ['Люди', 'Пояснення', 'Звання'] and book['Люди'].max_row == 1
        assert book['Люди'].column_dimensions['F'].number_format == '@'
        assert len(book['Люди'].data_validations.dataValidation) == 2
        with pytest.raises(ValueError, match='жодної людини'):
            people.preview(db, content)


def test_import_saves_every_value_and_only_after_confirmation(factory):
    birth = date(1990, 3, 15)
    number = tax(birth, '1230')[:8] + '1'
    number = tax(birth, number[5:9])
    with factory() as db:
        before = db.scalar(select(func.count()).select_from(Person))
        prepared = check(db, {'birth': '15.03.1990', 'tax_number': number, 'personal_number': 'А-000001',
                              'rank_order_number': '12-РС', 'rank_order': '02.2024'},
                         {'surname': 'Зразкова', 'patronymic': None, 'sex': 'Ж', 'birth': 1991})
        assert prepared['errors'] == [] and prepared['counts'] == {'new': 2, 'possible': 0, 'exists': 0, 'errors': 0}
        assert prepared['rows'][0]['notes'] == []
        assert db.scalar(select(func.count()).select_from(Person)) == before
        token = people.remember(prepared, 'owner')
        with pytest.raises(ValueError, match='застаріла'):
            people.confirm(db, token, 'someone else', set())
        assert people.confirm(db, token, 'owner', set()) == {'added': 2, 'skipped': 0}
        with pytest.raises(ValueError, match='застаріла'):
            people.confirm(db, token, 'owner', set())
        person = db.scalar(select(Person).where(Person.tax_number == number))
        assert (person.birth_day, person.birth_month, person.birth_year, person.sex, person.personal_number) == (15, 3, 1990, 'male', 'А-000001')
        rank = db.scalar(select(PersonRank).where(PersonRank.person_id == person.person_id))
        assert (rank.is_active, rank.rank_order_number, rank.rank_order_day, rank.rank_order_month, rank.rank_order_year) == (True, '12-РС', None, 2, 2024)
        other = db.scalar(select(Person).join(PersonName).where(PersonName.surname == 'Зразкова'))
        assert (other.birth_day, other.birth_year, other.sex) == (None, 1991, 'female')


@pytest.mark.parametrize('change,message', [
    ({'surname': None}, 'Прізвище'), ({'sex': 'x'}, 'Стать'), ({'birth': '31.02.1990'}, 'Дата народження'),
    ({'birth': '1990-03-15'}, 'ДД.ММ.РРРР'), ({'birth': '01.01.2999'}, 'Дата народження'),
    ({'tax_number': 123456789}, 'нуль на початку'), ({'rank': 'адмірал флоту'}, 'немає у списку звань'),
    ({'rank': None}, 'оберіть звання'), ({'rank_order_number': 'н' * 51}, 'до 50'), ({'personal_number': '=1+1'}, 'формула'),
])
def test_wrong_values_name_the_row_and_block_the_file(factory, change, message):
    with factory() as db:
        prepared = check(db, {}, change)
        assert [item['row'] for item in prepared['errors']] == [3]
        assert message in ' '.join(prepared['errors'][0]['problems'])
        with pytest.raises(ValueError, match='помилки'):
            people.confirm(db, people.remember(prepared, 'owner'), 'owner', set())


def test_real_excel_dates_and_suspicious_tax_numbers(factory):
    with factory() as db:
        prepared = check(db, {'birth': datetime(1990, 3, 15), 'tax_number': '1234567890'})
        assert prepared['rows'][0]['values']['birth'] == (15, 3, 1990)
        assert len(prepared['rows'][0]['notes']) >= 2 and prepared['counts']['new'] == 1


def test_known_and_similar_people_are_not_added_twice(factory):
    with factory() as db:
        ServicePersonCreate.create_person(data(surname='Прикладенко', name='Тест', patronymic='Зразкович', sex='male',
                                               tax_number='1111111111', birth_day=1, birth_month=2, birth_year=1990), db)
        prepared = check(db, {'tax_number': '1111111111', 'surname': 'Інший'}, {'birth': '1990'}, {'birth': '05.02.1991'},
                         {'surname': 'Повторний'}, {'surname': 'Повторний'})
        assert [row['status'] for row in prepared['rows']] == ['exists', 'possible', 'new', 'new', 'possible']
        assert 'інше ПІБ' in prepared['rows'][0]['notes'][0]
        assert people.confirm(db, people.remember(prepared, 'owner'), 'owner', {2, 3}) == {'added': 3, 'skipped': 2}
        repeated = check(db, {'surname': 'А', 'tax_number': '2222222222'}, {'surname': 'Б', 'tax_number': '2222222222'})
        assert 'Такий самий РНОКПП' in repeated['errors'][0]['problems'][0]


def test_changed_data_or_a_late_failure_saves_nobody(factory, monkeypatch):
    with factory() as db:
        token = people.remember(check(db, {}, {'surname': 'Другий'}), 'owner')
        count = lambda: db.scalar(select(func.count()).select_from(Person))
        before = count()
        original, calls = people.register_person, []

        def broken(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise ValueError('синтетична відмова')
            return original(*args, **kwargs)
        monkeypatch.setattr(people, 'register_person', broken)
        with pytest.raises(ValueError, match='Рядок 3: синтетична'):
            people.confirm(db, token, 'owner', set())
        assert count() == before
        monkeypatch.undo()
        ServicePersonCreate.create_person(data(surname='Другий', name='Тест', patronymic='Зразкович', sex='male', tax_number=None), db)
        with pytest.raises(ValueError, match='змінився'):
            people.confirm(db, token, 'owner', set())
        assert count() == before + 1


def test_pages_need_an_admin_a_token_and_a_valid_file(web, factory):
    page = web.get(URL)
    assert page.status_code == 200 and web.get(URL + '/template.xlsx').status_code == 200
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
    with factory() as db:
        content = workbook(db, {'surname': 'Вебенко'})
    assert web.post(URL + '/preview', data={'csrf': 'bad'}, files={'file': ('a.xlsx', content)}).status_code == 403
    assert web.post(URL + '/preview', data={'csrf': csrf}, files={'file': ('a.xlsx', b'junk')}).status_code == 400
    result = web.post(URL + '/preview', data={'csrf': csrf}, files={'file': ('a.xlsx', content)})
    assert result.status_code == 200 and 'Вебенко' in result.text
    token = re.search(r'name="token" value="([^"]+)"', result.text)[1]
    done = web.post(URL + '/confirm', data={'csrf': csrf, 'token': token}, follow_redirects=False)
    assert done.status_code == 303 and 'Додано людей: 1' in web.get(done.headers['location']).text
    assert web.post(URL + '/confirm', data={'csrf': csrf, 'token': token}).status_code == 409
    assert URL in web.get('/persons').text
