"""Additional record queries only; transaction ownership belongs to the service."""
from app.database.locking import locked_get
from sqlalchemy import func, select
from app.models import Person, PersonnelAudit, PersonMarkPhoto
from app.models.profile_details import MODELS


class ProfileRecordRepository:
    @staticmethod
    def person(db, person_id):
        return locked_get(db,Person,person_id)

    @staticmethod
    def get(db, kind, key):
        return locked_get(db,MODELS[kind],key)

    @staticmethod
    def rows(db, kind, person_id):
        model = MODELS[kind]
        return list(db.scalars(select(model).where(model.person_id == person_id).order_by(model.id.desc())))

    @staticmethod
    def other_owner(db, kind, person_id, /, **values):
        """Whether an active record with the same identity belongs to somebody else."""
        model = MODELS[kind]
        query = select(model.id).where(model.person_id != person_id, model.is_removed.is_(False))
        for key, value in values.items():
            column = getattr(model, key)
            query = query.where(column.is_(None) if value is None else column == value)
        return db.scalar(query.limit(1)) is not None

    @staticmethod
    def audits(db, kind, person_id):
        return list(db.scalars(select(PersonnelAudit).where(
            PersonnelAudit.person_id == person_id, PersonnelAudit.entity == kind
        ).order_by(PersonnelAudit.id.desc())))

    @staticmethod
    def add(db, row):
        db.add(row)
        return row

    @staticmethod
    def photo(db, key):
        return locked_get(db, PersonMarkPhoto, key)

    @staticmethod
    def photos(db, person_id):
        return list(db.scalars(select(PersonMarkPhoto).where(PersonMarkPhoto.person_id == person_id)
                               .order_by(PersonMarkPhoto.mark_id, PersonMarkPhoto.sort_order, PersonMarkPhoto.id)))

    @staticmethod
    def next_photo_order(db, mark_id):
        return (db.scalar(select(func.max(PersonMarkPhoto.sort_order)).where(PersonMarkPhoto.mark_id == mark_id)) or 0) + 1
