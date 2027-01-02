"""Only the disposable project2_ci schema supplied by pg_factory."""
from pathlib import Path
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from app.database.postgresql import REVISION, require_postgresql_schema
from app.document_schemas import SCHEMAS
from app.models import DocumentType, Person, PersonAppearance, PersonMark, PersonMarkPhoto
from app.services import documents, mark_photos, profile_records
from app.services.document_storage import DocumentStorage
from tests.postgresql.test_postgresql import parallel
from tests.access_helpers import legacy_user
from tests.postgresql.test_backups import prepared
from tests.test_backups import backup_config


@pytest.mark.parametrize('pg_factory', ['0015_event_end_order'], indirect=True)
def test_upgrade_adds_tables_and_types_without_touching_documents(pg_factory, tmp_path):
    engine = pg_factory.kw['bind']
    with pg_factory() as db:
        before = dict(db.execute(text('SELECT code, name FROM document_types')).all())
        assert 'disability' not in before
        db.execute(text("UPDATE document_types SET name='Власна назва' WHERE code='other'"))
        person = Person()
        db.add(person)
        db.commit()
        pid = person.person_id
        db.execute(text("INSERT INTO person_documents (person_id,document_type_id,is_current,created_at,updated_at,revision) "
                        "SELECT :p,id,true,now(),now(),1 FROM document_types WHERE code='military'"), {'p': pid})
        db.execute(text("INSERT INTO document_details (document_id,subtype,expiry_mode,extra,created_at,updated_at,revision) "
                        "SELECT id,'тимчасове','unknown','{}',now(),now(),1 FROM person_documents"))
        db.commit()
    config = Config(str(Path(__file__).resolve().parents[2] / 'alembic.ini'))
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'head')
        assert connection.scalar(text('SELECT version_num FROM alembic_version')) == REVISION
        command.check(config)
    require_postgresql_schema(engine)
    with pg_factory() as db:
        types = {t.code: t for t in db.scalars(select(DocumentType))}
        assert set(types) == set(SCHEMAS) and types['other'].name == 'Власна назва'
        assert all(types[code].name == SCHEMAS[code][0] and not types[code].is_primary for code in set(SCHEMAS) - set(before))
        assert db.scalar(text('SELECT subtype FROM document_details')) == 'тимчасове'
        admin = legacy_user(db, 'admin', 'Тест', 'test-password-123', 'admin')
        documents.save(db, admin, pid, 'disability', {'subtype': 'I група'})
        mark = profile_records.save(db, admin, pid, 'marks', {'kind': 'tattoo', 'body_place': 'Плече'})
        photo = mark_photos.attach(db, admin, pid, mark['id'], b'\xff\xd8\xff test', 'a.jpg', storage=DocumentStorage(tmp_path / 'copies'))
        stranger = Person()
        db.add(stranger)
        db.commit()
        with pytest.raises(IntegrityError):  # A photo can never point at another person's mark.
            db.execute(text('UPDATE person_mark_photos SET person_id=:p WHERE id=:id'), {'p': stranger.person_id, 'id': photo})
        db.rollback()
        assert db.get(PersonMarkPhoto, photo).person_id == db.get(PersonMark, mark['id']).person_id == pid


def test_simultaneous_first_appearance_is_saved_once(pg_factory):
    with pg_factory() as db:
        admin = legacy_user(db, 'admin', 'Тест', 'test-password-123', 'admin')
        person = Person()
        db.add(person)
        db.commit()
        pid = person.person_id
    write = lambda height: lambda db: profile_records.save(db, admin, pid, 'appearance', {'height_cm': height})
    parallel(pg_factory, [write(180), write(181)])
    with pg_factory() as db:
        assert len(db.scalars(select(PersonAppearance)).all()) == 1


def test_backup_and_emergency_archive_include_mark_photos(prepared, tmp_path):
    from dataclasses import replace
    from app.repositories.backup_repository import BackupRepository
    from app.services.backups import emergency
    from app.services.backups.crypto import private_dir
    backup, factory, ids = prepared
    documents_root = backup.settings.paths['documents']
    with factory() as db:
        mark = profile_records.save(db, ids['admin'], ids['person'], 'marks', {'kind': 'scar', 'body_place': 'Тест'})
        profile_records.save(db, ids['admin'], ids['person'], 'appearance', {'height_cm': 180, 'build': 'Тестова статура'})
        # The original name has no extension: the archive takes it from the verified content type.
        photo = mark_photos.attach(db, ids['admin'], ids['person'], mark['id'], b'\xff\xd8\xff test', 'без розширення',
                                   storage=DocumentStorage(documents_root))
        key = db.get(PersonMarkPhoto, photo).storage_key
        assert key in {r['storage_key'] for r in BackupRepository.references(db.connection())}
    assert backup.create(actor=ids['master'])['integrity'] == 'VERIFIED'
    backup.config = replace(backup.config, emergency_root=tmp_path / 'readable')
    backup.store.config = backup.config
    private_dir(backup.config.emergency_root)
    emergency.generate(backup, actor=ids['admin'])
    copies = list((backup.config.emergency_root / 'Документи').rglob('*.jpg'))
    assert len(copies) == 1 and 'шрам' in copies[0].name.lower()
    from openpyxl import load_workbook
    record = emergency.load_manifest(backup, backup.store.records('emergency')[0])
    book = load_workbook(backup.config.emergency_root / record['path'] / emergency.BOOKS[0])
    headers, values = ([c.value for c in book['Зовнішність'][n]] for n in (1, 2))
    assert values[headers.index('Зріст, см')] == 180 and values[headers.index('Статура')] == 'Тестова статура'
    (documents_root / key).unlink()
    with pytest.raises(ValueError, match='BACKUP_REFERENCED_FILE_MISSING'):
        backup.create(actor=ids['master'])
