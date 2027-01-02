"""People from Excel: one value per person, preview first, then one atomic save.

Previews hold personal data, so they stay in process memory and never reach the disk.
"""
from datetime import date, datetime
from io import BytesIO
import re
import secrets
from threading import Lock
import time
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation

from app.database.transactions import service_transaction
from app.date_fields import DATE_FIELDS
from app.repositories.person_repository import PersonRepository
from app.services.person_registration import register_person
from app.utils.date_utils import format_partial_date, validate_field_date
from app.validators.name_cases import search_key, word
from app.validators.person_validator import PersonValidator

SHEET = 'Люди'
LIMIT = 5 * 1024 * 1024
MAX_ROWS = 3000
TTL = 1200
# key, header, required, explanation, synthetic example
COLUMNS = (
    ('surname', 'Прізвище', True, 'У називному відмінку.', 'Прикладенко'),
    ('name', 'Ім’я', True, 'У називному відмінку.', 'Тест'),
    ('patronymic', 'По батькові', False, 'У називному відмінку.', 'Зразкович'),
    ('sex', 'Стать', True, 'ч або ж.', 'ч'),
    ('birth', 'Дата народження', False, 'ДД.ММ.РРРР. Якщо відомо не все: ММ.РРРР або РРРР.', '15.03.1990'),
    ('tax_number', 'РНОКПП', False, '10 цифр, разом із нулем на початку.', '0000000000'),
    ('personal_number', 'Номер жетона', False, 'Як на жетоні, до 100 символів.', 'А-000000'),
    ('rank', 'Військове звання', True, 'Чинне звання зі списку на аркуші «Звання».', 'солдат'),
    ('rank_order_number', 'Номер наказу про звання', False, 'До 50 символів.', '12-РС'),
    ('rank_order', 'Дата наказу про звання', False, 'ДД.ММ.РРРР, можна ММ.РРРР або РРРР.', '01.02.2024'),
)
LABELS = {key: label for key, label, *_ in COLUMNS}
SEXES = {'ч': 'male', 'чол': 'male', 'чоловіча': 'male', 'чоловік': 'male',
         'ж': 'female', 'жін': 'female', 'жіноча': 'female', 'жінка': 'female'}


def header_key(value):
    return search_key(str(value or '')).replace('*', '').strip()


def template(db):
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    names = [rank.nominative for rank in PersonRepository.ranks(db)]
    for index, (key, label, required, *_) in enumerate(COLUMNS, 1):
        cell = sheet.cell(1, index, label + (' *' if required else ''))
        cell.font = Font(bold=True)
        cell.fill = PatternFill('solid', fgColor='FFE8EFE0' if required else 'FFF0F0F0')
        cell.alignment = Alignment(wrap_text=True, vertical='center')
        column = sheet.column_dimensions[cell.column_letter]
        column.width = 22
        column.number_format = '@'  # Keeps leading zeros and dates exactly as typed.
        formula = '"ч,ж"' if key == 'sex' else f"'Звання'!$A$2:$A${len(names) + 1}" if key == 'rank' and names else None
        if formula:
            choice = DataValidation(type='list', formula1=formula, allow_blank=True)
            choice.add(f'{cell.column_letter}2:{cell.column_letter}{MAX_ROWS + 1}')
            sheet.add_data_validation(choice)
    sheet.freeze_panes = 'A2'
    guide = book.create_sheet('Пояснення')
    guide.append(['Колонка', 'Обов’язкова', 'Що писати', 'Приклад'])
    for _, label, required, hint, example in COLUMNS:
        guide.append([label, 'так' if required else 'ні', hint, example])
        guide.cell(guide.max_row, 4).number_format = '@'
    guide.append([])
    guide.append(['Людей вписуйте на аркуші «Люди» з другого рядка. Назви колонок не змінюйте.'])
    for letter, width in zip('ABCD', (28, 14, 55, 20)):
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


def text(value):
    if value is None:
        return ''
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError('потрібен текст.')
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError('потрібен текст, а не дробове число.')
        value = int(value)
    return ' '.join(str(value).split())


def partial_date(value, field):
    if value is None or value == '':
        return None, None, None
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        parts = (value.day, value.month, value.year)
    else:
        found = re.fullmatch(r'(?:(?:(\d{1,2})\.)?(\d{1,2})\.)?(\d{4})', text(value))
        if not found:
            raise ValueError('потрібно ДД.ММ.РРРР (або ММ.РРРР, або РРРР).')
        parts = tuple(int(part) if part else None for part in found.groups())
    checked = validate_field_date(field, *parts)
    today = date.today()
    if (checked.year, checked.month or 1, checked.day or 1) > (today.year, today.month, today.day):
        raise ValueError('дата ще не настала.')
    return checked.day, checked.month, checked.year


def tax_warnings(number, sex, birth):
    """The number encodes birthday, sex and a check digit. Mismatches are typos to review, not proof."""
    digits = [int(char) for char in number]
    result = []
    if sum(a * b for a, b in zip((-1, 5, 7, 9, 4, 6, 10, 5, 7), digits)) % 11 % 10 != digits[9]:
        result.append('РНОКПП: контрольна цифра не сходиться, перевірте номер.')
    if None not in birth and int(number[:5]) != (date(birth[2], birth[1], birth[0]) - date(1899, 12, 31)).days:
        result.append('РНОКПП не відповідає даті народження.')
    if (digits[8] % 2 == 1) != (sex == 'male'):
        result.append('РНОКПП не відповідає статі.')
    return result


def parse_row(source, ranks):
    problems, result = [], {}

    def take(key, convert):
        try:
            result[key] = convert(source.get(key))
        except ValueError as error:
            problems.append(f'{LABELS[key]}: {error}')

    for key in ('surname', 'name', 'patronymic'):
        take(key, lambda value, key=key: word(text(value), required=key != 'patronymic'))

    def gender(value):
        found = SEXES.get(text(value).casefold().rstrip('.'))
        if not found:
            raise ValueError('вкажіть ч або ж.')
        return found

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
        if not value:
            raise ValueError('оберіть звання.')
        if search_key(value) not in ranks:
            raise ValueError(f'«{value[:50]}» немає у списку звань.')
        return ranks[search_key(value)]

    def order(value):
        value = text(value)
        if len(value) > 50:
            raise ValueError('до 50 символів.')
        return PersonValidator.validate_person_rank(value)

    take('sex', gender)
    take('birth', lambda value: partial_date(value, DATE_FIELDS['person.birth_date']))
    take('tax_number', tax)
    take('personal_number', dog_tag)
    take('rank', rank)
    take('rank_order_number', order)
    take('rank_order', lambda value: partial_date(value, DATE_FIELDS['rank.rank_order_date']))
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
        known = {header_key(label): key for key, label, *_ in COLUMNS}
        header = [header_key(cell.value) for cell in next(lines, ())]
        keys = [known.get(name) for name in header]
        used = [key for key in keys if key]
        if len(used) != len(set(used)):
            raise ValueError('Одна з колонок повторюється.')
        missing = [label for key, label, required, *_ in COLUMNS if required and key not in used]
        if missing:
            raise ValueError('Немає колонок: ' + ', '.join(missing) + '. Назви мають бути в першому рядку.')
        ignored = [name for name, key in zip(header, keys) if name and not key]
        rows, errors = [], []
        for number, cells in enumerate(lines, 2):
            if not any(cell.value is not None and str(cell.value).strip() for cell in cells):
                continue
            if len(rows) + len(errors) >= MAX_ROWS:
                raise ValueError(f'За один раз можна додати до {MAX_ROWS} людей.')
            picked = [(key, cell) for key, cell in zip(keys, cells) if key]
            if any(cell.data_type == 'f' for _, cell in picked):
                errors.append({'row': number, 'problems': ['Є формула. Вставте замість неї значення.']})
                continue
            values, problems = parse_row({key: cell.value for key, cell in picked}, ranks)
            if problems:
                errors.append({'row': number, 'problems': problems})
            else:
                rows.append({'row': number, 'values': values})
    finally:
        book.close()
    if not rows and not errors:
        raise ValueError('На аркуші немає жодної людини.')
    return rows, errors, ignored


def full_key(values):
    return tuple(search_key(values[key]) for key in ('surname', 'name', 'patronymic'))


def same_person_possible(first, second):
    """Names match; only contradicting patronymics or birthdays prove different people."""
    if first['key'][2] and second['key'][2] and first['key'][2] != second['key'][2]:
        return False
    return all(a is None or b is None or a == b for a, b in zip(first['birth'], second['birth']))


def classify(db, rows):
    """Compare with every stored name, former ones included, and with the file itself."""
    by_name, by_tax, tags = {}, {}, set()
    for person, name in PersonRepository.identity_rows(db):
        key = full_key({part: getattr(name, part) if name else None for part in ('surname', 'name', 'patronymic')})
        entry = {'id': person.person_id, 'key': key, 'birth': (person.birth_day, person.birth_month, person.birth_year)}
        by_name.setdefault(key[:2], []).append(entry)
        if person.tax_number:
            by_tax.setdefault(person.tax_number, []).append(entry)
        if person.personal_number:
            tags.add(person.personal_number)
    file_names, file_tax, errors = {}, {}, []
    for item in rows:
        values = item['values']
        entry = {'row': item['row'], 'key': full_key(values), 'birth': tuple(values['birth'])}
        item.update(status='new', notes=[], person_id=None)
        number = values['tax_number']
        if number:
            if number in file_tax:
                errors.append({'row': item['row'], 'problems': [f'Такий самий РНОКПП у рядку {file_tax[number]}.']})
            file_tax.setdefault(number, item['row'])
            item['notes'] += tax_warnings(number, values['sex'], values['birth'])
        owners = by_tax.get(number, []) if number else []
        if owners:
            item.update(status='exists', person_id=owners[0]['id'], notes=[])
            if not any(owner['key'] == entry['key'] for owner in owners):
                item['notes'].append('У програмі з цим РНОКПП записано інше ПІБ. Перевірте.')
            continue
        similar = [other for other in by_name.get(entry['key'][:2], []) if same_person_possible(entry, other)]
        twins = [other for other in file_names.get(entry['key'][:2], []) if same_person_possible(entry, other)]
        if similar:
            item.update(status='possible', person_id=similar[0]['id'])
            item['notes'].append('У програмі вже є людина з таким ПІБ.')
        elif twins:
            item['status'] = 'possible'
            item['notes'].append(f'Схожий запис у рядку {twins[0]["row"]}.')
        file_names.setdefault(entry['key'][:2], []).append(entry)
        tag = values['personal_number']
        if tag:
            if tag in tags:
                item['notes'].append('Такий номер жетона вже є в іншої людини.')
            tags.add(tag)
    return errors


def preview(db, content):
    ranks = PersonRepository.ranks(db)
    rows, errors, ignored = read_people(content, {search_key(rank.nominative): rank.rank_id for rank in ranks})
    errors = sorted(errors + classify(db, rows), key=lambda item: item['row'])
    titles = {rank.rank_id: rank.nominative for rank in ranks}
    for item in rows:
        values = item['values']
        item['shown'] = {
            'person': ' '.join(filter(None, (values['surname'], values['name'], values['patronymic']))),
            'sex': 'ч' if values['sex'] == 'male' else 'ж',
            'birth': format_partial_date(*values['birth']) if any(values['birth']) else '—',
            'rank': titles[values['rank']],
            'order': ' від '.join(filter(None, ('№ ' + values['rank_order_number'] if values['rank_order_number'] else '',
                format_partial_date(*values['rank_order']) if any(values['rank_order']) else ''))) or '—'}
    counts = {status: sum(item['status'] == status for item in rows) for status in ('new', 'possible', 'exists')}
    return {'rows': rows, 'errors': errors, 'ignored': ignored, 'counts': {**counts, 'errors': len(errors)}}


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


def confirm(db, token, owner, selected):
    """Take the preview first, so a double click cannot save the file twice."""
    with _lock:
        _expire()
        item = _previews.get(token)
        if item is None or item[1] != str(owner):
            raise ValueError('Перевірка застаріла або вже збережена. Завантажте файл ще раз.')
        del _previews[token]
    prepared = item[2]
    chosen = [row for row in prepared['rows'] if row['status'] == 'new' or row['status'] == 'possible' and row['row'] in selected]
    try:
        if prepared['errors']:
            raise ValueError('Спочатку виправте помилки у файлі.')
        if not chosen:
            raise ValueError('Немає людей, яких потрібно додати.')
        with service_transaction(db, immediate=True):
            before = [(row['status'], row['person_id']) for row in prepared['rows']]
            fresh = [{'row': row['row'], 'values': row['values']} for row in prepared['rows']]
            if classify(db, fresh) or [(row['status'], row['person_id']) for row in fresh] != before:
                raise ValueError('Список людей у програмі змінився після перевірки. Завантажте файл ще раз.')
            for row in chosen:
                values = row['values']
                day, month, year = values['birth']
                order_day, order_month, order_year = values['rank_order']
                try:
                    register_person(db, {
                        **{key: values[key] for key in ('surname', 'name', 'patronymic', 'sex', 'tax_number', 'personal_number', 'rank_order_number')},
                        'birth_day': day, 'birth_month': month, 'birth_year': year, 'rank_id': values['rank'],
                        'rank_order_day': order_day, 'rank_order_month': order_month, 'rank_order_year': order_year,
                    }, commit=False)
                except ValueError as error:
                    raise ValueError(f'Рядок {row["row"]}: {error}') from error
    except Exception:
        with _lock:
            _previews[token] = item
        raise
    return {'added': len(chosen), 'skipped': len(prepared['rows']) - len(chosen)}
