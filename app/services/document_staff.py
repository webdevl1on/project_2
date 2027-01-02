"""Read-only personnel adapter for the document designer."""

from collections import Counter
from functools import cached_property

from app.models import Person, Position, StaffVersion
from app.name_cases import CASES
from app.repositories.access_repository import AccessRepository
from app.repositories.document_fields import document_rows, personal_rows, service_rows
from app.repositories.organization_staff_repository import effective_position
from app.repositories.person_repository import PersonRepository
from app.repositories.staff_repository import active
from app.services.access import calendar, now
from app.services.access_views import scoped
from app.services.document_generator.catalog import CATALOG
from app.services.name_cases import resolve
from app.utils.address_format import format_address
from app.utils.date_utils import format_calendar_date, format_partial_date

# Role-independent source keys mirror staff_data. The caller may request full Choice keys.
PROFILE_CATEGORIES = {
    "basic": {"rank_short"},
    "personal": {"birth_date", "personal_number", "actual", "registration", "phones"},
    "documents": {"tax_number", "passport", "issued"},
    "service": {"mob_date", "tcc"},
}
PROFILE_FIELDS = frozenset().union(*PROFILE_CATEGORIES.values())


def _short_rank(db, person_id):
    """Reserved for a future abbreviation directory. Never infer it from a rank."""
    return ""


def _partial(day, month, year):
    if day is None and month is None and year is None:
        return ""
    return format_partial_date(day, month, year)


def _personal(db, person_id, codes, values, ambiguous):
    rows = personal_rows(db, person_id, codes)
    if not rows:
        return
    if "birth_date" in codes:
        row = rows[0]
        values["birth_date"] = _partial(row.birth_day, row.birth_month, row.birth_year)
    if "personal_number" in codes:
        values["personal_number"] = rows[0].personal_number
    # The two one-to-many joins can repeat rows. Keep distinct records, even for equal text.
    if "phones" in codes:
        phones = {r.phone_id: r.value.strip() for r in rows if r.phone_id is not None}
        values["phones"] = ", ".join(phones.values())
    for kind in codes & {"actual", "registration"}:
        addresses = {r.address_id: r for r in rows if r.kind == kind}
        if len(addresses) > 1:
            ambiguous.add(kind)
        elif addresses:
            values[kind] = format_address(dict(next(iter(addresses.values()))))


def _documents(db, person_id, codes, values, ambiguous):
    rows = document_rows(db, person_id, codes)
    if not rows:
        return
    row = rows[0]
    if "tax_number" in codes:
        values["tax_number"] = row.tax_number
    if len(rows) > 1:
        ambiguous.update(codes & {"passport", "issued"})
        return
    if "passport" in codes and (row.passport_number or "").strip():
        values["passport"] = " ".join(
            filter(
                None, ((row.passport_series or "").strip(), row.passport_number.strip())
            )
        )
    if "issued" in codes:
        issued = _partial(
            row.passport_issued_day, row.passport_issued_month, row.passport_issued_year
        )
        values["issued"] = ", ".join(
            filter(None, ((row.passport_issued_by or "").strip(), issued))
        )


def _service(db, person_id, codes, values, ambiguous):
    rows = service_rows(db, person_id, codes)
    if len(rows) > 1:
        ambiguous.update(codes)
    elif rows:
        row = rows[0]
        if "mob_date" in codes and row.mobilization_date:
            values["mob_date"] = format_calendar_date(row.mobilization_date)
        if "tcc" in codes:
            values["tcc"] = (row.document_tcc_name or "").strip() or row.official_name


def person_fields(db, person_id, codes, *, role=None):
    """Read only the requested profile fields. Warnings never contain profile values."""
    requested = set(codes)
    if not requested <= PROFILE_FIELDS:
        raise ValueError("Невідоме поле анкети.")
    values, warnings, ambiguous = {}, {}, set()
    readers = {"personal": _personal, "documents": _documents, "service": _service}
    with db.no_autoflush:
        acl = scoped(db) if requested else None
        for category, fields in PROFILE_CATEGORIES.items():
            needed = fields & requested
            if not needed:
                continue
            if acl and not acl.allowed(category, person_id=person_id):
                warnings.update(dict.fromkeys(needed, "Доступ обмежено"))
                continue
            if category == "basic":
                values["rank_short"] = _short_rank(db, person_id)
            else:
                readers[category](db, person_id, needed, values, ambiguous)
            for code in sorted(needed):
                values[code] = (values.get(code) or "").strip()
                if not values[code]:
                    reason = (
                        "Кілька чинних записів" if code in ambiguous else "Немає даних"
                    )
                    warnings[code] = f"{reason} · {CATALOG[code]['label']}"
    prefix = f"{role}:" if role else ""
    return {"values": {prefix + k: v for k, v in values.items()}, "warnings": warnings}


def within(position, target, parents):
    if not target or position.position_id == target.position_id:
        return True
    root = target.managed_unit_id or target.org_unit_id
    if root is None:
        return (
            position.org_unit_id is None
            and position.staff_version_id == target.staff_version_id
            and position.unit_short == target.unit_short
        )
    unit = position.org_unit_id
    seen = set()
    while unit and unit not in seen:
        if unit == root:
            return True
        seen.add(unit)
        unit = parents.get(unit)
    return False


def position_forms(position, acting):
    if not position:
        return {}
    result = {
        "unit": getattr(position, "unit_short", ""),
        "short": getattr(position, "name_short", ""),
    }
    for case in CASES:
        result["position:" + case] = getattr(position, "name_" + case, "")
    if acting:
        title = position.name_genitive
        for case in CASES:
            result["position:" + case] = (
                "Т.в.о. " + title[:1].lower() + title[1:] if title else ""
            )
        # The short title has no stored genitive form.
        result["short"] = ""
    return result


class StaffRoster:
    """One request's ACL-filtered positions and current assignments, never a global cache."""

    def __init__(self, db):
        self.db = db
        self.on = calendar(now())
        self.acl = scoped(db)
        self.positions = {
            p.position_id: p
            for p in db.query(Position)
            .join(StaffVersion)
            .filter(
                active(StaffVersion, "valid_from", "valid_to", self.on),
                effective_position(self.on),
            )
            .order_by(Position.position_number)
            if not self.acl
            or self.acl.allowed("organization", position_id=p.position_id)
        }
        _, states = AccessRepository.topology(db, self.on)
        self.parents = {s.org_unit_id: s.primary_parent_id for s in states}

    @cached_property
    def rows(self):
        return [
            (member, name, rank, p)
            for member, name, rank, _, p in PersonRepository.picker_rows(
                self.db,
                self.on,
                official_only=True,
                person_columns=(Person.person_id, Person.sex),
            )
            if p.position_id in self.positions
            and (not self.acl or self.acl.allowed("basic", person_id=member.person_id))
        ]


def staff_data(
    db,
    *,
    target=None,
    candidates=(),
    query="",
    person=None,
    acting=False,
    positions_only=False,
    fields=(),
    roster=None,
    people_only=False,
    include_identity=False,
):
    roster = roster or StaffRoster(db)
    positions = roster.positions
    if target is not None and target not in positions:
        raise ValueError(
            "Посада недоступна. Виберіть чинну посаду в налаштуваннях учасника."
        )
    office = positions.get(target)
    options = {
        key: p for key, p in positions.items() if within(p, office, roster.parents)
    }
    if positions_only:
        return [
            {
                "id": key,
                "label": f"№{p.position_number} · {p.unit_short} · {p.name_nominative}",
            }
            for key, p in options.items()
        ]
    rows = [row for row in roster.rows if row[3].position_id in options]
    counts = Counter(row[0].person_id for row in rows)
    holders = [row for row in rows if row[3].position_id == target]
    selected = None
    matches = []
    recommended = []
    for row in rows:
        member, name, rank, p = row
        pid = member.person_id
        if counts[pid] != 1:
            continue
        if pid == person or (
            not person and not acting and len(holders) == 1 and p.position_id == target
        ):
            selected = row
        full = (
            " ".join(filter(None, (name.surname, name.name, name.patronymic)))
            if name
            else "Без ПІБ"
        )
        item = {
            "id": pid,
            "position": p.position_id,
            "label": f"{rank.nominative if rank else ''} {full} · №{p.position_number} {p.name_short}",
        }
        if acting and p.position_id in candidates and p.position_id != target:
            recommended.append(item)
        if people_only or (
            query.strip() and query.strip().casefold() in item["label"].casefold()
        ):
            matches.append(item)
    if people_only:
        return matches
    if person and not selected:
        raise ValueError(
            "Особа недоступна або призначення неоднозначне. Повторіть пошук."
        )
    forms = position_forms(office, acting)
    warnings = {}
    if selected:
        member, name, rank, p = selected
        if not office:
            forms.update(position_forms(p, acting))
        if fields and not query:
            profile = person_fields(db, member.person_id, fields)
            forms.update(profile["values"])
            warnings = profile["warnings"]
        if name:
            for part, data in resolve(db, name, member.sex).items():
                forms.update(
                    {part + ":" + case: value for case, value in data["forms"].items()}
                )
        if rank:
            forms.update({"rank:" + case: getattr(rank, case, None) for case in CASES})
    return {
        "values": {k: v or "" for k, v in forms.items()},
        "selected": bool(selected),
        **(
            {"person_id": selected[0].person_id if selected else None}
            if include_identity
            else {}
        ),
        **({"warnings": warnings} if fields else {}),
        "recommended": sorted(
            recommended, key=lambda item: candidates.index(item["position"])
        ),
        "matches": matches[:30],
        "unavailable": len(set(candidates) - options.keys()),
    }
