"""Photographs of distinctive marks: same private storage and compensation as document copies."""
from app.models import PersonMarkPhoto
from app.profile_records import category
from app.repositories.profile_record_repository import ProfileRecordRepository as Repo
from app.services import access
from app.services.access_context import actor_operation
from app.services.document_storage import DocumentStorage
from app.services.documents import _text, document_transaction
from app.services.medical import audit, snapshot

KIND = 'marks'
LIMIT = 20
PICTURES = (b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n')  # Signatures, never the claimed type.


def _mark(db, person_id, key):
    row = Repo.get(db, KIND, key)
    if row is None or row.person_id != person_id:
        raise ValueError('Запис цієї особи не знайдено.')
    return row


def _note(db, actor_id, row, operation, photo, old):
    """One journal per mark; the private storage key never reaches it."""
    state = {'id': photo.id, 'name': photo.original_name, 'removed': photo.is_removed}
    audit(db, actor_id, row.person_id, KIND, row, operation, snapshot(row), details={'photo': state, 'was': old})


@actor_operation
def attach(db, actor_id, person_id, key, content, filename, *, storage=None):
    access.require(db, category(KIND), 'edit', person_id=person_id, actor_id=actor_id)
    filename = _text((filename or '').replace('\\', '/').split('/')[-1], 250) or 'photo'
    if content and not content.startswith(PICTURES):
        raise ValueError('Для фото підтримуються лише JPEG та PNG.')
    storage = storage or DocumentStorage()
    prepared = storage.prepare(content)
    try:
        with document_transaction(db, subject='фото прикмети'):
            access.require(db, category(KIND), 'edit', person_id=person_id, actor_id=actor_id)
            row = _mark(db, person_id, key)
            if row.is_removed:
                raise ValueError('Запис прибрано. Спочатку поверніть його до списку.')
            if sum(p.mark_id == key and not p.is_removed for p in Repo.photos(db, person_id)) >= LIMIT:
                raise ValueError(f'До одного запису можна додати не більше {LIMIT} фото.')
            photo = Repo.add(db, PersonMarkPhoto(
                mark_id=key, person_id=person_id, storage_key=prepared['key'], original_name=filename,
                content_type=prepared['mime'], size=prepared['size'], sha256=prepared['sha256'],
                sort_order=Repo.next_photo_order(db, key)))
            db.flush()
            _note(db, actor_id, row, 'photo_add', photo, None)
            storage.publish(prepared)
            result = photo.id
        return result
    except Exception:
        storage.discard(prepared)
        raise


@actor_operation
def set_removed(db, actor_id, person_id, photo_id, revision, removed):
    if type(removed) is not bool:
        raise ValueError('Невідома дія.')
    with document_transaction(db, subject='фото прикмети'):
        access.require(db, category(KIND), 'edit', person_id=person_id, actor_id=actor_id)
        photo = Repo.photo(db, photo_id)
        if photo is None or photo.person_id != person_id:
            raise ValueError('Фото не знайдено.')
        if str(photo.revision) != str(revision) or photo.is_removed == removed:
            raise ValueError('Фото вже змінено; оновіть список.')
        old = photo.is_removed
        photo.is_removed = removed
        db.flush()
        _note(db, actor_id, _mark(db, person_id, photo.mark_id), 'photo_remove' if removed else 'photo_restore', photo, {'removed': old})


@actor_operation
def download(db, actor_id, person_id, photo_id, *, storage=None):
    evaluator = access.require(db, category(KIND), person_id=person_id, actor_id=actor_id)
    photo = Repo.photo(db, photo_id)
    if photo is None or photo.person_id != person_id:
        raise ValueError('Фото не знайдено.')
    if photo.is_removed and not evaluator.allowed('history', person_id=person_id):
        raise ValueError('Фото не знайдено.')
    path = (storage or DocumentStorage()).path(photo.storage_key)
    if not path.is_file():
        raise ValueError('Файл сховища недоступний; відомості про фото збережені.')
    return photo, path
