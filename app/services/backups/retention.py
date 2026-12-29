"""Automatic rotation of full backups: hourly -> daily -> weekly, Master-managed policy.

The policy is a signed file next to the catalog. Deletion runs only in the worker, right after a
new copy passed integrity and drill checks, and never removes the newest checked copy, copies
used by queued/running jobs or anything on the external replica.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.database.maintenance import database_lease
from .store import key, now, stamp

KYIV = ZoneInfo('Europe/Kyiv')
DEFAULTS = {'enabled': True, 'hourly_hours': 48, 'daily_days': 7, 'weekly_weeks': 26}
BOUNDS = {'hourly_hours': (24, 720), 'daily_days': (1, 365), 'weekly_weeks': (1, 520)}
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
    policy = validate({name: data.get(name) for name in DEFAULTS})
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


def preview(backup, records, jobs):
    policy = load_policy(backup)
    _, delete = plan(records, jobs, policy)
    return {'count': len(delete), 'size': sum(record.get('size') or 0 for record in delete)}
