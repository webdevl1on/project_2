"""Automatic rotation of full backups (hourly -> daily -> weekly) and Excel versions, Master-managed policy.

The policy is a signed file next to the catalog. Deletion runs only in the worker, right after a
new copy passed integrity and drill checks, and never removes the newest checked copy, copies
used by queued/running jobs or anything on the external replica.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import re
import time

from app.database.maintenance import database_lease
from .store import key, now, stamp

KYIV = ZoneInfo('Europe/Kyiv')
DEFAULTS = {'enabled': True, 'hourly_hours': 48, 'daily_days': 7, 'weekly_weeks': 26,
            'excel_daily_days': 7, 'excel_weekly_weeks': 0}
# excel_weekly_weeks=0 keeps one Excel version per week without a time limit.
BOUNDS = {'hourly_hours': (24, 720), 'daily_days': (1, 365), 'weekly_weeks': (1, 520),
          'excel_daily_days': (1, 365), 'excel_weekly_weeks': (0, 520)}
EXCEL_VERSION = re.compile(r'Excel/(\d{4}-\d{2}-\d{2}_\d{6}_[a-f0-9]{32})')
FILENAME = 'retention.json'


def validate(policy):
    if not isinstance(policy, dict) or set(policy) != set(DEFAULTS):
        raise ValueError('BACKUP_RETENTION_INVALID')
    if type(policy['enabled']) is not bool:
        raise ValueError('BACKUP_RETENTION_INVALID')
    for name, (low, high) in BOUNDS.items():
        value = policy[name]
        if type(value) is not int or not low <= value <= high:
            raise ValueError('BACKUP_RETENTION_INVALID')
    return {name: policy[name] for name in DEFAULTS}


def load_policy(backup):
    """Missing file means defaults; a damaged or forged file stops deletion (fail closed)."""
    path = backup.config.root / FILENAME
    if not path.exists():
        return {**DEFAULTS, 'updated_at': None, 'updated_by_user_id': None}
    data = backup.ring.read(path)
    policy = validate({name: data.get(name, DEFAULTS[name]) if name.startswith('excel_') else data.get(name) for name in DEFAULTS})
    return {**policy, 'updated_at': data.get('updated_at'), 'updated_by_user_id': data.get('updated_by_user_id')}


def save_policy(backup, policy, actor):
    policy = validate(policy)
    backup.store.initialize()
    with database_lease(backup.config.root / 'retention'):
        backup.ring.save(backup.config.root / FILENAME, {**policy, 'updated_at': stamp(), 'updated_by_user_id': actor})
    backup.store.event('retention_policy', 'SUCCESS', actor=actor, details=dict(policy))
    return load_policy(backup)


def _good(record):
    return record.get('integrity') == 'VERIFIED' and record.get('drill') == 'SUCCESS'


def plan(records, jobs, policy, at=None):
    """Return (keep_ids, delete_records). Pure function over catalog metadata."""
    at = at or now()
    valid = []
    for record in records:
        try:
            key(record['id'])
            valid.append((datetime.fromisoformat(record['snapshot_at']), record))
        except (KeyError, TypeError, ValueError):
            continue  # Unreadable metadata is never a reason to delete.
    if not policy['enabled']:
        return {record['id'] for _, record in valid}, []
    hourly = timedelta(hours=policy['hourly_hours'])
    good = sorted(((snapshot, record) for snapshot, record in valid if _good(record)), key=lambda item: item[0])
    # Without a fresh checked copy the backup chain is unhealthy: keep everything.
    if not good or at - good[-1][0] > hourly:
        return {record['id'] for _, record in valid}, []
    keep = {good[-1][1]['id']}
    keep |= {job.get('backup_id') for job in jobs if job.get('state') in ('QUEUED', 'RUNNING') and job.get('backup_id')}
    daily = timedelta(days=policy['daily_days'])
    weekly = timedelta(weeks=policy['weekly_weeks'])
    weeks = {}
    for snapshot, record in good:
        week = snapshot.astimezone(KYIV).isocalendar()[:2]
        # Prefer the latest daily copy of the week; any checked copy covers a week without dailies.
        rank = (record.get('schedule') == 'daily', snapshot)
        if week not in weeks or rank > weeks[week][0]:
            weeks[week] = (rank, snapshot, record)
    for _, snapshot, record in weeks.values():
        if at - snapshot < weekly:
            keep.add(record['id'])
    for snapshot, record in valid:
        age = at - snapshot
        if age < hourly or record.get('schedule') in ('daily', 'manual') and age < daily:
            keep.add(record['id'])
    return keep, [record for _, record in valid if record['id'] not in keep]


def apply(backup, *, actor=None):
    """Delete archives outside the policy. Idempotent after an interruption; fails closed."""
    removed = []
    size = 0
    try:
        policy = load_policy(backup)
        _, delete = plan(backup.store.records('catalog'), backup.store.records('jobs'), policy)
        for record in delete:
            archive, capsule = backup.locations(record['id'])
            size += archive.stat().st_size if archive.is_file() else 0
            archive.unlink(missing_ok=True)
            capsule.unlink(missing_ok=True)
            # The catalog entry goes last: an interrupted run leaves a MISSING row that the next run removes.
            (backup.config.root / 'catalog' / (record['id'] + '.json')).unlink(missing_ok=True)
            removed.append(record['id'])
    except Exception:
        backup.store.event('retention', 'FAILED', actor=actor, code='BACKUP_RETENTION_FAILED',
                           details={'files': len(removed), 'size': size, 'removed': removed})
        raise ValueError('BACKUP_RETENTION_FAILED') from None
    if removed:
        backup.store.event('retention', 'SUCCESS', actor=actor, details={'files': len(removed), 'size': size, 'removed': removed})
    return {'deleted': len(removed), 'size': size}


def plan_excel(records, policy, at=None):
    """Excel versions: all for excel_daily_days, then the latest of each Kyiv ISO week."""
    at = at or now()
    valid = []
    for record in records:
        try:
            key(record['id'])
            if not record.get('ready') or not EXCEL_VERSION.fullmatch(record['path']):
                raise ValueError()
            valid.append((datetime.fromisoformat(record['at']), record))
        except (KeyError, TypeError, ValueError):
            continue
    if not policy['enabled'] or not valid:
        return {record['id'] for _, record in valid}, []
    valid.sort(key=lambda item: item[0])
    keep = {valid[-1][1]['id']}  # The newest version is what USB export copies.
    weekly = timedelta(weeks=policy['excel_weekly_weeks']) if policy['excel_weekly_weeks'] else None
    weeks = {}
    for at_version, record in valid:
        weeks[at_version.astimezone(KYIV).isocalendar()[:2]] = (at_version, record)
    keep |= {record['id'] for at_version, record in weeks.values() if weekly is None or at - at_version < weekly}
    daily = timedelta(days=policy['excel_daily_days'])
    keep |= {record['id'] for at_version, record in valid if at - at_version < daily}
    return keep, [record for _, record in valid if record['id'] not in keep]


def _remove_version(folder, names):
    """Delete one Excel version folder or leave it untouched; returns (bytes, None) or (0, code)."""
    if folder.is_symlink() or folder.exists() and not folder.is_dir():
        return 0, 'EMERGENCY_RETENTION_UNSAFE_PATH'
    if not folder.exists():
        return 0, None
    # Check before deleting anything: a folder with foreign files (an Excel lock file ~$…,
    # desktop.ini, a manual copy) is skipped whole instead of being half-removed.
    present = {item.name for item in folder.iterdir()}
    if present - set(names) or any((folder / name).is_symlink() for name in present):
        return 0, 'EMERGENCY_RETENTION_EXTRA_FILES'
    size = 0
    try:
        for name in names:
            file = folder / name
            if file.is_file():
                length = file.stat().st_size
                file.unlink()
                size += length
        for attempt in range(5):
            try:
                folder.rmdir()
                break
            except OSError:
                # Windows keeps a deleted file "delete pending" while an antivirus or
                # indexer still holds it; the empty folder can be removed moments later.
                if attempt == 4 or not folder.exists():
                    raise
                time.sleep(0.5)
    except PermissionError:
        return size, 'EMERGENCY_RETENTION_LOCKED'
    except OSError as error:
        return size, 'EMERGENCY_RETENTION_FAILED_' + (re.sub('[^A-Za-z0-9]', '', type(error).__name__)[:40] or 'Error')
    return size, None


def apply_excel(backup, *, actor=None):
    """Remove old Excel version folders (books + manifest only); cumulative documents stay.

    A version that cannot be removed is skipped and reported; the others are still rotated.
    """
    from .emergency import BOOKS
    removed = []
    skipped = []
    size = 0
    try:
        if not backup.config.emergency_root:
            return {'deleted': 0, 'size': 0, 'skipped': 0}
        _, delete = plan_excel(backup.store.records('emergency'), load_policy(backup))
        excel_root = backup.config.emergency_root / 'Excel'
        for record in delete:
            folder = excel_root / EXCEL_VERSION.fullmatch(record['path']).group(1)
            freed, code = _remove_version(folder, (*BOOKS, 'manifest.json'))
            size += freed
            if code:
                skipped.append(code)
                continue
            (backup.config.root / 'emergency' / (record['id'] + '.json')).unlink(missing_ok=True)
            removed.append(record['id'])
    except Exception:
        skipped.append('EMERGENCY_RETENTION_FAILED')
    details = {'files': len(removed), 'size': size, 'removed': removed, 'target': 'excel', 'skipped': len(skipped)}
    if skipped:
        code = skipped[0]
        backup.store.event('retention', 'FAILED', actor=actor, code=code, details=details)
        raise ValueError(code)
    if removed:
        backup.store.event('retention', 'SUCCESS', actor=actor, details=details)
    return {'deleted': len(removed), 'size': size, 'skipped': 0}


def preview(backup, records, jobs):
    policy = load_policy(backup)
    _, delete = plan(records, jobs, policy)
    return {'count': len(delete), 'size': sum(record.get('size') or 0 for record in delete)}
