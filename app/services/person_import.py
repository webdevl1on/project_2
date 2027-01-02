"""People from Excel: preview first, then one atomic save.

New people are created; for known ones only empty places are filled. Previews hold
personal data, so they stay in process memory and never reach the disk.
"""
from io import BytesIO
import re
import secrets
from threading import Lock
import time
from datetime import date
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation

from app.database.transactions import joined_writes, service_transaction
from app.date_fields import DATE_FIELDS
from app.name_cases import CASES, NAME_PARTS, SEXES as SEX_LABELS, SHEETS
from app.repositories.name_case_repository import NameCaseRepository
from app.repositories.person_repository import PersonRepository
from app.services import name_cases, name_dictionary_import
from app.services import person_import_details as details
from app.services.person_import_details import Column, partial_date, text
from app.services.person_registration import register_person
from app.services.service_person_checking import ServicePersonCheck
from app.services.service_person_rank import ServicePersonRankFunc
from app.utils.date_utils import format_partial_date
from app.validators.name_cases import search_key, word
from app.validators.person_validator import PersonValidator

SHEET = 'Люди'
LIMIT = 5 * 1024 * 1024
MAX_ROWS = 3000
FIRST_ROW = 4
TTL = 3600
MAIN = 'Основне'
SEXES = {'ч': 'male', 'чол': 'male', 'чоловіча': 'male', 'чоловік': 'male',
         'ж': 'female', 'жін': 'female', 'жіноча': 'female', 'жінка': 'female'}
COLUMNS = (
    Column('surname', 'Прізвище', True, 'У називному відмінку.', 'Прикладенко', MAIN),
    Column('name', 'Ім’я', True, 'У називному відмінку.', 'Зразок', MAIN),
    Column('patronymic', 'По батькові', False, 'У називному відмінку.', 'Тестович', MAIN),
    Column('sex', 'Стать', False, 'ч або ж. Якщо порожньо, програма запропонує за по батькові.', 'ч', MAIN, ('ч', 'ж')),
    Column('birth_date', 'Дата народження', False, 'ДД.ММ.РРРР. Якщо відомо не все: ММ.РРРР або РРРР.', '15.03.1990', MAIN),
    Column('tax_number', 'РНОКПП', False, '10 цифр, разом із нулем на початку.', '0000000000', MAIN),
    Column('personal_number', 'Номер жетона', False, 'Як на жетоні, до 100 символів.', 'А-000000', MAIN),
    Column('rank', 'Військове звання', False, 'Чинне звання з аркуша «Звання». Для нової людини обов’язкове.', 'солдат', MAIN),
    Column('rank_order_number', 'Номер наказу про звання', False, 'До 50 символів.', '12-РС', MAIN),
    Column('rank_order_date', 'Дата наказу про звання', False, 'ДД.ММ.РРРР, можна ММ.РРРР або РРРР.', '01.02.2024', MAIN),
    *details.COLUMNS,
)
LABELS = {column.key: column.label for column in COLUMNS}


def header_key(value):
    return search_key(str(value or '')).replace('*', '').strip()


def template(db):
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    names = [rank.nominative for rank in PersonRepository.ranks(db)]
    fills = ('FFE8EFE0', 'FFE6EEF8')
    groups = list(dict.fromkeys(column.group for column in COLUMNS))
    for index, column in enumerate(COLUMNS, 1):
        fill = PatternFill('solid', fgColor=fills[groups.index(column.group) % 2])
        for row, value in enumerate((column.key, column.label + (' *' if column.required else ''), column.sample), 1):
            cell = sheet.cell(row, index, value or None)
            cell.number_format = '@'
            cell.fill = fill if row < 3 else PatternFill('solid', fgColor='FFF0F0F0')
            cell.font = Font(bold=row == 2, italic=row == 3, color='FF808080' if row != 2 else None)
            cell.alignment = Alignment(wrap_text=row == 2, vertical='center')
        letter = sheet.cell(1, index).column_letter
        sheet.column_dimensions[letter].width = 22
        sheet.column_dimensions[letter].number_format = '@'  # Keeps leading zeros and dates exactly as typed.
        formula = f"'Звання'!$A$2:$A${len(names) + 1}" if column.key == 'rank' and names else f'"{",".join(column.choices)}"' if column.choices else None
        if formula:
            choice = DataValidation(type='list', formula1=formula, allow_blank=True, showErrorMessage=False)
            choice.add(f'{letter}{FIRST_ROW}:{letter}{MAX_ROWS + FIRST_ROW - 1}')
            sheet.add_data_validation(choice)
    sheet.freeze_panes = f'D{FIRST_ROW}'
    guide = book.create_sheet('Пояснення')
    guide.append(['Розділ', 'Назва в базі', 'Колонка', 'Обов’язкова', 'Що писати'])
    for column in COLUMNS:
        guide.append([column.group, column.key, column.label, 'так' if column.required else 'ні', column.hint])
    guide.append([])
    for note in ('Людей вписуйте на аркуші «Люди» з четвертого рядка. Перші три рядки не змінюйте й не видаляйте.',
                 'Непотрібні колонки можна прибрати. 0 або риска означають, що даних немає.',
                 'Фото, скани документів і татуювання додаються в анкеті.'):
        guide.append([note])
    for letter, width in zip('ABCDE', (30, 26, 44, 14, 70)):
        guide.column_dimensions[letter].width = width
    ranks = book.create_sheet('Звання')
    ranks.append(['Звання'])
    for name in names:
        ranks.append([name])
    ranks.column_dimensions['A'].width = 30
    for extra in (guide, ranks):
        for cell in extra[1]:
            cell.font = Font(bold=True)
    output = BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


def tax_warnings(number, sex, birth):
    """The number encodes birthday, sex and a check digit. Mismatches are typos to review, not proof."""
    digits = [int(char) for char in number]
    result = []
    if sum(a * b for a, b in zip((-1, 5, 7, 9, 4, 6, 10, 5, 7), digits)) % 11 % 10 != digits[9]:
        result.append('РНОКПП: контрольна цифра не сходиться, перевірте номер.')
    if None not in birth and int(number[:5]) != (date(birth[2], birth[1], birth[0]) - date(1899, 12, 31)).days:
        result.append('РНОКПП не відповідає даті народження.')
    if sex and (digits[8] % 2 == 1) != (sex == 'male'):
        result.append('РНОКПП не відповідає статі.')
    return result


def suggested_sex(patronymic):
    """Only an unmistakable ending, always confirmed by the person on review."""
    value = search_key(patronymic)
    return 'male' if value.endswith('ич') else 'female' if value.endswith(('вна', 'ична')) else None


def parse_row(source, ranks):
    problems, result = [], {}

    def take(key, convert):
        try:
            result[key] = convert(source.get(key))
        except ValueError as error:
            problems.append(f'{LABELS[key]}: {error}')

    for key in NAME_PARTS:
        take(key, lambda value, key=key: word(text(value), required=key != 'patronymic'))

    def gender(value):
        value = text(value).casefold().rstrip('.')
        if value and value not in SEXES:
            raise ValueError('вкажіть ч або ж.')
        return SEXES.get(value)

    def tax(value):
        value = text(value)
        if value and not (value.isascii() and value.isdigit() and len(value) == 10):
            lost = value.isdigit() and len(value) < 10
            raise ValueError('потрібно рівно 10 цифр.' + (' Можливо, Excel прибрав нуль на початку.' if lost else ''))
        return value or None

    def dog_tag(value):
        value = text(value)
        if len(value) > 100:
            raise ValueError('до 100 символів.')
        return value or None

    def rank(value):
        value = text(value)
        if value and search_key(value) not in ranks:
            raise ValueError(f'«{value[:50]}» немає у списку звань.')
        return ranks.get(search_key(value))

    def order(value):
        value = text(value)
        if len(value) > 50:
            raise ValueError('до 50 символів.')
        return PersonValidator.validate_person_rank(value)

    take('sex', gender)
    take('birth_date', lambda value: partial_date(value, DATE_FIELDS['person.birth_date']))
    take('tax_number', tax)
    take('personal_number', dog_tag)
    take('rank', rank)
    take('rank_order_number', order)
    take('rank_order_date', lambda value: partial_date(value, DATE_FIELDS['rank.rank_order_date']))
    return result, problems


def read_people(content, ranks):
    if len(content) > LIMIT:
        raise ValueError('Файл перевищує 5 МБ.')
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 50 * 1024 * 1024:
                raise ValueError('Розпакований файл перевищує 50 МБ.')
        book = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except (BadZipFile, OSError, KeyError, InvalidFileException, ParseError) as error:
        raise ValueError('Не вдалося прочитати файл .xlsx.') from error
    try:
        if SHEET not in book.sheetnames:
            raise ValueError(f'Немає аркуша «{SHEET}». Скористайтеся шаблоном.')
        lines = book[SHEET].iter_rows()
        known = {column.key: column for column in COLUMNS}
        header = [header_key(cell.value) for cell in next(lines, ())]
        keys = [name if name in known else None for name in header]
        used = [key for key in keys if key]
        if len(used) != len(set(used)):
            raise ValueError('Одна з колонок повторюється.')
        missing = [column.key for column in COLUMNS if column.required and column.key not in used]
        if missing:
            raise ValueError('У першому рядку немає колонок: ' + ', '.join(missing) + '. Завантажте новий шаблон і перенесіть людей до нього.')
        labels, samples = ({key: cell.value for key, cell in zip(keys, next(lines, ())) if key} for _ in range(2))
        if any(header_key(labels.get(key)) != header_key(LABELS[key]) or header_key(samples.get(key)) != header_key(known[key].sample)
               for key in ('surname', 'name')):
            raise ValueError('Рядки 2 (опис) і 3 (зразок) мають лишатися такими, як у шаблоні. Людей програма читає з четвертого рядка.')
        ignored = [name for name, key in zip(header, keys) if name and not key]
        rows, errors = [], []
        for number, cells in enumerate(lines, FIRST_ROW):
            picked = [(key, cell) for key, cell in zip(keys, cells) if key]
            if not any(cell.value is not None and str(cell.value).strip() for _, cell in picked):
                continue
            if len(rows) + len(errors) >= MAX_ROWS:
                raise ValueError(f'За один раз можна завантажити до {MAX_ROWS} людей.')
            formulas = [LABELS[key] for key, cell in picked if cell.data_type == 'f']
            if formulas:
                errors.append({'row': number, 'problems': ['Є формула: ' + ', '.join(formulas) + '. Вставте замість неї значення.']})
                continue
            broken = [LABELS[key] for key, cell in picked if cell.data_type == 'e']
            source = {key: cell.value for key, cell in picked if cell.data_type != 'e'}
            values, problems = parse_row(source, ranks)
            facts, skipped = details.read(source)
            skipped += [f'{label}: у клітинці помилка Excel.' for label in broken]
            if problems:
                errors.append({'row': number, 'problems': problems})
            else:
                rows.append({'row': number, 'values': values, 'facts': facts, 'skipped': skipped})
    finally:
        book.close()
    if not rows and not errors:
        raise ValueError('На аркуші немає жодної людини. Вписуйте людей з четвертого рядка.')
    return rows, errors, ignored


def full_key(values):
    return tuple(search_key(values[key]) for key in NAME_PARTS)


def same_person_possible(first, second):
    """Names match; only contradicting patronymics or birthdays prove different people."""
    if first['key'][2] and second['key'][2] and first['key'][2] != second['key'][2]:
        return False
    return all(a is None or b is None or a == b for a, b in zip(first['birth'], second['birth']))


def certainly_same(first, second):
    """Full name with patronymic and a complete birthday are equal."""
    return bool(first['key'] == second['key'] and first['key'][2]) and None not in first['birth'] and first['birth'] == second['birth']


def classify(db, rows):
    """Compare with every stored name, former ones included, and with the file itself."""
    by_name, by_tax, tags, people = {}, {}, {}, {}
    for person, name in PersonRepository.identity_rows(db):
        key = full_key({part: getattr(name, part) if name else None for part in NAME_PARTS})
        entry = {'id': person.person_id, 'key': key, 'birth': (person.birth_day, person.birth_month, person.birth_year), 'tax': person.tax_number}
        people[person.person_id] = person
        by_name.setdefault(key[:2], []).append(entry)
        if person.tax_number:
            by_tax.setdefault(person.tax_number, []).append(entry)
        if person.personal_number:
            tags[person.personal_number] = person.person_id
    file_names, file_tax, taken, errors = {}, {}, {}, []

    def refuse(item, message):
        errors.append({'row': item['row'], 'problems': [message]})

    for item in rows:
        values = item['values']
        entry = {'row': item['row'], 'key': full_key(values), 'birth': tuple(values['birth_date'])}
        item.update(status='new', notes=[], person_id=None, can_add=True, can_fill=False, sex_guessed=False)
        number = values['tax_number']
        if number:
            if number in file_tax:
                refuse(item, f'Такий самий РНОКПП у рядку {file_tax[number]}.')
            file_tax.setdefault(number, item['row'])
        owners = by_tax.get(number, []) if number else []
        similar = [other for other in by_name.get(entry['key'][:2], []) if same_person_possible(entry, other)]
        ids = {other['id'] for other in similar}
        twins = [other for other in file_names.get(entry['key'][:2], []) if same_person_possible(entry, other)]
        if owners:
            item.update(status='exists', person_id=owners[0]['id'], can_fill=True)
            if not any(owner['key'] == entry['key'] for owner in owners):
                item['notes'].append('У програмі з цим РНОКПП записано інше ПІБ. Перевірте; ПІБ не змінюється.')
                if not any(a == b for owner in owners for a, b in zip(owner['key'][:2], entry['key'][:2])):
                    item.update(status='possible', can_add=False)
        elif similar:
            clash = any(number and other['tax'] for other in similar)  # Another number: by_tax did not find it.
            item.update(person_id=similar[0]['id'], can_fill=len(ids) == 1 and not clash)
            if item['can_fill'] and any(certainly_same(entry, other) for other in similar):
                item['status'] = 'exists'
            else:
                item['status'] = 'possible'
                item['notes'].append('У програмі вже є людина з таким ПІБ' + (', але з іншим РНОКПП.' if clash else '. Таких кілька.' if len(ids) > 1 else '.'))
        elif twins:
            item['status'] = 'possible'
            item['notes'].append(f'Схожий запис у рядку {twins[0]["row"]}.')
        person = people.get(item['person_id']) if item['can_fill'] else None
        sex = values['sex'] or (person.sex if person else None)
        if not sex:
            sex = suggested_sex(values['patronymic'])
            item['sex_guessed'] = bool(sex)
        item['sex'] = sex
        if item['status'] == 'exists':
            if item['person_id'] in taken:
                refuse(item, f'Це та сама людина, що й у рядку {taken[item["person_id"]]}.')
            taken.setdefault(item['person_id'], item['row'])
        else:
            lacks = [message for missing, message in ((not sex, 'Стать: вкажіть ч або ж.'), (not values['rank'], 'Військове звання: оберіть звання.')) if missing]
            if lacks and item['person_id']:
                item['can_add'] = False
            elif lacks:
                errors.append({'row': item['row'], 'problems': lacks})
            file_names.setdefault(entry['key'][:2], []).append(entry)
        if number:
            item['notes'] += tax_warnings(number, sex, values['birth_date'])
        tag = values['personal_number']
        if tag:
            if tag in tags and (tags[tag] is None or tags[tag] != item['person_id']):
                item['notes'].append('Такий номер жетона вже є в іншої людини.')
            tags.setdefault(tag, None)
    return errors


class Dictionary:
    """Verified forms of each distinct word; unknown words are collected, never guessed."""
    def __init__(self, db):
        self.db, self.known, self.missing = db, {}, {}

    def forms(self, kind, sex, base):
        key = (kind, sex, search_key(base))
        if key not in self.known:
            entry = NameCaseRepository.find(self.db, *key)
            ready = entry and entry.is_verified and all(getattr(entry, case) for case in CASES)
            self.known[key] = {case: getattr(entry, case) for case in CASES} if ready else None
            if not ready:
                plain = re.sub(r'[^\s\-‐‑]+', lambda part: part[0].capitalize(), base) if base.isupper() else base
                self.missing[key] = {'kind': kind, 'sex': sex, 'base': entry.base_form if entry else plain, 'count': 0,
                                     'forms': {case: getattr(entry, case) or '' for case in CASES} if entry else {}}
        if self.known[key] is None:
            self.missing[key]['count'] += 1
            return None
        # A name written in capitals keeps capitals in every case.
        return {case: value.upper() if base.isupper() and len(base) > 1 else value for case, value in self.known[key].items()}

    def person(self, values, sex):
        result = {}
        for kind in NAME_PARTS:
            base = values[kind]
            found = self.forms(kind, sex, base) if base and sex else None
            if found:
                result.update({f'{kind}_{case}': value for case, value in found.items() if case != 'nominative'})
                result[f'{kind}_verified'] = True
        return result


def base_plan(db, item, titles, dictionary):
    """Empty main values of a known person. The name itself is never changed."""
    result, values = details.Plan(), item['values']
    person = PersonRepository.get_by_id(db, item['person_id'])
    changes = {}
    for key in ('tax_number', 'personal_number'):
        old = getattr(person, key)
        if values[key] and not old:
            changes[key] = values[key]
            result.fills.append(f'{LABELS[key]}: {values[key]}')
        elif values[key] and old != values[key]:
            result.differ(LABELS[key], old, values[key])
    if item['sex'] and not person.sex:
        changes['sex'] = item['sex']
        result.fills.append(f'Стать: {SEX_LABELS[item["sex"]].lower()}')
    elif values['sex'] and values['sex'] != person.sex:
        result.differ('Стать', SEX_LABELS[person.sex].lower(), SEX_LABELS[values['sex']].lower())
    stored, given = (person.birth_day, person.birth_month, person.birth_year), tuple(values['birth_date'])
    if any(given) and stored != given:
        if all(old is None or old == new for old, new in zip(stored, given)):
            changes.update(details.parts_dict('birth', given))
            result.fills.append(f'Дата народження: {format_partial_date(*given)}')
        elif not all(new is None or old == new for old, new in zip(stored, given)):
            result.differ('Дата народження', format_partial_date(*stored), format_partial_date(*given))
    if changes:
        result.ops.append(('person', changes))
    _rank_plan(db, item, titles, result)
    name = PersonRepository.current_name(db, item['person_id'])
    if name and not NameCaseRepository.personal(db, name.person_name_id):
        forms = dictionary.person({kind: getattr(name, kind) for kind in NAME_PARTS}, item['sex'])
        if forms:
            result.ops.append(('cases', forms))
            result.fills.append('Відмінки ПІБ з довідника')
    return result


def _rank_plan(db, item, titles, result):
    values, pid = item['values'], item['person_id']
    if not values['rank']:
        return
    current = PersonRepository.current_rank(db, pid)
    order = {'rank_order_number': values['rank_order_number'], **details.parts_dict('rank_order', values['rank_order_date'])}
    if current is None:
        if PersonRepository.person_rank_by_rank(db, pid, values['rank']):
            result.differences.append('Звання є в історії людини, але не позначене чинним.')
            return
        result.ops.append(('rank', {'rank_id': values['rank'], **order}))
        result.fills.append(f'Звання: {titles[values["rank"]]}')
        return
    if current.rank_id != values['rank']:
        result.differ('Звання', titles[current.rank_id], titles[values['rank']])
        return
    stored = (current.rank_order_day, current.rank_order_month, current.rank_order_year)
    given = values['rank_order_date']
    if current.rank_order_number and order['rank_order_number'] and current.rank_order_number != order['rank_order_number']:
        result.differ('Номер наказу про звання', current.rank_order_number, order['rank_order_number'])
        return
    if any(stored) and any(given) and stored != given:
        result.differ('Дата наказу про звання', format_partial_date(*stored), format_partial_date(*given))
        return
    data = {'rank_id': current.rank_id, 'rank_order_number': current.rank_order_number or order['rank_order_number'],
            **details.parts_dict('rank_order', stored if any(stored) else given)}
    if data['rank_order_number'] != current.rank_order_number or any(given) and not any(stored):
        result.ops.append(('rank_order', current.person_rank_id, data))
        result.fills.append('Наказ про звання')


def analyse(db, rows):
    """Statuses, plans and missing dictionary words for already parsed rows."""
    errors = classify(db, rows)
    titles = {rank.rank_id: rank.nominative for rank in PersonRepository.ranks(db)}
    dictionary, types = Dictionary(db), details.document_types(db)
    for item in rows:
        values, item['plan'] = item['values'], None
        if item['can_fill']:
            result = details.plan(db, item['person_id'], item['facts'], base_plan(db, item, titles, dictionary), types=types)
            item['plan'] = {'ops': result.ops, 'fills': result.fills, 'differences': result.differences}
        if item['status'] == 'new' or item['status'] == 'possible' and item['can_add']:
            item['cases'] = dictionary.person(values, item['sex'])
        item['more'] = details.plan(db, None, item['facts'], types=types).fills if item['status'] != 'exists' else []
        item['shown'] = {
            'person': ' '.join(filter(None, (values[kind] for kind in NAME_PARTS))),
            'sex': {'male': 'ч', 'female': 'ж'}.get(item['sex'], '—'),
            'birth': format_partial_date(*values['birth_date']) if any(values['birth_date']) else '—',
            'rank': titles.get(values['rank'], '—'),
            'order': ' від '.join(filter(None, ('№ ' + values['rank_order_number'] if values['rank_order_number'] else '',
                format_partial_date(*values['rank_order_date']) if any(values['rank_order_date']) else ''))) or '—'}
    return errors, sorted(dictionary.missing.values(), key=lambda entry: (list(NAME_PARTS).index(entry['kind']), entry['sex'], search_key(entry['base'])))


def summary(rows, errors, missing, ignored):
    counts = {'new': 0, 'fill': 0, 'possible': 0, 'exists': 0}
    for item in rows:
        counts['fill' if item['status'] == 'exists' and item['plan']['ops'] else item['status']] += 1
    return {'rows': rows, 'errors': sorted(errors, key=lambda item: item['row']), 'ignored': ignored, 'missing': missing,
            'skipped': sum(len(item['skipped']) for item in rows), 'guessed': sum(item['sex_guessed'] for item in rows),
            'counts': {**counts, 'errors': len(errors)}}


def preview(db, content):
    ranks = {search_key(rank.nominative): rank.rank_id for rank in PersonRepository.ranks(db)}
    rows, errors, ignored = read_people(content, ranks)
    found, missing = analyse(db, rows)
    return summary(rows, errors + found, missing, ignored)


_previews, _lock = {}, Lock()


def _expire():
    for key in [key for key, item in _previews.items() if item[0] < time.monotonic()]:
        del _previews[key]


def remember(prepared, owner):
    with _lock:
        _expire()
        for key in [key for key, item in _previews.items() if item[1] == str(owner)]:
            del _previews[key]
        token = secrets.token_urlsafe(32)
        _previews[token] = (time.monotonic() + TTL, str(owner), prepared)
        return token


def recall(token, owner):
    with _lock:
        _expire()
        item = _previews.get(token)
        if item is None or item[1] != str(owner):
            raise ValueError('Перевірка застаріла або вже збережена. Завантажте файл ще раз.')
        return item[2]


def missing_workbook(token, owner):
    """The usual dictionary workbook with the missing words already listed."""
    words = recall(token, owner)['missing']
    book = load_workbook(BytesIO(name_dictionary_import.empty_template()))
    for title, (kind, sex) in SHEETS.items():
        for entry in words:
            if (entry['kind'], entry['sex']) == (kind, sex):
                book[title].append([entry['base'], *(entry['base'] if case == 'nominative' else entry['forms'].get(case) or None for case in CASES)])
    output = BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


def save_words(db, token, owner, words):
    """Store completely filled missing words once; they then apply to everyone in the file."""
    prepared = recall(token, owner)
    known = {(entry['kind'], entry['sex'], entry['base']): entry for entry in prepared['missing']}
    chosen = []
    if not isinstance(words, list) or len(words) > len(known):
        raise ValueError('Некоректний список слів.')
    for given in words:
        entry = known.get((given.get('kind'), given.get('sex'), given.get('base'))) if isinstance(given, dict) else None
        if entry is None or not isinstance(given.get('forms'), dict):
            raise ValueError('Некоректний список слів.')
        forms = {case: given['forms'].get(case) or '' for case in CASES if case != 'nominative'}
        entry['forms'] = forms  # Typed text survives an error in another word.
        if any(isinstance(value, str) and value.strip() for value in forms.values()):
            chosen.append((entry, forms))
    if not chosen:
        raise ValueError('Заповніть відмінки хоча б одного слова.')
    with service_transaction(db, immediate=True), joined_writes(db):
        for entry, forms in chosen:
            data = {'kind': entry['kind'], 'sex': entry['sex'], 'base_form': entry['base'], 'nominative': entry['base'], **forms}
            old = NameCaseRepository.find(db, entry['kind'], entry['sex'], search_key(entry['base']))
            try:
                name_cases.save_dictionary(db, data, key=old.id if old else None, revision=old.revision if old else None, verified=True)
            except ValueError as error:
                raise ValueError(f'{entry["base"]}: {error}') from error
    errors, missing = analyse(db, prepared['rows'])
    typed = {(entry['kind'], entry['sex'], entry['base']): entry['forms'] for entry in prepared['missing']}
    for entry in missing:
        entry['forms'] = typed.get((entry['kind'], entry['sex'], entry['base'])) or entry['forms']
    fresh = summary(prepared['rows'], errors, missing, prepared['ignored'])
    return fresh, remember(fresh, owner), len(chosen)


def _fill(db, actor, item):
    """Main values of a known person, then the rest through the shared services."""
    pid = item['person_id']
    for op in item['plan']['ops']:
        if op[0] == 'person':
            person = PersonRepository.get_by_id(db, pid)
            if 'tax_number' in op[1]:
                ServicePersonCheck.ensure_tax_number_is_unique(op[1]['tax_number'], db, exclude_person_id=pid)
            for key, value in op[1].items():
                setattr(person, key, value)
            db.flush()
        elif op[0] == 'rank':
            ServicePersonRankFunc.add_rank(pid, op[1], db)
        elif op[0] == 'rank_order':
            ServicePersonRankFunc.update_person_rank(op[1], op[2], db)
        elif op[0] == 'cases':
            person = PersonRepository.get_by_id(db, pid)
            name_cases.save_personal(db, PersonRepository.current_name(db, pid), person.sex, op[1])
            db.flush()
    details.apply(db, actor, pid, item['plan']['ops'])


def _create(db, actor, item):
    values = item['values']
    person = register_person(db, {
        **{key: values[key] for key in (*NAME_PARTS, 'tax_number', 'personal_number', 'rank_order_number')},
        'sex': item['sex'], **details.parts_dict('birth', values['birth_date']), 'rank_id': values['rank'],
        **details.parts_dict('rank_order', values['rank_order_date']), **item['cases'],
    })
    details.apply(db, actor, person.person_id, details.plan(db, person.person_id, item['facts']).ops)


def confirm(db, token, owner, choices, *, accept_skipped=False, accept_sex=False):
    """choices: {row: 'new' or 'same'} for possible duplicates; the others are left out.

    The preview is taken first, so a double click cannot save the file twice.
    """
    with _lock:
        _expire()
        kept = _previews.get(token)
        if kept is None or kept[1] != str(owner):
            raise ValueError('Перевірка застаріла або вже збережена. Завантажте файл ще раз.')
        del _previews[token]
    prepared = kept[2]
    actor = db.info.get('access_actor')
    try:
        if prepared['errors']:
            raise ValueError('Спочатку виправте помилки у файлі.')
        if prepared['skipped'] and not accept_skipped:
            raise ValueError('Підтвердьте, що значення з помилками можна не завантажувати.')
        if prepared['guessed'] and not accept_sex:
            raise ValueError('Підтвердьте стать, яку визначено за по батькові.')
        with service_transaction(db, immediate=True):
            fresh = [{key: row[key] for key in ('row', 'values', 'facts', 'skipped')} for row in prepared['rows']]
            errors, _ = analyse(db, fresh)
            state = lambda rows: [(row['status'], row['person_id'], row['can_add'], row['can_fill'], row['plan']) for row in rows]
            if errors or state(fresh) != state(prepared['rows']):
                raise ValueError('Дані в програмі змінилися після перевірки. Завантажте файл ще раз.')
            add, fill = [], []
            for row in fresh:
                choice = {'new': 'new', 'exists': 'same'}.get(row['status']) or choices.get(row['row'])
                if choice == 'new' and row['can_add']:
                    add.append(row)
                elif choice == 'same' and row['can_fill'] and row['plan']['ops']:
                    fill.append(row)
            if not add and not fill:
                raise ValueError('Немає що зберігати.')
            if len({row['person_id'] for row in fill}) != len(fill):
                raise ValueError('Два рядки вибрано для однієї людини. Залиште один.')
            with joined_writes(db):
                for action, chosen in ((_create, add), (_fill, fill)):
                    for row in chosen:
                        try:
                            action(db, actor, row)
                        except ValueError as error:
                            raise ValueError(f'Рядок {row["row"]}: {error}') from error
    except Exception:
        with _lock:
            _previews[token] = kept
        raise
    return {'added': len(add), 'filled': len(fill), 'skipped': len(fresh) - len(add) - len(fill)}
