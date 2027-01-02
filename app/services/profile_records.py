"""Validated, revision-checked atomic profile edits, reusing personnel audit."""
from app.services.access_context import actor_operation
from app.models.profile_details import MODELS
from app.profile_records import FIELDS, LABELS, REMOVABLE, SINGLE, category
from app.repositories.profile_record_repository import ProfileRecordRepository as Repo
from app.services import access
from app.services.documents import document_transaction, _text
from app.services.medical import exact, snapshot, audit
from app.services import geography
from app.geography import GEO_FIELDS

GEO_IDS = {key+'_id' for key in (*GEO_FIELDS, 'street')}


def subject(db, person_id, kind):
    if kind not in MODELS:
        raise ValueError('Невідомий розділ анкети.')
    if Repo.person(db, person_id) is None:
        raise ValueError('Особу не знайдено.')


def _number(value, options):
    if value in (None, ''):
        return None
    if isinstance(value, str):
        text = value.strip().replace(',', '.')
        if not text.replace('.', '', 1).isascii() or not text.replace('.', '', 1).isdigit():
            raise ValueError('потрібне число.')
        value = float(text)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError('потрібне число.')
    if not options['min'] <= value <= options['max']:
        raise ValueError(f"потрібне число від {options['min']} до {options['max']}.")
    return round(float(value), 1)


def _multiline(value, maximum):
    if value is not None and (not isinstance(value, str) or len(value) > maximum or any(ord(c) < 32 and c not in '\r\n\t' for c in value)):
        raise ValueError(f'потрібен текст до {maximum} символів.')
    return value if value and value.strip() else None


def _specific(db, person_id, kind, values, row):
    """Rules of one kind. Warnings never reveal whose record coincides."""
    warnings = []
    if kind == 'assets':
        if values['issued_on'] and values['returned_on'] and values['returned_on'] < values['issued_on']:
            raise ValueError('Дата повернення не може бути раніше дати видачі.')
        if not values['returned_on'] and Repo.other_owner(db, kind, person_id, number=values['number'], kind=values['kind'], returned_on=None):
            warnings.append('Засіб із таким видом і номером зараз записано й за іншою особою. Перевірте номер.')
    if kind == 'imei':
        if len(values['imei']) != 15 or not values['imei'].isascii() or not values['imei'].isdigit():
            raise ValueError('ІМЕІ має містити рівно 15 цифр.')
        if any(other.imei == values['imei'] and not other.is_removed and other is not row for other in Repo.rows(db, kind, person_id)):
            raise ValueError('Цей ІМЕІ вже записано для цієї особи.')
        if Repo.other_owner(db, kind, person_id, imei=values['imei']):
            warnings.append('Такий ІМЕІ вже записано за іншою особою. Перевірте номер.')
    return warnings


def validate(db, kind, data):
    allowed = {field[0] for field in FIELDS[kind]} | (GEO_IDS if kind == 'family' else set())
    if not isinstance(data, dict) or set(data) - allowed:
        raise ValueError('Некоректні або невідомі поля запису.')
    values = {}
    for key, label, control, options, required in FIELDS[kind]:
        value = data.get(key)
        try:
            if control == 'date':
                value = exact(value)
            elif control == 'select':
                value = value or None
                if value not in options and (required or value is not None):
                    raise ValueError('виберіть значення зі списку.')
            elif control == 'number':
                value = _number(value, options)
            elif control == 'textarea':
                value = _multiline(value, options)
            else:
                value = _text(value, options)
            if required and not value:
                raise ValueError('поле обов’язкове.')
        except ValueError as error:
            raise ValueError(f'{label}: {error}') from None
        values[key] = value
    if kind == 'education' and values['started_on'] and values['ended_on'] and values['ended_on'] < values['started_on']:
        raise ValueError('Дата закінчення не може бути раніше дати початку.')
    warnings = []
    if kind == 'directives' and not (values['number'] or values['issued_on']):
        raise ValueError('Вкажіть номер або точну дату розпорядження.')
    if kind == 'family':
        if values['birth_on'] and values['death_on'] and values['death_on'] < values['birth_on']:
            raise ValueError('Дата смерті не може бути раніше дати народження.')
        # Same verifier, no inferred IDs or mandatory geography. Original text is independent.
        keys = {key for key, _, control, _, _ in FIELDS[kind] if control == 'geo' or key in ('settlement_type','street_type','house','corps','building','apartment','room')}
        if any(values[key] for key in keys - {'settlement_type','street_type'}):
            prepared, warnings = geography.prepare(db, {**{key:values[key] for key in keys}, **{key:data.get(key) for key in GEO_IDS}})
            values.update({key:value for key,value in prepared.items() if key in keys | GEO_IDS | {'validation_status'}})
        else:
            values.update({key:None for key in GEO_IDS})
            values['validation_status'] = 'unknown'
            if values['address_text'] or any(data.get(key) for key in GEO_IDS):
                warnings.append('Довільна адреса збережена без підтвердження географічним довідником.')
    return values, warnings


def _existing(db, person_id, kind, key, revision):
    row = Repo.get(db, kind, key)
    if row is None or row.person_id != person_id:
        raise ValueError('Запис цієї особи не знайдено.')
    if revision is None or str(revision) != str(row.revision):
        raise ValueError('Запис уже змінено; оновіть список. Чернетку збережено.')
    return row


@actor_operation
def save(db, actor_id, person_id, kind, data, *, key=None, revision=None):
    with document_transaction(db, subject='запису анкети'):
        access.require(db,category(kind),'edit',person_id=person_id,actor_id=actor_id)
        subject(db, person_id, kind)
        if key is not None:
            row = _existing(db, person_id, kind, key, revision)
            if kind in REMOVABLE and row.is_removed:
                raise ValueError('Запис прибрано. Спочатку поверніть його до списку.')
            old = snapshot(row)
        else:
            if kind in SINGLE and Repo.rows(db, kind, person_id):
                raise ValueError('Ці відомості вже внесено; оновіть сторінку та відредагуйте їх.')
            row = MODELS[kind](person_id=person_id)
            old = {}
        values, warnings = validate(db, kind, data)
        if kind in ('appearance', 'religion') and key is None and not any(value for name, value in values.items() if name != 'measured_on'):
            raise ValueError('Заповніть хоча б одне поле.')
        warnings += _specific(db, person_id, kind, values, row)
        for field, value in values.items():
            setattr(row, field, value)
        Repo.add(db, row)
        db.flush()
        audit(db, actor_id, person_id, kind, row, 'update' if key is not None else 'create', old)
        result = {'id': row.id, 'revision': row.revision, 'warnings': warnings}
    return result


@actor_operation
def set_removed(db, actor_id, person_id, kind, key, revision, removed):
    """Hide a mistaken record or bring it back; the row, photos and audit always stay."""
    if type(removed) is not bool:
        raise ValueError('Невідома дія.')
    with document_transaction(db, subject='запису анкети'):
        access.require(db,category(kind),'edit',person_id=person_id,actor_id=actor_id)
        subject(db, person_id, kind)
        if kind not in REMOVABLE:
            raise ValueError('Записи цього розділу не прибираються.')
        row = _existing(db, person_id, kind, key, revision)
        if row.is_removed == removed:
            raise ValueError('Запис уже прибрано.' if removed else 'Запис уже є у списку.')
        old = snapshot(row)
        row.is_removed = removed
        if kind == 'imei' and not removed:
            _specific(db, person_id, kind, {'imei': row.imei}, row)
        db.flush()
        audit(db, actor_id, person_id, kind, row, 'remove' if removed else 'restore', old)
        result = {'id': row.id, 'revision': row.revision}
    return result


def _photos(db, person_id, history):
    result = {}
    for photo in Repo.photos(db, person_id):
        if photo.is_removed and not history:
            continue
        result.setdefault(photo.mark_id, []).append({
            'id': photo.id, 'name': photo.original_name, 'removed': photo.is_removed, 'revision': photo.revision})
    return result


@actor_operation
def page(db, actor_id, person_id, kind):
    e=access.require(db,category(kind),person_id=person_id,actor_id=actor_id)
    user=e.user
    subject(db, person_id, kind)
    history = e.allowed('history',person_id=person_id)
    records = [{**snapshot(row), 'created_at': row.created_at.isoformat()+'Z', 'updated_at': row.updated_at.isoformat()+'Z'}
               for row in Repo.rows(db, kind, person_id)]
    if kind == 'marks':
        photos = _photos(db, person_id, history)
        for record in records:
            record['photos'] = photos.get(record['id'], [])
    return {'title': LABELS[kind], 'role': user.role, 'can_edit':e.allowed(category(kind),'edit',person_id=person_id), 'fields': FIELDS[kind],
            'single': kind in SINGLE, 'removable': kind in REMOVABLE, 'records': records,
            'audit': [{'actor_id': row.actor_id, 'operation': row.operation, 'entity_id': row.entity_id,
                       'occurred_at': row.occurred_at.isoformat()+'Z', 'changes': row.changes}
                      for row in Repo.audits(db, kind, person_id)] if history else []}
