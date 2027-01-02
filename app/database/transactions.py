"""Transaction boundaries shared by services, never by repositories."""
from contextlib import contextmanager

from app.database.db import SessionLocal


@contextmanager
def service_transaction(db, *, commit=True, immediate=False):
    """Own a complete operation, or participate in a caller-owned transaction.

    With commit=False the caller must commit/rollback the entire unit, including
    after validation or flush failures. Never commit unrelated pending writes.
    Staff writes keep their stronger BEGIN IMMEDIATE boundary in write_unit.
    """
    if db.info.get("joined_writes"):
        commit = immediate = False
    if commit and (db.new or db.dirty or db.deleted):
        raise ValueError("Спочатку завершіть поточні незбережені зміни.")
    if immediate and not commit:
        raise ValueError("Блокування запису потребує власної транзакції.")
    try:
        from app.database.backup_maintenance import protect_write
        if immediate:
            db.rollback()
            if db.get_bind().dialect.name == "sqlite":
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        protect_write(db)
        previous=db.info.get('project2_write',False)
        db.info['project2_write']=True
        from app.services.access_context import authorization_snapshot
        with authorization_snapshot(db):
            yield db
            db.flush()
            if commit:
                db.commit()
    except Exception as error:
        if commit:
            db.rollback()
        if getattr(getattr(error, 'orig', None), 'sqlstate', None) in {'40001', '40P01', '55P03'}:
            raise ValueError('Конфлікт паралельних змін. Оновіть дані й повторіть операцію.') from error
        raise
    finally:
        db.info['project2_write']=locals().get('previous',False)


@contextmanager
def joined_writes(db):
    """Services called here join the caller's service_transaction instead of owning one.

    Use only inside an owning transaction: any failure must undo the whole unit.
    """
    previous = db.info.get("joined_writes", False)
    db.info["joined_writes"] = True
    try:
        yield db
    finally:
        db.info["joined_writes"] = previous


@contextmanager
def session_scope(db=None, *, session_factory=None, write=False):
    """Borrow without closing/committing, or own a legacy standalone session."""
    if db is not None and session_factory is not None:
        raise ValueError("Передайте сесію або фабрику сесій, не обидві одночасно.")
    owned = db is None
    session = (session_factory or SessionLocal)() if owned else db
    if owned and write:
        # Standalone services return loaded ORM data after closing their session,
        # as the former commit/refresh/close implementation did.
        session.expire_on_commit = False
    try:
        if write:
            with service_transaction(session, commit=owned):
                yield session
        else:
            yield session
    finally:
        if owned:
            session.close()
