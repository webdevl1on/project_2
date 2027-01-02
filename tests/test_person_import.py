"""People from Excel: synthetic rows only, preview without writes, one atomic save."""
from datetime import date, datetime
from io import BytesIO
import re

from openpyxl import load_workbook
import pytest
from sqlalchemy import func, select

from app.models import Person, PersonDocument, PersonName, PersonRank
from app.name_cases import CASES
from app.repositories.contact_repository import ContactRepository
from app.services import accounts, contacts, documents, medical, name_cases, person_import as people, profile_records
from app.services.documents import seed_types
from app.services.service_person_create import ServicePersonCreate
from tests.test_profile_and_roster_fixes import web
from tests.test_service_transactions import factory, data

URL = '/admin/people-import'
ROW = {'surname': 'Синтетенко', 'name': 'Тест', 'patronymic': 'Зразкович', 'sex': 'ч'}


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
        assert book.sheetnames == ['Люди', 'Пояснення', 'Звання'] and book['Люди'].max_row == 3
        assert [book['Люди'].cell(row, 1).value for row in (1, 2, 3)] == ['surname', 'Прізвище *', 'Прикладенко']
        assert book['Люди'].column_dimensions['F'].number_format == '@'
        for index, column in enumerate(people.COLUMNS, 1):
            assert book['Люди'].cell(1, index).value == column.key and book['Люди'].cell(2, index).value
        with pytest.raises(ValueError, match='жодної людини'):
            people.preview(db, content)


def test_import_saves_every_value_and_only_after_confirmation(factory):
    birth = date(1990, 3, 15)
    number = tax(birth, '1230')[:8] + '1'
    number = tax(birth, number[5:9])
    with factory() as db:
        before = db.scalar(select(func.count()).select_from(Person))
        prepared = check(db, {'birth_date': '15.03.1990', 'tax_number': number, 'personal_number': 'А-000001',
                              'rank_order_number': '12-РС', 'rank_order_date': '02.2024'},
                         {'surname': 'Зразкова', 'patronymic': None, 'sex': 'Ж', 'birth_date': 1991})
        assert prepared['errors'] == [] and prepared['counts'] == {'new': 2, 'fill': 0, 'possible': 0, 'exists': 0, 'errors': 0}
        assert prepared['rows'][0]['notes'] == []
        assert db.scalar(select(func.count()).select_from(Person)) == before
        token = people.remember(prepared, 'owner')
        with pytest.raises(ValueError, match='застаріла'):
            people.confirm(db, token, 'someone else', {})
        assert people.confirm(db, token, 'owner', {}) == {'added': 2, 'filled': 0, 'skipped': 0}
        with pytest.raises(ValueError, match='застаріла'):
            people.confirm(db, token, 'owner', {})
        person = db.scalar(select(Person).where(Person.tax_number == number))
        assert (person.birth_day, person.birth_month, person.birth_year, person.sex, person.personal_number) == (15, 3, 1990, 'male', 'А-000001')
        rank = db.scalar(select(PersonRank).where(PersonRank.person_id == person.person_id))
        assert (rank.is_active, rank.rank_order_number, rank.rank_order_day, rank.rank_order_month, rank.rank_order_year) == (True, '12-РС', None, 2, 2024)
        other = db.scalar(select(Person).join(PersonName).where(PersonName.surname == 'Зразкова'))
        assert (other.birth_day, other.birth_year, other.sex) == (None, 1991, 'female')


@pytest.mark.parametrize('change,message', [
    ({'surname': None}, 'Прізвище'), ({'sex': 'x'}, 'Стать'), ({'sex': None, 'patronymic': None}, 'Стать'), ({'birth_date': '31.02.1990'}, 'Дата народження'),
    ({'birth_date': '1990-03-15'}, 'ДД.ММ.РРРР'), ({'birth_date': '01.01.2999'}, 'Дата народження'),
    ({'tax_number': 123456789}, 'нуль на початку'), ({'rank': 'адмірал флоту'}, 'немає у списку звань'),
    ({'rank': None}, 'оберіть звання'), ({'rank_order_number': 'н' * 51}, 'до 50'), ({'personal_number': '=1+1'}, 'формула'),
])
def test_wrong_values_name_the_row_and_block_the_file(factory, change, message):
    with factory() as db:
        prepared = check(db, {}, change)
        assert [item['row'] for item in prepared['errors']] == [5]
        assert message in ' '.join(prepared['errors'][0]['problems'])
        with pytest.raises(ValueError, match='помилки'):
            people.confirm(db, people.remember(prepared, 'owner'), 'owner', {})


def test_real_excel_dates_and_suspicious_tax_numbers(factory):
    with factory() as db:
        prepared = check(db, {'birth_date': datetime(1990, 3, 15), 'tax_number': '1234567890'})
        assert prepared['rows'][0]['values']['birth_date'] == (15, 3, 1990)
        assert len(prepared['rows'][0]['notes']) >= 2 and prepared['counts']['new'] == 1


def test_known_and_similar_people_are_not_added_twice(factory):
    with factory() as db:
        ServicePersonCreate.create_person(data(surname='Синтетенко', name='Тест', patronymic='Зразкович', sex='male',
                                               tax_number='1111111111', birth_day=1, birth_month=2, birth_year=1990), db)
        prepared = check(db, {'tax_number': '1111111111', 'surname': 'Інший'}, {'birth_date': '1990'}, {'birth_date': '05.02.1991'},
                         {'surname': 'Повторний'}, {'surname': 'Повторний'})
        assert [row['status'] for row in prepared['rows']] == ['exists', 'possible', 'new', 'new', 'possible']
        assert 'інше ПІБ' in prepared['rows'][0]['notes'][0]
        assert people.confirm(db, people.remember(prepared, 'owner'), 'owner', {5: 'new'}) == {'added': 3, 'filled': 1, 'skipped': 1}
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
        with pytest.raises(ValueError, match='Рядок 5: синтетична'):
            people.confirm(db, token, 'owner', {})
        assert count() == before
        monkeypatch.undo()
        ServicePersonCreate.create_person(data(surname='Другий', name='Тест', patronymic='Зразкович', sex='male', tax_number=None), db)
        with pytest.raises(ValueError, match='змінилися'):
            people.confirm(db, token, 'owner', {})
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
    assert web.post(URL + '/confirm', data={'csrf': csrf, 'token': token, 'choice': 'x:y'}).status_code == 409
    assert URL in web.get('/persons').text


def old_person(db, **changes):
    return ServicePersonCreate.create_person(data(**{**dict(surname='Синтетенко', name='Тест', patronymic='Зразкович', sex='male', tax_number=None,
                                                            birth_day=1, birth_month=2, birth_year=1990), **changes}), db).person_id


@pytest.fixture
def staff(factory):
    """A session bound to an identified admin, as HTTP does, with the document types present."""
    with factory() as db:
        seed_types(db)
        db.commit()
        db.info['access_actor'] = accounts.create_user(db, 'import-admin', 'Тест', 'synthetic-password', 'admin')
        yield db


FULL = {
    'birth_date': '01.02.1990', 'phone_1': '+380500000001', 'phone_2': '0670000002', 'email': 'test@example.com',
    'passport_type': 'книжечка', 'passport_series': 'аа', 'passport_number': '000001', 'passport_issued_by': 'Тестовим РВ', 'passport_issued_date': '2010',
    'military_type': 'довідка', 'military_number': '77', 'military_issued_date': '01.03.2012', 'combatant_number': '5', 'combatant_issued_by': 'Комісія',
    'driving_number': '9', 'driving_categories': 'В, с1', 'reserve_plus_date': datetime(2024, 5, 1), 'disability_group': '2', 'vehicle_senior_number': '3',
    'dna_envelope_number': 'Т-1', 'dna_collected_on': '01.07.2024', 'directive_number': '15', 'directive_date': '01.08.2024',
    'asset_1_kind': 'автомат', 'asset_1_number': '0001', 'asset_2_kind': 'приціл', 'asset_2_number': '0002', 'army_id': 'A-1', 'personal_weapon': 'ні',
    'vehicle_brand': 'Тест-авто', 'imei_1': '123456789012345', 'language_1': 'англійська', 'language_1_level': 'вільно', 'religion': 'Тестова',
    'relatives_abroad': 'є', 'height_cm': '175-180', 'weight_kg': 82.5, 'shoe_size': 42.5, 'eye_color': 'карі', 'hair_color': 0,
}


def test_everything_is_saved_for_a_new_person_and_a_repeat_changes_nothing(staff):
    db = staff
    prepared = check(db, FULL)
    assert prepared['skipped'] == 0 and prepared['errors'] == []
    assert people.confirm(db, people.remember(prepared, 'owner'), 'owner', {})['added'] == 1
    pid = db.scalar(select(PersonName.person_id).where(PersonName.surname == 'Синтетенко'))
    actor = db.info['access_actor']
    phones = [(row.value, row.is_primary) for row in ContactRepository.list(db, pid) if row.contact_type == 'phone']
    assert phones == [('+380500000001', True), ('0670000002', False)]
    stored = {row['type']: row['values'] for row in documents.list_documents(db, actor, pid)}
    assert stored['passport']['series'] == 'АА' and stored['passport']['issued_year'] == 2010 and stored['passport']['issued_day'] is None
    assert stored['military']['subtype'] == 'Довідка' and stored['disability']['subtype'] == 'II група'
    assert [row['category'] for row in stored['driving_license']['categories']] == ['B', 'C1'] and stored['reserve_plus']['issued_day'] == 1
    records = lambda kind: profile_records.page(db, actor, pid, kind)['records']
    assert [(row['kind'], row['number']) for row in reversed(records('assets'))] == [('автомат', '0001'), ('приціл', '0002')]
    body = records('appearance')[0]
    assert (body['height_cm'], body['weight_kg'], body['shoe_size'], body['hair_color']) == (None, 82.5, '42,5', None)
    assert body['general_description'] == 'Зріст: 175-180 см'
    assert records('additional')[0]['personal_weapon'] == 'no' and records('abroad')[0]['relatives_abroad'] == 'yes'
    assert records('religion')[0]['religion'] == 'Тестова' and len(medical.page(db, actor, pid)['dna']) == 1
    again = check(db, FULL)
    assert again['counts']['exists'] == 1, again['rows'][0]['plan']
    assert again['rows'][0]['plan'] == {'ops': [], 'fills': [], 'differences': []}


def test_known_person_gets_only_empty_places_and_differences_are_reported(staff):
    db = staff
    actor, pid = db.info['access_actor'], old_person(db)
    contacts.mutate(db, pid, {'contact_type': 'phone', 'value': '0500000001', 'is_primary': True})
    documents.save(db, actor, pid, 'military', {'number': '77'})
    documents.save(db, actor, pid, 'combatant', {'number': '100'})
    profile_records.save(db, actor, pid, 'appearance', {'eye_color': 'сірі'})
    profile_records.save(db, actor, pid, 'assets', {'kind': 'автомат', 'number': '0001'})
    prepared = check(db, {**FULL, 'personal_number': 'А-5'})
    row = prepared['rows'][0]
    assert row['status'] == 'exists' and prepared['counts']['fill'] == 1
    text = ' '.join(row['plan']['differences'])
    assert 'номер: у програмі «100», у файлі «5»' in text and 'колір очей: у програмі «сірі», у файлі «карі»' in text
    assert people.confirm(db, people.remember(prepared, 'owner'), 'owner', {}) == {'added': 0, 'filled': 1, 'skipped': 0}
    stored = {item['type']: item['values'] for item in documents.list_documents(db, actor, pid)}
    assert stored['military']['number'] == '77' and stored['military']['subtype'] == 'Довідка' and stored['military']['issued_year'] == 2012
    assert stored['combatant']['number'] == '100' and stored['combatant']['issued_by'] is None  # Another document is never mixed in.
    body = profile_records.page(db, actor, pid, 'appearance')['records'][0]
    assert body['eye_color'] == 'сірі' and body['weight_kg'] == 82.5
    assert len(profile_records.page(db, actor, pid, 'assets')['records']) == 2
    assert len([item for item in ContactRepository.list(db, pid) if item.contact_type == 'phone']) == 2
    assert db.get(Person, pid).personal_number == 'А-5'
    assert check(db, {**FULL, 'personal_number': 'А-5'})['rows'][0]['plan']['ops'] == []


def test_possible_match_is_filled_only_when_chosen(staff):
    db = staff
    pid = old_person(db, birth_day=None, birth_month=None)
    token = people.remember(check(db, {'birth_date': '01.02.1990', 'phone_1': '0500000001'}), 'owner')
    with pytest.raises(ValueError, match='Немає що'):
        people.confirm(db, token, 'owner', {})
    assert people.confirm(db, token, 'owner', {4: 'same'})['filled'] == 1
    assert (db.get(Person, pid).birth_day, db.scalar(select(func.count()).select_from(Person))) == (1, 1)
    clash = check(db, {'surname': 'Чужий', 'name': 'Інший'})
    assert clash['counts']['new'] == 1


def test_wrong_optional_values_are_listed_and_need_consent(staff):
    db = staff
    prepared = check(db, {'passport_type': 'ID-картка', 'passport_series': 'АА', 'passport_number': '123', 'imei_1': '12', 'weight_kg': 'важкий',
                          'asset_1_kind': 'автомат', 'phone_1': '0500000001, 0500000002', 'driving_categories': 'Щ', 'dna_envelope_number': '5',
                          'eye_color': datetime(2024, 1, 2)})
    lines = prepared['rows'][0]['skipped']
    assert prepared['errors'] == [] and prepared['skipped'] == len(lines) == 9, lines
    token = people.remember(prepared, 'owner')
    with pytest.raises(ValueError, match='Підтвердьте'):
        people.confirm(db, token, 'owner', {})
    assert people.confirm(db, token, 'owner', {}, accept_skipped=True)['added'] == 1


def test_cases_come_from_the_dictionary_and_missing_words_are_filled_once(staff):
    db = staff
    forms = lambda base: {case: base + str('абвгде'[i]) for i, case in enumerate(c for c in CASES if c != 'nominative')}
    name_cases.save_dictionary(db, {'kind': 'name', 'sex': 'male', 'base_form': 'Тест', 'nominative': 'Тест', **forms('Тест')}, verified=True)
    prepared = check(db, {'surname': 'СИНТЕТЕНКО'}, {'surname': 'Синтетенко', 'birth_date': '1970', 'patronymic': 'Іншович'})
    assert [(item['base'], item['count']) for item in prepared['missing']] == [('Синтетенко', 2), ('Зразкович', 1), ('Іншович', 1)]
    token = people.remember(prepared, 'owner')
    word = {'kind': 'surname', 'sex': 'male', 'base': 'Синтетенко'}
    with pytest.raises(ValueError, match='Синтетенко: '):
        people.save_words(db, token, 'owner', [{**word, 'forms': {'genitive': 'Синтетенка'}}])
    assert people.recall(token, 'owner')['missing'][0]['forms']['genitive'] == 'Синтетенка'
    with pytest.raises(ValueError, match='Некоректний'):
        people.save_words(db, token, 'owner', [{**word, 'base': 'Вигаданий', 'forms': {}}])
    book = load_workbook(BytesIO(people.missing_workbook(token, 'owner')))
    assert book['surname_male']['A3'].value == book['surname_male']['B3'].value == 'Синтетенко'
    fresh, token, saved = people.save_words(db, token, 'owner', [{**word, 'forms': forms('Синтетенко')}])
    assert saved == 1 and [item['base'] for item in fresh['missing']] == ['Зразкович', 'Іншович']
    people.confirm(db, token, 'owner', {})
    for name in db.scalars(select(PersonName)):
        resolved = name_cases.resolve(db, name, 'male')
        assert resolved['name']['sources']['dative'] == 'personal' and resolved['name']['saved'].is_verified
        ending = 'СИНТЕТЕНКОБ' if name.surname.isupper() else 'Синтетенкоб'
        assert resolved['surname']['forms']['dative'] == ending
        assert resolved['patronymic']['forms']['dative'] is None


def test_sex_from_the_patronymic_needs_confirmation(staff):
    db = staff
    prepared = check(db, {'sex': None}, {'surname': 'Синтетична', 'patronymic': 'Зразківна', 'sex': None})
    assert [row['shown']['sex'] for row in prepared['rows']] == ['ч', 'ж'] and prepared['guessed'] == 2
    token = people.remember(prepared, 'owner')
    with pytest.raises(ValueError, match='стать'):
        people.confirm(db, token, 'owner', {})
    people.confirm(db, token, 'owner', {}, accept_sex=True)
    assert sorted(db.scalars(select(Person.sex))) == ['female', 'male']


@pytest.mark.parametrize('row', [2, 3])
def test_description_and_sample_rows_must_stay(factory, row):
    with factory() as db:
        book = load_workbook(BytesIO(workbook(db, {})))
        book['Люди'].delete_rows(row)
        output = BytesIO()
        book.save(output)
        with pytest.raises(ValueError, match='Рядки 2'):
            people.preview(db, output.getvalue())


def test_a_late_failure_undoes_documents_of_everyone(staff, monkeypatch):
    db = staff
    prepared = check(db, FULL, {'surname': 'Другий', 'phone_1': '0500000009'})
    original = people.details.contacts.mutate
    monkeypatch.setattr(people.details.contacts, 'mutate', lambda db, pid, data, key=None: (_ for _ in ()).throw(ValueError('синтетична'))
                        if data['value'].endswith('9') else original(db, pid, data, key))
    with pytest.raises(ValueError, match='Рядок 5: синтетична'):
        people.confirm(db, people.remember(prepared, 'owner'), 'owner', {})
    assert db.scalar(select(func.count()).select_from(Person)) == db.scalar(select(func.count()).select_from(PersonDocument)) == 0
    assert not db.info.get('joined_writes')


def test_an_additional_column_alone_takes_the_second_place(staff):
    db = staff
    pid = old_person(db)
    contacts.mutate(db, pid, {'contact_type': 'phone', 'value': '0500000001'})
    row = {'birth_date': '01.02.1990', 'rank': None}
    assert 'Телефон основний' in check(db, {**row, 'phone_1': '0670000002'})['rows'][0]['plan']['differences'][0]
    assert check(db, {**row, 'phone_2': '0670000002'})['rows'][0]['plan']['fills'] == ['Телефон додатковий: 0670000002']
    assert check(db, {**row, 'phone_2': '+380500000001'})['rows'][0]['plan'] == {'ops': [], 'fills': [], 'differences': []}


def test_the_sample_row_follows_its_own_rules(factory):
    with factory() as db:
        sample = {column.key: column.sample for column in people.COLUMNS}
        ranks = {people.search_key(rank.nominative): rank.rank_id for rank in people.PersonRepository.ranks(db)}
        assert people.parse_row(sample, ranks)[1] == [] and people.details.read(sample)[1] == []
