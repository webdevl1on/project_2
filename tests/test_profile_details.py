"""Assets, appearance, photos, new document types and their permissions. Synthetic data only."""
from datetime import date
import pytest
from sqlalchemy import func, select
from app.models import (Person, PersonAppearance, PersonAsset, PersonDocument, PersonImei, PersonMarkPhoto,
                        PersonnelAudit, PersonReligion)
from app.models.profile_details import MODELS, NEW_MODELS, NEW_TABLE_NAMES, PersonMark
from app.profile_records import FIELDS, LABELS, REMOVABLE, SINGLE, TABS, category
from app.security.access_writes import PERSON_CATEGORIES
from app.services import documents, mark_photos, profile_records as service
from app.services.backups.emergency import TABLES, columns
from app.services.document_storage import DocumentStorage
from tests.test_access_control import acl_store, rule
from tests.test_access_http import sign_in, web
from tests.test_documents import prepared
from tests.test_name_cases import factory

PNG = b'\x89PNG\r\n\x1a\n synthetic picture'


def test_every_kind_is_registered_in_tabs_rights_labels_and_emergency_export():
    shown = [kind for _, _, kinds in TABS for kind in kinds]
    assert sorted(shown) == sorted(MODELS) == sorted(FIELDS) == sorted(LABELS)
    assert SINGLE | REMOVABLE == set(NEW_MODELS) and not SINGLE & REMOVABLE
    assert NEW_TABLE_NAMES <= set(PERSON_CATEGORIES) and NEW_TABLE_NAMES <= set(TABLES)
    assert PERSON_CATEGORIES['person_religion'] == 'religion' and category('assets') == 'service'
    for table in NEW_TABLE_NAMES:
        columns(table)  # A missing Ukrainian label raises KeyError.
    for kind, model in NEW_MODELS.items():
        assert {field[0] for field in FIELDS[kind]} <= set(model.__table__.columns.keys())


def test_asset_requires_only_kind_and_number_and_returned_one_stays(factory, prepared):
    actor, _, _, pid, other = prepared
    with factory() as db:
        for fields in ({'kind': 'Автомат'}, {'number': '1'}, {'kind': ' ', 'number': '1'},
                       {'kind': 'Автомат', 'number': '1', 'issued_on': '2026-02-02', 'returned_on': '2026-02-01'}):
            with pytest.raises(ValueError):
                service.save(db, actor, pid, 'assets', fields)
        assert db.scalar(select(func.count()).select_from(PersonAsset)) == 0
        saved = service.save(db, actor, pid, 'assets', {'kind': 'Автомат', 'number': '000123'})
        assert saved['warnings'] == []
        doubled = service.save(db, actor, other, 'assets', {'kind': 'Автомат', 'number': '000123'})
        assert 'іншою особою' in doubled['warnings'][0] and str(pid) not in doubled['warnings'][0]
        service.save(db, actor, pid, 'assets', {'kind': 'Автомат', 'number': '000123', 'returned_on': '2026-10-31'},
                     key=saved['id'], revision=saved['revision'])
        assert db.get(PersonAsset, saved['id']).returned_on == date(2026, 10, 31)
        again = service.save(db, actor, pid, 'assets', {'kind': 'Оптика', 'number': 'О-7'})
        page = service.page(db, actor, pid, 'assets')
        assert {r['id'] for r in page['records']} == {saved['id'], again['id']} and len(page['audit']) == 3


def test_mistaken_record_is_hidden_and_restored_without_deletion(factory, prepared):
    actor, _, _, pid, _ = prepared
    imei = '123456789012345'
    with factory() as db:
        for bad in ('1' * 14, '1' * 16, '12345678901234x', '１' * 15):
            with pytest.raises(ValueError):
                service.save(db, actor, pid, 'imei', {'imei': bad})
        first = service.save(db, actor, pid, 'imei', {'imei': imei})
        with pytest.raises(ValueError, match='вже записано'):
            service.save(db, actor, pid, 'imei', {'imei': imei})
        hidden = service.set_removed(db, actor, pid, 'imei', first['id'], first['revision'], True)
        assert db.get(PersonImei, first['id']).is_removed
        with pytest.raises(ValueError, match='прибрано'):
            service.save(db, actor, pid, 'imei', {'imei': imei}, key=first['id'], revision=hidden['revision'])
        second = service.save(db, actor, pid, 'imei', {'imei': imei})
        with pytest.raises(ValueError, match='вже записано'):
            service.set_removed(db, actor, pid, 'imei', first['id'], hidden['revision'], False)
        service.set_removed(db, actor, pid, 'imei', second['id'], second['revision'], True)
        service.set_removed(db, actor, pid, 'imei', first['id'], hidden['revision'], False)
        for kind, removed in (('education', True), ('appearance', True), ('imei', 'так')):
            with pytest.raises(ValueError):
                service.set_removed(db, actor, pid, kind, first['id'], 1, removed)
        operations = [a['operation'] for a in service.page(db, actor, pid, 'imei')['audit']]
        assert operations == ['restore', 'remove', 'create', 'remove', 'create']


def test_appearance_is_one_card_with_exact_numbers(factory, prepared):
    actor, _, _, pid, _ = prepared
    with factory() as db:
        for fields in ({}, {'measured_on': '2026-01-01'}, {'height_cm': '175-180'}, {'height_cm': '17'},
                       {'weight_kg': float('nan')}, {'dominant_hand': 'обидві'}, {'weight_kg': True}):
            with pytest.raises(ValueError):
                service.save(db, actor, pid, 'appearance', fields)
        saved = service.save(db, actor, pid, 'appearance', {
            'height_cm': '180', 'weight_kg': '82,5', 'shoe_size': '43', 'dominant_hand': 'left', 'foot_length_cm': 27.5,
            'general_description': 'Зріст 175–180\nкароокий'})
        row = db.scalar(select(PersonAppearance))
        assert (row.height_cm, row.weight_kg, row.foot_length_cm) == (180, 82.5, 27.5)
        assert row.general_description == 'Зріст 175–180\nкароокий'
        with pytest.raises(ValueError, match='вже внесено'):
            service.save(db, actor, pid, 'appearance', {'height_cm': 181})
        service.save(db, actor, pid, 'appearance', {'height_cm': 181}, key=row.id, revision=saved['revision'])
        assert db.scalar(select(func.count()).select_from(PersonAppearance)) == 1
        assert service.page(db, actor, pid, 'appearance')['single']


def test_other_facts_and_clearing_religion(factory, prepared):
    actor, _, _, pid, _ = prepared
    with factory() as db:
        service.save(db, actor, pid, 'vehicles', {'brand': 'Тестова марка', 'plate_number': 'АА 0000 АА'})
        service.save(db, actor, pid, 'languages', {'language': 'англійська', 'level': 'intermediate'})
        service.save(db, actor, pid, 'languages', {'language': 'польська'})
        service.save(db, actor, pid, 'additional', {'army_id': 'ТЕСТ-1', 'personal_weapon': 'no'})
        service.save(db, actor, pid, 'abroad', {'relatives_abroad': 'yes', 'note': 'Тестова примітка'})
        with pytest.raises(ValueError):
            service.save(db, actor, pid, 'additional', {'personal_weapon': None})
        with pytest.raises(ValueError):
            service.save(db, actor, pid, 'religion', {'religion': ' '})
        saved = service.save(db, actor, pid, 'religion', {'religion': 'Тестове віровчення'})
        service.save(db, actor, pid, 'religion', {'religion': ''}, key=saved['id'], revision=saved['revision'])
        assert db.scalar(select(PersonReligion)).religion is None


def test_mark_photos_are_protected_kept_and_compensated(factory, prepared, tmp_path, monkeypatch):
    actor, editor, viewer, pid, other = prepared
    storage = DocumentStorage(tmp_path / 'copies')
    with factory() as db:
        mark = service.save(db, actor, pid, 'marks', {'kind': 'tattoo', 'body_place': 'Ліве передпліччя', 'description': 'Тест'})
        for content, who, person in ((b'%PDF-1.7 no', editor, pid), (b'text', editor, pid), (PNG, editor, other), (PNG, viewer, pid)):
            with pytest.raises((ValueError, PermissionError)):
                mark_photos.attach(db, who, person, mark['id'], content, 'a.png', storage=storage)
        assert not list(storage.root.glob('*')) and not list(storage.root.glob('.pending-*'))
        photo = mark_photos.attach(db, editor, pid, mark['id'], PNG, 'C:\\фото\\тату.png', storage=storage)
        row = db.get(PersonMarkPhoto, photo)
        assert row.original_name == 'тату.png' and row.content_type == 'image/png'
        assert mark_photos.download(db, viewer, pid, photo, storage=storage)[1].read_bytes() == PNG
        with pytest.raises((ValueError, PermissionError)):
            mark_photos.download(db, viewer, other, photo, storage=storage)
        with monkeypatch.context() as patch:
            patch.setattr(mark_photos, '_note', lambda *a, **k: (_ for _ in ()).throw(ValueError('audit failed')))
            with pytest.raises(ValueError, match='audit failed'):
                mark_photos.attach(db, editor, pid, mark['id'], PNG, 'b.png', storage=storage)
        assert len(list(storage.root.iterdir())) == 1 and db.scalar(select(func.count()).select_from(PersonMarkPhoto)) == 1
        mark_photos.set_removed(db, editor, pid, photo, row.revision, True)
        record = service.page(db, actor, pid, 'marks')['records'][0]
        assert record['photos'][0]['removed'] and storage.path(row.storage_key).exists()
        journal = str([a.changes for a in db.scalars(select(PersonnelAudit).where(PersonnelAudit.entity == 'marks'))])
        assert row.storage_key not in journal and 'тату.png' in journal


def test_new_document_types_have_their_own_fields_and_military_kind_is_a_list(factory, prepared):
    actor, _, _, pid, _ = prepared
    with factory() as db:
        catalog = {t['code']: t for t in documents.editor_catalog(db, actor, pid)['types']}
        assert [f['label'] for f in catalog['reserve_plus']['schema']['fields']] == ['Дата оновлення', 'Додаткові відомості']
        assert [f['label'] for f in catalog['disability']['schema']['fields']] == ['Група', 'Примітка']
        documents.save(db, actor, pid, 'reserve_plus', {'issued_year': 2026, 'issued_month': 10, 'issued_day': 31})
        documents.save(db, actor, pid, 'vehicle_senior', {'number': 'СМ-1'})
        documents.save(db, actor, pid, 'disability', {'subtype': 'III група', 'extra': {'note': 'Тест'}})
        rows = {r['type']: r for r in documents.list_documents(db, actor, pid)}
        assert rows['reserve_plus']['effective_status'] == rows['disability']['effective_status'] == 'FILLED'
        assert rows['vehicle_senior']['effective_status'] == 'PARTIALLY_FILLED'
        for code, details in (('reserve_plus', {'number': '1'}), ('disability', {'subtype': 'IV група'}), ('military', {'subtype': 'щось'})):
            with pytest.raises(ValueError):
                documents.save(db, actor, pid, code, details, key=rows[code]['id'], revision=rows[code]['revision'])
        key = documents.save(db, actor, pid, 'military', {'subtype': 'Військовий квиток', 'number': '1'})
        with pytest.raises(ValueError, match='вже є'):
            documents.save(db, actor, pid, 'military', {'subtype': 'Довідка'})
        # Free text from earlier versions survives an edit of another field.
        from app.models import DocumentDetails
        db.get(DocumentDetails, key).subtype = 'тимчасове посвідчення'
        db.commit()
        documents.save(db, actor, pid, 'military', {'subtype': 'тимчасове посвідчення', 'number': '2'}, key=key,
                       revision=db.get(PersonDocument, key).revision)
        with pytest.raises(ValueError):
            documents.save(db, actor, pid, 'military', {'subtype': 'інше', 'number': '2'}, key=key,
                           revision=db.get(PersonDocument, key).revision)


def test_disability_is_invisible_without_medical_rights(web):
    client, db, i, _ = web
    pid, admin = i['people'][1], i['admin']
    key = documents.save(db, admin, pid, 'disability', {'subtype': 'II група', 'extra': {'note': 'SECRET-DISABILITY'}})
    documents.set_presence(db, admin, pid, 'disability', 'PRESENT')
    for right in ('documents', 'history'):
        rule(db, i, right, 'edit' if right == 'documents' else 'read', unit=i['child'])
    headers = sign_in(client)
    base = f'/persons/{pid}/documents'
    for path in (base, base + '/catalog', base + '/audit'):
        answer = client.get(path)
        assert answer.status_code == 200 and 'SECRET-DISABILITY' not in answer.text and 'нвалідн' not in answer.text and '"disability"' not in answer.text
    assert all(e['document_id'] != key and 'PRESENT' not in str(e['changes']) for e in client.get(base + '/audit').json()['entries'])
    for path, body in ((base, {'type': 'disability', 'details': {}}), (base + '/presence', {'type': 'disability', 'presence': 'UNKNOWN', 'revision': 1}),
                       (base + f'/{key}/archive', {'revision': 1})):
        assert client.post(path, json=body, headers=headers).status_code == 403
    rule(db, i, 'medical', unit=i['child'])
    assert 'SECRET-DISABILITY' in client.get(base).text


def test_religion_photos_and_lists_follow_separate_rights(web):
    client, db, i, _ = web
    pid, admin = i['people'][1], i['admin']
    service.save(db, admin, pid, 'religion', {'religion': 'SECRET-RELIGION'})
    service.save(db, admin, pid, 'abroad', {'relatives_abroad': 'yes', 'note': 'SECRET-ABROAD'})
    service.save(db, admin, pid, 'assets', {'kind': 'Автомат', 'number': 'SECRET-ASSET'})
    mark = service.save(db, admin, pid, 'marks', {'kind': 'scar', 'body_place': 'Тест'})
    photo = mark_photos.attach(db, admin, pid, mark['id'], PNG, 'scar.png')
    base = f'/persons/{pid}/profile-records/'
    rule(db, i, 'basic', unit=i['child'])
    sign_in(client)
    for path in ('religion', 'abroad', 'assets', 'marks', 'appearance', 'additional', f'marks/photos/{photo}'):
        assert client.get(base + path).status_code == 403
    rule(db, i, 'personal', 'edit', unit=i['child'])
    headers = sign_in(client)
    for path in ('religion', 'abroad', 'assets'):
        assert client.get(base + path).status_code == 403
        assert client.post(base + path, json={'fields': {}}, headers=headers).status_code == 403
    page = client.get(f'/person_full_info/{pid}').text
    assert 'data-additional-panel="marks"' in page and 'data-additional-panel="languages"' in page
    assert all(f'data-additional-panel="{kind}"' not in page for kind in ('religion', 'abroad', 'assets', 'family'))
    picture = client.get(base + f'marks/photos/{photo}')
    assert picture.content == PNG and 'no-store' in picture.headers['cache-control'] and 'sandbox' in picture.headers['content-security-policy']
    files = {'file': ('new.png', PNG, 'image/png')}
    assert client.post(base + f'marks/{mark["id"]}/photos', files=files).status_code == 403
    added = client.post(base + f'marks/{mark["id"]}/photos', files=files, headers=headers)
    assert added.status_code == 200, added.text
    assert client.post(base + f'vehicles/{mark["id"]}/photos', files=files, headers=headers).status_code == 409
    removed = client.post(base + f'marks/photos/{added.json()["id"]}/removed', json={'revision': 1, 'removed': True}, headers=headers)
    assert removed.status_code == 200
    # A removed photo is history: it needs that separate permission.
    assert client.get(base + f'marks/photos/{added.json()["id"]}').status_code == 409
    assert len(client.get(base + 'marks').json()['records'][0]['photos']) == 1
    rule(db, i, 'religion', unit=i['child'])
    assert 'SECRET-RELIGION' in client.get(base + 'religion').text
    assert client.get(base + 'nothing').status_code == 409
