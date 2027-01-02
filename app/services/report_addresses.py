"""Resolve a target office separately from the person currently signing for it."""

from functools import cached_property

from app.models import ReportActing, ReportOfficial
from app.repositories import report_repository as repo
from app.services.access import now
from app.services.document_generator.catalog import validate_role
from app.services.document_staff import StaffRoster, position_forms, staff_data
from app.services.report_storage import (
    Conflict,
    admin,
    audit,
    identifier,
    layout_data,
    official_forms,
    reference,
    write,
)


def _target(row):
    return (
        ("staff", row.position_id) if row.position_id else ("directory", row.office_id)
    )


def person_label(values):
    return " ".join(
        filter(
            None,
            (
                values.get("rank:nominative"),
                values.get("name:nominative"),
                values.get("surname:nominative", "").upper(),
            ),
        )
    )


class Addresses:
    """Request-local cache only. Never reuse an address lookup after a write."""

    def __init__(self, db):
        admin(db)
        self.db = db
        self._cache = {}

    @cached_property
    def roster(self):
        return StaffRoster(self.db)

    @cached_property
    def appointments(self):
        return {_target(row): row for row in repo.current(self.db)}

    def _office(self, source, key):
        if source == "staff":
            row = self.roster.positions.get(key)
        else:
            row = self.db.get(ReportOfficial, key)
            if row and not row.is_active:
                row = None
        if not row:
            raise ValueError("Посада нечинна або недоступна. Перевірте адресата.")
        return row

    def _standard(self, source, key, office):
        if source == "directory":
            return (key if office.name else None), official_forms(self.db, office)
        data = staff_data(
            self.db, roster=self.roster, target=key, include_identity=True
        )
        return data["person_id"], data["values"]

    def _performer(self, row):
        if row.person_id:
            try:
                data = staff_data(self.db, roster=self.roster, person=row.person_id)
            except ValueError:
                raise ValueError(
                    "Виконувач вибув або не має однозначного чинного призначення."
                ) from None
            return data["values"]
        official = self.db.get(ReportOfficial, row.official_id)
        if (
            not official
            or not official.is_active
            or not official.name
            or official.holder_version != row.holder_version
        ):
            raise ValueError(
                "Посадова особа вибула, змінилася або вимкнена. Вкажіть Т.в.о. повторно."
            )
        return official_forms(self.db, official)

    def _resolve(self, source, key, mode, local=None):
        acting = self.appointments.get((source, key)) if mode == "current" else None
        if local is not None:
            acting = local
        warnings = []
        values = {}
        vacant = True
        person_id = None
        try:
            office = self._office(source, key)
            holder, standard = self._standard(source, key, office)
            values = position_forms(office, bool(acting))
            if acting:
                if acting == "pending":
                    raise ValueError("Виберіть виконувача обов’язків.")
                if holder is not None and holder == (
                    acting.person_id if source == "staff" else acting.official_id
                ):
                    raise ValueError(
                        "Виконувач уже обіймає цю посаду. Поверніть штатного."
                    )
                person = self._performer(acting)
                person_id = acting.person_id
                if not office.name_genitive:
                    warnings.append("Бракує родового відмінка цільової посади.")
                vacant = False
            else:
                person = standard
                person_id = holder if source == "staff" else None
                vacant = holder is None
                if vacant:
                    warnings.append(
                        "Посада вакантна або штатне призначення неоднозначне."
                    )
            # Position, unit and abbreviation always belong to the target.
            values.update(
                {
                    k: v
                    for k, v in person.items()
                    if k.startswith(("rank:", "surname:", "name:", "patronymic:"))
                }
            )
        except ValueError as exc:
            warnings.append(str(exc))
        return {
            "values": {k: v or "" for k, v in values.items()},
            "person_id": person_id,
            "vacant": vacant,
            "acting": bool(acting),
            "warnings": warnings,
        }

    def for_report(self, office, mode, role, override=None):
        """Resolve a transient selection without changing the saved appointment."""
        if mode not in ("standard", "current"):
            raise ValueError("Невідомий режим адресата.")
        validate_role(role)
        source, key = reference(office)
        if override is None or override == "standard":
            lookup = (source, key, "standard" if override else mode)
            if lookup not in self._cache:
                self._cache[lookup] = self._resolve(*lookup)
            item = self._cache[lookup]
        else:
            local = "pending" if override == "pending" else self.performer(override)
            item = self._resolve(source, key, mode, local)
        return {
            **item,
            "values": {role + ":" + k: v for k, v in item["values"].items()},
        }

    def performer(self, ref):
        kind, person = reference(ref)
        if kind == "staff":
            return ReportActing(person_id=person)
        return ReportActing(
            official_id=person, holder_version=self._office(kind, person).holder_version
        )

    def resolve(self, office, mode="current", role="Адресат"):
        result = self.for_report(office, mode, role)
        result.pop("person_id")
        return result

    def summary(self, office, mode="current"):
        item = self.resolve(office, mode)
        values = {k.split(":", 1)[1]: v for k, v in item["values"].items()}
        source = "Штат" if office["source"] == "staff" else "Довідник"
        return {
            "available": bool(values),
            "position": values.get("position:nominative")
            or f"{source} · ID {office['id']}",
            "person": person_label(values),
            "warnings": item["warnings"],
            "acting": item["acting"],
        }

    def page(self):
        staff = staff_data(self.db, roster=self.roster, positions_only=True)
        members = staff_data(self.db, roster=self.roster, people_only=True)
        officials = [r for r in repo.officials(self.db) if r.is_active]
        appointments = []
        for (source, key), row in self.appointments.items():
            office = {"source": source, "id": key}
            appointments.append(
                {
                    "id": row.id,
                    "office": office,
                    "standard": self.summary(office, "standard"),
                    "current": self.summary(office),
                }
            )
        layouts = []
        for row in repo.layouts(self.db):
            layout = layout_data(row)
            addresses = [
                self.summary(b["office"])
                for r in layout["layout"]["reports"]
                for b in r["blocks"]
                if b["type"] == "address"
            ]
            layouts.append(
                {
                    "id": row.id,
                    "revision": row.revision,
                    "name": row.name,
                    "addresses": addresses,
                }
            )
        return {
            "appointments": appointments,
            "layouts": layouts,
            "staff": staff,
            "members": members,
            "officials": officials,
        }


def set_acting(db, office, performer, *, expected=None):
    """Create if vacant. Replacement requires the exact open appointment the admin saw."""
    source, key = reference(office)
    kind, person = reference(performer)
    with write(db) as actor:
        old = repo.lock_target(db, source, key)
        if (old.id if old else None) != (
            identifier(expected) if expected is not None else None
        ):
            raise Conflict("Т.в.о. змінився. Оновіть сторінку перед заміною.")
        addresses = Addresses(db)
        target = addresses._office(source, key)
        holder, _ = addresses._standard(source, key, target)
        if source == kind and (
            holder == person or source == "directory" and key == person
        ):
            raise ValueError("Штатна особа не може заміщати себе.")
        stamp = now()
        new = addresses.performer(performer)
        new.started_by, new.started_at = actor, stamp
        if source == "staff":
            new.position_id = key
        else:
            new.office_id = key
        addresses._performer(new)
        if old:
            old.ended_at, old.ended_by = stamp, actor
            audit(db, actor, old, "end_acting")
        db.add(new)
        audit(db, actor, new, "replace_acting" if old else "start_acting", created=True)
        return new.id


def end_acting(db, office, expected):
    with write(db) as actor:
        row = repo.lock_target(db, *reference(office))
        if not row or row.id != identifier(expected):
            raise Conflict("Т.в.о. змінився. Оновіть сторінку.")
        row.ended_at, row.ended_by = now(), actor
        audit(db, actor, row, "end_acting")
