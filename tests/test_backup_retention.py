"""Rotation hourly -> daily -> weekly on synthetic catalog records; no real backups or personal data."""
from datetime import datetime, timedelta, UTC
from types import SimpleNamespace
import json
import uuid

import pytest

from app.services.backups import retention
from app.services.backups.crypto import Keyring
from app.services.backups.store import Store
from tests.test_backups import backup_config

AT = datetime(2026, 12, 29, 12, 30, tzinfo=UTC)  # Tuesday
POLICY = dict(retention.DEFAULTS)


def row(age, schedule='hourly', good=True, **extra):
    return {'id': uuid.uuid4().hex, 'snapshot_at': (AT - age).isoformat(), 'schedule': schedule, 'kind': 'full',
            'integrity': 'VERIFIED', 'drill': 'SUCCESS' if good else 'NOT_RUN', 'size': 10, **extra}


def history(days=200):
    rows = [row(timedelta(minutes=10))]
    rows += [row(timedelta(hours=h)) for h in range(1, 24 * days)]
    rows += [row(timedelta(days=d, hours=10, minutes=30), 'daily') for d in range(days)]
    return rows


def test_policy_keeps_48_hours_7_days_and_last_daily_of_each_week_for_26_weeks():
    rows = history()
    keep, delete = retention.plan(rows, [], POLICY, AT)
    kept = [r for r in rows if r['id'] in keep]
    assert all(AT - datetime.fromisoformat(r['snapshot_at']) < timedelta(hours=48) for r in kept if r['schedule'] == 'hourly' and r is not rows[0])
    hourly = [r for r in kept if r['schedule'] == 'hourly']
    assert len(hourly) == 48
    daily = [datetime.fromisoformat(r['snapshot_at']) for r in kept if r['schedule'] == 'daily']
    recent = [d for d in daily if AT - d < timedelta(days=7)]
    assert len(recent) == 7
    older = sorted(d for d in daily if AT - d >= timedelta(days=7))
    # One copy per Kyiv ISO week, the last daily of that week (Sunday), within 26 weeks.
    weeks = [d.astimezone(retention.KYIV).isocalendar()[:2] for d in older]
    assert len(weeks) == len(set(weeks)) and all(AT - d < timedelta(weeks=26) for d in older)
    assert all(d.astimezone(retention.KYIV).isoweekday() == 7 for d in older)
    assert 24 <= len(older) <= 26
    assert len(keep) + len(delete) == len(rows)


def test_disabled_policy_and_unhealthy_chain_delete_nothing():
    rows = history(30)
    assert retention.plan(rows, [], {**POLICY, 'enabled': False}, AT)[1] == []
    stale = [r for r in rows if AT - datetime.fromisoformat(r['snapshot_at']) > timedelta(hours=49)]
    assert retention.plan(stale, [], POLICY, AT)[1] == []
    unchecked = [{**r, 'drill': 'FAILED'} for r in rows]
    assert retention.plan(unchecked, [], POLICY, AT)[1] == []


def test_newest_checked_copy_and_active_jobs_are_protected():
    newest = row(timedelta(hours=1))
    broken = row(timedelta(minutes=5), good=False)
    old = row(timedelta(days=300), 'daily')
    busy = row(timedelta(days=400), 'daily')
    keep, delete = retention.plan([newest, broken, old, busy], [{'state': 'RUNNING', 'backup_id': busy['id']}], POLICY, AT)
    assert {newest['id'], broken['id'], busy['id']} <= keep and [r['id'] for r in delete] == [old['id']]


def test_week_without_daily_keeps_its_latest_checked_copy():
    fresh = row(timedelta(hours=1))
    lonely = row(timedelta(days=20), 'manual')
    earlier = row(timedelta(days=21, hours=1), 'manual')
    same_week = datetime.fromisoformat(lonely['snapshot_at']).astimezone(retention.KYIV).isocalendar()[:2] \
        == datetime.fromisoformat(earlier['snapshot_at']).astimezone(retention.KYIV).isocalendar()[:2]
    keep, _ = retention.plan([fresh, lonely, earlier], [], POLICY, AT)
    assert lonely['id'] in keep and (earlier['id'] not in keep) == same_week


@pytest.mark.parametrize('change', [{'hourly_hours': 23}, {'daily_days': 0}, {'weekly_weeks': 521},
                                    {'enabled': 'yes'}, {'hourly_hours': 48.0}, {'extra': 1},
                                    {'excel_daily_days': 0}, {'excel_weekly_weeks': -1}])
def test_policy_bounds(change):
    with pytest.raises(ValueError, match='RETENTION_INVALID'):
        retention.validate({**POLICY, **change})


@pytest.fixture
def engine(backup_config, monkeypatch):
    c, _ = backup_config
    ring = Keyring(c.key_file)
    store = Store(c, ring)
    store.initialize()
    c.secrets.mkdir(exist_ok=True)
    backup = SimpleNamespace(config=c, ring=ring, store=store,
                             locations=lambda identity: (c.root / (identity + '.p2b'), c.secrets / (identity + '.p2s')))
    monkeypatch.setattr(retention, 'now', lambda: AT)
    return backup


def add(backup, record):
    backup.store.save('catalog', record)
    archive, capsule = backup.locations(record['id'])
    archive.write_bytes(b'x' * record['size'])
    capsule.write_bytes(b'y')


def test_apply_removes_archive_capsule_and_catalog_and_journals(engine):
    keep = row(timedelta(hours=1))
    old = row(timedelta(days=400), 'daily')
    for record in (keep, old):
        add(engine, record)
    assert retention.apply(engine) == {'deleted': 1, 'size': 10}
    ids = {r['id'] for r in engine.store.records('catalog')}
    assert ids == {keep['id']}
    assert not any(p.exists() for p in engine.locations(old['id'])) and all(p.exists() for p in engine.locations(keep['id']))
    event = engine.store.events()[-1]
    assert event['operation'] == 'retention' and event['result'] == 'SUCCESS' and event['details']['removed'] == [old['id']]
    assert retention.apply(engine) == {'deleted': 0, 'size': 0}


def test_saved_policy_is_signed_and_tampering_stops_deletion(engine):
    saved = retention.save_policy(engine, {**POLICY, 'daily_days': 10}, 7)
    assert saved['daily_days'] == 10 and saved['updated_by_user_id'] == 7
    assert engine.store.events()[-1]['operation'] == 'retention_policy'
    old = row(timedelta(days=400), 'daily')
    add(engine, row(timedelta(hours=1)))
    add(engine, old)
    path = engine.config.root / retention.FILENAME
    content = json.loads(path.read_text())
    content['data']['enabled'] = False
    path.write_text(json.dumps(content))
    with pytest.raises(ValueError, match='RETENTION_FAILED'):
        retention.apply(engine)
    assert all(p.exists() for p in engine.locations(old['id']))
    assert engine.store.events()[-1]['result'] == 'FAILED'


def excel(age):
    identity = uuid.uuid4().hex
    at = AT - age
    version = at.astimezone(retention.KYIV).strftime('%Y-%m-%d_%H%M%S') + '_' + identity
    return {'id': identity, 'at': at.isoformat(), 'path': 'Excel/' + version, 'ready': True,
            'books': {name: {'size': 5, 'sha256': '0' * 64} for name in ('a', 'b', 'c')}}


def test_excel_keeps_7_days_then_latest_version_of_each_week_without_limit():
    rows = [excel(timedelta(days=d, hours=1)) for d in range(400)]
    keep, delete = retention.plan_excel(rows, POLICY, AT)
    kept = [datetime.fromisoformat(r['at']) for r in rows if r['id'] in keep]
    assert len([k for k in kept if AT - k < timedelta(days=7)]) == 7
    older = [k for k in kept if AT - k >= timedelta(days=7)]
    weeks = [k.astimezone(retention.KYIV).isocalendar()[:2] for k in older]
    assert len(weeks) == len(set(weeks)) and min(older) < AT - timedelta(days=390)
    assert all(k.astimezone(retention.KYIV).isoweekday() == 7 for k in older)
    limited, _ = retention.plan_excel(rows, {**POLICY, 'excel_weekly_weeks': 4}, AT)
    assert len(limited) == 7 + 3
    assert retention.plan_excel(rows, {**POLICY, 'enabled': False}, AT)[1] == []
    lonely = excel(timedelta(days=90))
    assert retention.plan_excel([lonely], {**POLICY, 'excel_weekly_weeks': 1}, AT)[0] == {lonely['id']}


def test_apply_excel_removes_version_folder_and_index_but_not_documents(engine, tmp_path):
    from dataclasses import replace
    from app.services.backups.emergency import BOOKS
    engine.config = replace(engine.config, emergency_root=tmp_path / 'emergency')
    documents = engine.config.emergency_root / 'Документи' / 'file.pdf'
    documents.parent.mkdir(parents=True)
    documents.write_bytes(b'pdf')
    (engine.config.root / 'emergency').mkdir()
    new, old, odd = excel(timedelta(hours=1)), excel(timedelta(days=60)), excel(timedelta(days=200))
    for record in (new, old, odd):
        folder = engine.config.emergency_root / record['path']
        folder.mkdir(parents=True)
        for name in (*BOOKS, 'manifest.json'):
            (folder / name).write_bytes(b'x' * 5)
        engine.ring.save(engine.config.root / 'emergency' / (record['id'] + '.json'), record)
    (engine.config.emergency_root / odd['path'] / 'unexpected.txt').write_text('keep')
    retention.save_policy(engine, {**POLICY, 'excel_weekly_weeks': 1}, 1)
    with pytest.raises(ValueError, match='^EMERGENCY_RETENTION_EXTRA_FILES$'):
        retention.apply_excel(engine)
    # The foreign-file folder is skipped whole; the other old version is still removed.
    odd_folder = engine.config.emergency_root / odd['path']
    assert sorted(p.name for p in odd_folder.iterdir()) == sorted([*BOOKS, 'manifest.json', 'unexpected.txt'])
    remaining = {r['id'] for r in engine.store.records('emergency')}
    assert remaining == {new['id'], odd['id']} and documents.exists()
    event = engine.store.events()[-1]
    assert event['result'] == 'FAILED' and event['code'] == 'EMERGENCY_RETENTION_EXTRA_FILES'
    assert event['details']['files'] == 1 and event['details']['skipped'] == 1
    (engine.config.emergency_root / odd['path'] / 'unexpected.txt').unlink()
    retention.apply_excel(engine)
    assert {r['id'] for r in engine.store.records('emergency')} == {new['id']}
    assert not (engine.config.emergency_root / old['path']).exists() and (engine.config.emergency_root / new['path']).is_dir()
    assert documents.read_bytes() == b'pdf'
    assert engine.store.events()[-1]['details']['target'] == 'excel'


def _excel_versions(engine, tmp_path, *ages):
    from dataclasses import replace
    from app.services.backups.emergency import BOOKS
    engine.config = replace(engine.config, emergency_root=tmp_path / 'emergency')
    (engine.config.root / 'emergency').mkdir(exist_ok=True)
    records = [excel(age) for age in ages]
    for record in records:
        folder = engine.config.emergency_root / record['path']
        folder.mkdir(parents=True)
        for name in (*BOOKS, 'manifest.json'):
            (folder / name).write_bytes(b'x' * 5)
        engine.ring.save(engine.config.root / 'emergency' / (record['id'] + '.json'), record)
    retention.save_policy(engine, {**POLICY, 'excel_weekly_weeks': 1}, 1)
    return records


def test_locked_excel_file_skips_only_that_version_and_is_retried_later(engine, tmp_path, monkeypatch):
    from pathlib import Path
    new, locked, old = _excel_versions(engine, tmp_path, timedelta(hours=1), timedelta(days=60), timedelta(days=90))
    original = Path.unlink
    def unlink(self, *args, **kwargs):
        if locked['id'] in str(self):
            raise PermissionError(32, 'in use')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'unlink', unlink)
    with pytest.raises(ValueError, match='^EMERGENCY_RETENTION_LOCKED$'):
        retention.apply_excel(engine)
    assert {r['id'] for r in engine.store.records('emergency')} == {new['id'], locked['id']}
    monkeypatch.setattr(Path, 'unlink', original)
    assert retention.apply_excel(engine)['deleted'] == 1
    assert {r['id'] for r in engine.store.records('emergency')} == {new['id']}


def test_delete_pending_folder_is_retried(engine, tmp_path, monkeypatch):
    from pathlib import Path
    new, old = _excel_versions(engine, tmp_path, timedelta(hours=1), timedelta(days=60))
    monkeypatch.setattr(retention.time, 'sleep', lambda seconds: None)
    original = Path.rmdir
    calls = []
    def rmdir(self):
        calls.append(self)
        if len(calls) < 3:
            raise OSError(145, 'directory not empty')
        return original(self)
    monkeypatch.setattr(Path, 'rmdir', rmdir)
    assert retention.apply_excel(engine)['deleted'] == 1 and len(calls) == 3
    assert not (engine.config.emergency_root / old['path']).exists()
