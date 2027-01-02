"""Documents, contacts and questionnaire facts of one imported person.

read() turns cells into facts without the database. plan() compares them with a stored
person: empty places are filled, different values are only reported. apply() saves
through the same services as the forms, so their rules and audit stay in force.
"""
from datetime import date, datetime
import re
from typing import NamedTuple

from app.date_fields import DATE_FIELDS
from app.document_schemas import DATE_POLICIES, DISABILITY_GROUPS, DRIVING_CATEGORIES, MILITARY_KINDS, SCHEMAS
from app.profile_records import ANSWERS, FIELDS, HANDS, LABELS as PROFILE_LABELS, LANGUAGE_LEVELS, SINGLE
from app.repositories.contact_repository import ContactRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.medical_repository import MedicalRepository
from app.repositories.profile_record_repository import ProfileRecordRepository
from app.services import contacts, documents, medical, profile_records
from app.utils.date_utils import format_partial_date, validate_field_date
from app.validators.name_cases import search_key
from app.validators.person_validator import PersonValidator


class Column(NamedTuple):
    key: str        # First row of the workbook.
    label: str      # Second row.
    required: bool
    hint: str
    sample: str     # Third row, synthetic only.
    group: str
    choices: tuple = ()


DATE_HINT = 'ДД.ММ.РРРР'
PASSPORTS = {'book': 'книжечка', 'id': 'ID-картка'}


def _columns():
    def add(group, key, label, hint='', sample='', choices=()):
        result.append(Column(key, label, False, hint, sample, group, tuple(choices)))
    result = []
    add('Контакти', 'phone_1', 'Телефон основний', 'Один номер у клітинці.', '0500000000')
    add('Контакти', 'phone_2', 'Телефон додатковий', 'Один номер у клітинці.', '0670000000')
    add('Контакти', 'email', 'Електронна пошта', '', 'test@example.com')
    add('Паспорт', 'passport_type', 'Тип паспорта', 'книжечка або ID-картка.', 'книжечка', PASSPORTS.values())
    add('Паспорт', 'passport_series', 'Серія паспорта', 'Дві літери; для ID-картки порожньо.', 'АА')
    add('Паспорт', 'passport_number', 'Номер паспорта', '6 цифр у книжечці, 9 в ID-картці.', '000000')
    add('Паспорт', 'passport_issued_by', 'Ким видано паспорт', 'Для ID-картки — 4 цифри органу.', 'Тестовим РВ')
    add('Паспорт', 'passport_issued_date', 'Дата видачі паспорта', DATE_HINT + ', можна ММ.РРРР або РРРР.', '01.02.2010')
    add('Паспорт', 'passport_expire_date', 'Паспорт дійсний до', DATE_HINT + ', лише для ID-картки.')
    add('Військово-обліковий документ', 'military_type', 'Вид військово-облікового документа', ', '.join(MILITARY_KINDS) + '.', MILITARY_KINDS[0], MILITARY_KINDS)
    add('Військово-обліковий документ', 'military_series', 'Серія військово-облікового документа', '', 'АА')
    add('Військово-обліковий документ', 'military_number', 'Номер військово-облікового документа', '', '000000')
    add('Військово-обліковий документ', 'military_issued_by', 'Ким видано військово-обліковий документ', '', 'Тестовий ТЦК')
    add('Військово-обліковий документ', 'military_issued_date', 'Дата видачі військово-облікового документа', DATE_HINT, '01.03.2012')
    for prefix, group in (('combatant', 'Посвідчення УБД'), ('driving', 'Посвідчення водія')):
        add(group, prefix + '_series', 'Серія: ' + group.lower().replace('убд', 'УБД'), '', 'ТТТ')
        add(group, prefix + '_number', 'Номер: ' + group.lower().replace('убд', 'УБД'), '', '000000')
        add(group, prefix + '_issued_date', 'Дата видачі: ' + group.lower().replace('убд', 'УБД'), DATE_HINT, '01.04.2023')
        if prefix == 'combatant':
            add(group, 'combatant_issued_by', 'Ким видано посвідчення УБД', '', 'Тестовою комісією')
        else:
            add(group, 'driving_categories', 'Категорії водія', 'Через кому: ' + ', '.join(sorted(DRIVING_CATEGORIES)) + '.', 'B, C')
    add('Інші документи', 'reserve_plus_date', 'Дата оновлення Резерв+', DATE_HINT, '01.05.2024')
    add('Інші документи', 'disability_group', 'Група інвалідності', 'I, II, III або 1, 2, 3.', '', DISABILITY_GROUPS)
    add('Інші документи', 'vehicle_senior_number', 'Номер свідоцтва старшого машини', '', '000')
    add('Інші документи', 'vehicle_senior_date', 'Дата свідоцтва старшого машини', DATE_HINT, '01.06.2024')
    add('ДНК', 'dna_envelope_number', 'Номер конверта ДНК', 'Запис ДНК потребує дати здачі.', 'Т-000')
    add('ДНК', 'dna_collected_on', 'Дата здачі ДНК', DATE_HINT, '01.07.2024')
    add('ДНК', 'dna_storage_unit', 'Частина зберігання ДНК', '', 'А0000')
    add('Особисте розпорядження', 'directive_number', 'Номер особистого розпорядження', '', '000')
    add('Особисте розпорядження', 'directive_date', 'Дата особистого розпорядження', DATE_HINT, '01.08.2024')
    for number, sample in ((1, 'автомат'), (2, 'приціл')):
        add('Зброя та засоби', f'asset_{number}_kind', f'Зброя або засіб {number}: вид', 'Потрібні і вид, і номер.', sample)
        add('Зброя та засоби', f'asset_{number}_number', f'Зброя або засіб {number}: номер', 'Потрібні і вид, і номер.', f'000{number}')
        add('Зброя та засоби', f'asset_{number}_issued_on', f'Зброя або засіб {number}: дата видачі', DATE_HINT)
    add('Додаткові відомості', 'army_id', 'ID Армія+', '', '000000')
    add('Додаткові відомості', 'personal_weapon', 'Особиста зброя', 'є, немає або невідомо.', 'немає', ANSWERS.values())
    add('Додаткові відомості', 'personal_weapon_note', 'Примітка про особисту зброю')
    add('Додаткові відомості', 'vehicle_brand', 'Автомобіль: марка', '', 'Тест-авто')
    add('Додаткові відомості', 'vehicle_plate_number', 'Автомобіль: державний номер', '', 'АА0000АА')
    add('Додаткові відомості', 'imei_1', 'ІМЕІ 1', '15 цифр.', '000000000000000')
    add('Додаткові відомості', 'imei_2', 'ІМЕІ 2', '15 цифр.')
    for number in (1, 2):
        add('Додаткові відомості', f'language_{number}', f'Іноземна мова {number}', '', 'англійська' if number == 1 else '')
        add('Додаткові відомості', f'language_{number}_level', f'Рівень мови {number}', ', '.join(LANGUAGE_LEVELS.values()) + '.', 'Середній рівень' if number == 1 else '', LANGUAGE_LEVELS.values())
    add('Додаткові відомості', 'religion', 'Релігія', 'Видно лише з окремим дозволом.')
    add('Додаткові відомості', 'relatives_abroad', 'Родичі за кордоном', 'є, немає або невідомо.', 'немає', ANSWERS.values())
    add('Додаткові відомості', 'relatives_abroad_note', 'Примітка про родичів за кордоном')
    samples = {'height_cm': '180', 'weight_kg': '80', 'shoe_size': '43', 'eye_color': 'карі', 'hair_color': 'русяве'}
    for key, label, control, options, _ in FIELDS['appearance']:
        hint = (DATE_HINT if control == 'date' else f"Число від {options['min']} до {options['max']}." if control == 'number'
                else ', '.join(options.values()) + '.' if control == 'select' else '')
        if key == 'height_cm':
            hint += ' Проміжок, як-от 175-180, піде в загальний опис.'
        add('Зовнішність', key, label, hint, samples.get(key, ''), HANDS.values() if control == 'select' else ())
    return tuple(result)


COLUMNS = _columns()
LABELS = {column.key: column.label for column in COLUMNS}
LATIN = str.maketrans('АВСЕТ', 'ABCET')


def text(value, *, decimals=False):
    """Cell as text. Zero and a dash mean that nothing is known."""
    if value is None:
        return ''
    if isinstance(value, (date, datetime)):
        raise ValueError('Excel перетворив значення на дату. Зробіть клітинку текстовою і введіть ще раз.')
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError('потрібен текст.')
    if isinstance(value, float):
        if value.is_integer():
            value = int(value)
        elif not decimals:
            raise ValueError('потрібен текст, а не дробове число.')
        else:
            value = f'{value:.10g}'.replace('.', ',')
    value = ' '.join(str(value).split())
    return '' if value in ('0', '-', '–', '—') else value


def partial_date(value, field, *, future=False):
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        parts = (value.day, value.month, value.year)
    else:
        value = text(value)
        if not value:
            return None, None, None
        found = re.fullmatch(r'(?:(?:(\d{1,2})\.)?(\d{1,2})\.)?(\d{4})', value)
        if not found:
            raise ValueError('потрібно ДД.ММ.РРРР.' if not field.allow_partial else 'потрібно ДД.ММ.РРРР (або ММ.РРРР, або РРРР).')
        parts = tuple(int(part) if part else None for part in found.groups())
    checked = validate_field_date(field, *parts)
    today = date.today()
    if not future and (checked.year, checked.month or 1, checked.day or 1) > (today.year, today.month, today.day):
        raise ValueError('дата ще не настала.')
    return checked.day, checked.month, checked.year


def choice(value, options, extra=None):
    """Code of a readable option; unknown text is never mapped by guess."""
    value = search_key(text(value)).rstrip('.')
    if not value:
        return None
    known = {search_key(label): code for code, label in options.items()} | (extra or {})
    if value not in known:
        raise ValueError('допустимо: ' + ', '.join(options.values()) + '.')
    return known[value]


def answer(value):
    return choice(value, ANSWERS, {'так': 'yes', 'ні': 'no', 'нема': 'no'})


def categories(value):
    found = list(dict.fromkeys(part.upper().translate(LATIN) for part in re.split(r'[\s,;/]+', text(value)) if part))
    wrong = [part for part in found if part not in DRIVING_CATEGORIES]
    if wrong:
        raise ValueError('невідома категорія: ' + ', '.join(wrong)[:50] + '.')
    return found


def parts_dict(prefix, parts):
    return dict(zip((prefix + '_day', prefix + '_month', prefix + '_year'), parts))


def read(source):
    """(facts, skipped): valid values and a readable line for every value left out."""
    facts, skipped = [], []

    def take(key, convert=text):
        try:
            return convert(source.get(key)) or None
        except ValueError as error:
            skipped.append(f'{LABELS[key]}: {error}')

    def day(key, field=DATE_POLICIES['issued'], future=False):
        found = take(key, lambda value: partial_date(value, field, future=future))
        return found if found and any(found) else None

    def iso(key):
        found = day(key)
        return date(*reversed(found)).isoformat() if found else None

    def fact(title, check, **values):
        """One more check of the whole group by the rules of its own form."""
        try:
            check()
        except ValueError as error:
            skipped.append(f'{title}: {error}')
        else:
            facts.append({'title': title, **values})

    for kind, keys in (('phone', ('phone_1', 'phone_2')), ('email', ('email',))):
        for place, key in enumerate(keys, 1):
            value = take(key)
            if value:
                fact(LABELS[key], lambda: contacts.normalized(kind, value), section='contact', kind=kind, value=value, place=place)

    def document(code, **values):
        values = {key: value for key, value in values.items() if value}
        if not any(values.values()):
            return
        for prefix in ('issued', 'expire'):
            if prefix in values:
                values.update(parts_dict(prefix, values.pop(prefix)))
        if 'categories' in values:
            values['categories'] = [{'category': item} for item in values['categories']]
        fact(SCHEMAS[code][0], lambda: documents.checked(values, code), section='document', code=code, data=values)

    kind = take('passport_type', lambda value: choice(value, PASSPORTS, {'паспорт': 'book', 'книжка': 'book', 'id': 'id', 'id картка': 'id', 'айді': 'id'}))
    rules = {'id': (('series', 'для ID-картки серії немає.'), ('number', 'для ID-картки потрібно 9 цифр.'), ('issued_by', 'для ID-картки потрібно 4 цифри органу.')),
             'book': (('series', 'для книжечки потрібно дві літери.'), ('number', 'для книжечки потрібно 6 цифр.'), ('issued_by', 'до 300 символів.'))}
    passport = {}
    for name in ('series', 'number', 'issued_by'):
        value = take('passport_' + name)
        for field, message in rules.get(kind, ()):
            if field == name and value:
                try:
                    value = getattr(PersonValidator, f'validate_passport_{name}_{kind}' if name != 'issued_by' else f'validate_issued_by_{kind}')(value)
                except ValueError:
                    skipped.append(f'{LABELS["passport_" + name]}: {message}')
                    value = None
        passport[name] = value
    document('passport', subtype=kind, **passport, issued=day('passport_issued_date', DATE_FIELDS['passport.passport_issued_date']),
             expire=day('passport_expire_date', DATE_FIELDS['passport.passport_expire_date'], True))
    document('military', subtype=take('military_type', lambda value: choice(value, {item: item for item in MILITARY_KINDS})),
             series=take('military_series'), number=take('military_number'), issued_by=take('military_issued_by'), issued=day('military_issued_date'))
    document('combatant', series=take('combatant_series'), number=take('combatant_number'), issued_by=take('combatant_issued_by'), issued=day('combatant_issued_date'))
    document('driving_license', series=take('driving_series'), number=take('driving_number'), issued=day('driving_issued_date'), categories=take('driving_categories', categories))
    document('reserve_plus', issued=day('reserve_plus_date'))
    groups = {item: item for item in DISABILITY_GROUPS}
    short = {name: group for index, group in enumerate(DISABILITY_GROUPS, 1) for name in (str(index), 'і' * index, 'i' * index, f'{index} група', 'і' * index + ' група')}
    document('disability', subtype=take('disability_group', lambda value: choice(value, groups, short)))
    document('vehicle_senior', number=take('vehicle_senior_number'), issued=day('vehicle_senior_date'))

    dna = {'envelope_number': take('dna_envelope_number'), 'collected_on': iso('dna_collected_on'), 'storage_unit': take('dna_storage_unit')}
    if any(dna.values()):
        fact('ДНК', lambda: medical.validated(None, None, 'dna', dna), section='record', kind='dna', data=dna, place=1)

    def record(kind, title=None, place=1, /, **values):
        if any(values.values()):
            fact(title or PROFILE_LABELS[kind], lambda: profile_records.validate(None, kind, values), section='record', kind=kind, data=values, place=place)

    record('directives', 'Особисте розпорядження', number=take('directive_number'), issued_on=iso('directive_date'))
    for number in (1, 2):
        record('assets', f'Зброя або засіб {number}', number, kind=take(f'asset_{number}_kind'), number=take(f'asset_{number}_number'), issued_on=iso(f'asset_{number}_issued_on'))
    weapon, army_id, note = take('personal_weapon', answer), take('army_id'), take('personal_weapon_note')
    if weapon or army_id or note:
        record('additional', army_id=army_id, personal_weapon=weapon or 'unknown', personal_weapon_note=note)
    record('vehicles', 'Автомобіль', brand=take('vehicle_brand'), plate_number=take('vehicle_plate_number'))

    def imei(value):
        value = text(value)
        if value and not (len(value) == 15 and value.isascii() and value.isdigit()):
            raise ValueError('потрібно рівно 15 цифр.')
        return value
    numbers = [take('imei_1', imei), take('imei_2', imei)]
    for number, value in enumerate(numbers, 1):
        record('imei', f'ІМЕІ {number}', number, imei=value)
    for number in (1, 2):
        record('languages', f'Іноземна мова {number}', number, language=take(f'language_{number}'), level=take(f'language_{number}_level', lambda value: choice(value, LANGUAGE_LEVELS)))
    record('religion', religion=take('religion'))
    abroad, note = take('relatives_abroad', answer), take('relatives_abroad_note')
    if abroad or note:
        record('abroad', relatives_abroad=abroad or 'unknown', note=note)

    appearance, heights = {}, None
    for key, _, control, options, _ in FIELDS['appearance']:
        if control == 'date':
            appearance[key] = iso(key)
        elif control == 'select':
            appearance[key] = take(key, lambda value: choice(value, options))
        elif control == 'number':
            value = take(key, lambda value: text(value, decimals=True))
            if key == 'height_cm' and value and re.fullmatch(r'\d{2,3}\s*[-–—]\s*\d{2,3}', value):
                heights = value
                continue
            appearance[key] = take(key, lambda value: profile_records._number(text(value, decimals=True), options)) if value else None
        else:
            appearance[key] = take(key, lambda value: text(value, decimals=True))
    if heights:
        appearance['general_description'] = '. '.join(filter(None, (appearance['general_description'], f'Зріст: {heights} см')))
    if any(value for key, value in appearance.items() if key != 'measured_on'):
        record('appearance', **appearance)
    return facts, skipped


DOCUMENT_LABELS = {'subtype': 'вид', 'series': 'серія', 'number': 'номер', 'issued': 'дата видачі', 'expire': 'дійсний до', 'issued_by': 'ким видано', 'categories': 'категорії'}


def shown(key, value, options=None):
    if isinstance(value, tuple):
        return format_partial_date(*value)
    if isinstance(value, date):
        return value.strftime('%d.%m.%Y')
    if key == 'categories':
        return ', '.join(row['category'] for row in value)
    if isinstance(options, dict) and value in options:
        return options[value]
    if isinstance(value, float):
        return f'{value:.10g}'.replace('.', ',')
    if isinstance(value, str) and re.fullmatch(r'\d{4}-\d\d-\d\d', value):
        return '.'.join(reversed(value.split('-')))
    return PASSPORTS.get(value, value) if key == 'subtype' else value


def same(key, old, new):
    if key == 'categories':
        return {row['category'] for row in old} == {row['category'] for row in new}
    if isinstance(old, date):
        return old.isoformat() == new
    if isinstance(old, str) and isinstance(new, str):
        loose = (lambda value: re.sub(r'[\s№-]', '', search_key(value))) if key in ('number', 'series', 'plate_number', 'envelope_number') else search_key
        return loose(old) == loose(new)
    return old == new


def document_units(data):
    """Dates are one value, not three independent parts."""
    result = {key: data.get(key) for key in ('subtype', 'series', 'number', 'issued_by')}
    for prefix in ('issued', 'expire'):
        parts = tuple(data.get(f'{prefix}_{part}') for part in ('day', 'month', 'year'))
        result[prefix] = parts if any(parts) else None
    result['categories'] = data.get('categories') or None
    return result


class Plan:
    """What would be written for one person, and what differs."""
    def __init__(self):
        self.ops, self.fills, self.differences = [], [], []

    def differ(self, title, old, new):
        self.differences.append(f'{title}: у програмі «{old}», у файлі «{new}».')

    def merge(self, title, old, new, labels, *, identity=(), options=None, blank=()):
        """Values to add, or None when a different identity means another document or thing."""
        options = options or {}
        empty = lambda key, value: value is None or value == '' or value in blank
        given = {key: value for key, value in new.items() if not empty(key, value)}
        wrong = [key for key in given if not empty(key, old.get(key)) and not same(key, old[key], given[key])]
        for key in wrong:
            self.differ(f'{title}, {labels.get(key, key).lower()}', shown(key, old[key], options.get(key)), shown(key, given[key], options.get(key)))
        if any(key in wrong for key in identity):
            return None
        added = {key: value for key, value in given.items() if empty(key, old.get(key))}
        for key, value in added.items():
            self.fills.append(f'{title}, {labels.get(key, key).lower()}: {shown(key, value, options.get(key))}')
        return added

    def created(self, title, values, labels, options=None, blank=()):
        found = [f'{labels.get(key, key).lower()}: {shown(key, value, (options or {}).get(key))}'
                 for key, value in values.items() if value is not None and value != '' and value not in blank]
        self.fills.append(f'{title} — ' + ', '.join(found) if found else title)


def _contact(db, pid, fact, result, counts):
    if 'contacts' not in counts:
        counts['contacts'] = ContactRepository.list(db, pid) if pid else []
    rows = [row for row in counts['contacts'] if row.is_active and row.contact_type == fact['kind']]
    normal = contacts.normalized(fact['kind'], fact['value'])[1]
    equal = lambda other: other == normal or fact['kind'] == 'phone' and min(len(other), len(normal)) >= 9 and other[-9:] == normal[-9:]
    planned = counts.setdefault(('planned', fact['kind']), [])
    if any(equal(row.normalized_value) for row in rows) or any(equal(other) for other in planned):
        return
    if len(rows) + len(planned) >= fact['place']:  # The column names the place: main or additional.
        result.differ(fact['title'], ', '.join(row.value for row in rows) or '—', fact['value'])
        return
    primary = not planned and not any(row.is_primary for row in rows)
    planned.append(normal)
    result.ops.append(('contact', {'contact_type': fact['kind'], 'value': fact['value'], 'is_primary': primary}))
    result.fills.append(f"{fact['title']}: {fact['value']}")


def _document(db, pid, fact, result, kinds):
    code, title = fact['code'], fact['title']
    if 'documents' not in kinds:
        kinds['documents'] = DocumentRepository.records(db, pid) if pid else []
    rows = kinds['documents']
    if 'types' not in kinds:
        kinds['types'] = document_types(db)
    types = kinds['types']
    if code not in types or not types[code].is_active:
        result.differences.append(f'{title}: тип документа вимкнено, не завантажено.')
        return
    current = next((row for row in rows if row.is_current and row.document_type_id == types[code].id), None)
    new = document_units(fact['data'])
    if current is None:
        result.ops.append(('document', code, None, None, fact['data']))
        result.created(title, new, DOCUMENT_LABELS)
        return
    stored = documents.contents(db, current, types[code])
    added = result.merge(title, document_units(stored), new, DOCUMENT_LABELS, identity=('number', 'series', 'subtype'))
    if not added:
        return
    allowed = {'series', 'number', 'issued_by', 'subtype', 'expiry_mode', 'extra'} | {f'{a}_{b}' for a in ('issued', 'expire') for b in ('day', 'month', 'year')}
    data = {key: value for key, value in stored.items() if key in allowed}
    if stored.get('categories'):
        data['categories'] = [{key: value for key, value in row.items() if key != 'id'} for row in stored['categories']]
    for key in added:
        data.update({name: value for name, value in fact['data'].items() if name == key or name.startswith(key + '_') and key in ('issued', 'expire')})
    if 'expire' in added:
        data['expiry_mode'] = 'date'
    try:
        documents.checked(data, code, stored.get('subtype'))
    except ValueError as error:
        del result.fills[-len(added):]
        result.differences.append(f'{title}: не доповнено. {error}')
        return
    result.ops.append(('document', code, current.id, current.revision, data))


IDENTITY = {'assets': ('number',), 'imei': ('imei',), 'languages': ('language',), 'directives': ('number',), 'dna': ('envelope_number',), 'vehicles': ('plate_number', 'brand')}


def _record(db, pid, fact, result, cache):
    kind, title, new = fact['kind'], fact['title'], fact['data']
    fields = medical.FORM_FIELDS['dna'] if kind == 'dna' else FIELDS[kind]
    labels = {field[0]: field[1] for field in fields}
    options = {field[0]: field[3] for field in fields if field[2] == 'select'}
    if kind not in cache:
        cache[kind] = (MedicalRepository.rows(db, 'dna', pid) if kind == 'dna' else ProfileRecordRepository.rows(db, kind, pid)) if pid else []
    blank = ('unknown',)
    identity = ()
    if kind in SINGLE:
        row = next(iter(cache[kind]), None)
        # A note explains its own answer, so it is not added to a different one.
        identity = {'abroad': ('relatives_abroad',)}.get(kind, ())
        if kind == 'additional' and row and row.personal_weapon not in ('unknown', new['personal_weapon']) and new['personal_weapon'] != 'unknown' and new['personal_weapon_note']:
            new = {**new, 'personal_weapon_note': None}
    else:
        key = next((name for name in IDENTITY[kind] if new.get(name)), None)
        matches = [row for row in cache[kind] if key and getattr(row, key) and same(key, getattr(row, key), new[key])]
        planned = cache.setdefault(('planned', kind), [])
        if any(key and same(key, other.get(key) or '', new[key]) for other in planned):
            return
        active = [row for row in cache[kind] if not getattr(row, 'is_removed', False) and not getattr(row, 'returned_on', None)]
        row = next((row for row in matches if row in active), None) or next(iter(matches), None)
        if row is not None and row not in active:
            result.differences.append(f'{title}: такий запис у програмі позначено як {"прибраний" if getattr(row, "is_removed", False) else "повернений"}.')
            return
        if row is None:
            if len(active) + len(planned) >= fact['place']:
                name = key or next(name for name, value in new.items() if value)
                result.differ(title, ', '.join(str(shown(name, getattr(other, name), options.get(name)) or '—') for other in active), shown(name, new[name], options.get(name)))
                return
            planned.append(new)
    if row is None:
        result.ops.append(('record', kind, None, None, new))
        result.created(title, new, labels, options, blank)
        return
    stored = {name: getattr(row, name) for name in labels}
    added = result.merge(title, stored, new, labels, identity=identity, options=options, blank=blank)
    if added:
        result.ops.append(('record', kind, row.id, row.revision, {**{name: value.isoformat() if isinstance(value, date) else value for name, value in stored.items()}, **added}))


def document_types(db):
    return {row.code: row for row in DocumentRepository.types(db)}


def plan(db, pid, facts, result=None, *, types=None):
    """pid=None describes a person who is not created yet."""
    result = result or Plan()
    cache = {'types': types} if types else {}
    for fact in facts:
        {'contact': _contact, 'document': _document, 'record': _record}[fact['section']](db, pid, fact, result, cache)
    return result


def apply(db, actor, pid, ops):
    """Call inside joined_writes: each service takes part in one transaction."""
    for op in ops:
        if op[0] == 'contact':
            contacts.mutate(db, pid, op[1])
        elif op[0] == 'document':
            _, code, key, revision, data = op
            documents.save(db, actor, pid, code, data, key=key, revision=revision)
        elif op[0] == 'record':
            _, kind, key, revision, data = op
            (medical if kind == 'dna' else profile_records).save(db, actor, pid, kind, data, key=key, revision=revision)
