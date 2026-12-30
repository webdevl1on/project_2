"""Read-only personnel adapter for the document designer."""

from collections import Counter

from app.models import Position, StaffVersion
from app.name_cases import CASES
from app.repositories.access_repository import AccessRepository
from app.repositories.organization_staff_repository import effective_position
from app.repositories.person_repository import PersonRepository
from app.repositories.staff_repository import active
from app.services.access import calendar, now
from app.services.access_views import scoped
from app.services.name_cases import resolve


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
    result = {"unit": position.unit_short, "short": position.name_short}
    for case in CASES:
        result["position:" + case] = getattr(position, "name_" + case)
    if acting:
        title = position.name_genitive
        for case in CASES:
            result["position:" + case] = (
                "Т.в.о. " + title[:1].lower() + title[1:] if title else ""
            )
        # The short title has no stored genitive form.
        result["short"] = ""
    return result


def staff_data(
    db,
    *,
    target=None,
    candidates=(),
    query="",
    person=None,
    acting=False,
    positions_only=False,
):
    on = calendar(now())
    acl = scoped(db)
    positions = {
        p.position_id: p
        for p in db.query(Position)
        .join(StaffVersion)
        .filter(
            active(StaffVersion, "valid_from", "valid_to", on), effective_position(on)
        )
        .order_by(Position.position_number)
        if not acl or acl.allowed("organization", position_id=p.position_id)
    }
    if target is not None and target not in positions:
        raise ValueError(
            "Посада недоступна. Виберіть чинну посаду в налаштуваннях учасника."
        )
    office = positions.get(target)
    _, states = AccessRepository.topology(db, on)
    parents = {s.org_unit_id: s.primary_parent_id for s in states}
    options = {key: p for key, p in positions.items() if within(p, office, parents)}
    if positions_only:
        return [
            {
                "id": key,
                "label": f"№{p.position_number} · {p.unit_short} · {p.name_nominative}",
            }
            for key, p in options.items()
        ]
    rows = []
    for member, name, rank, assignment, p in PersonRepository.picker_rows(
        db, on, official_only=True
    ):
        if p.position_id not in options or (
            acl and not acl.allowed("basic", person_id=member.person_id)
        ):
            continue
        rows.append((member, name, rank, p))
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
        if query.strip() and query.strip().casefold() in item["label"].casefold():
            matches.append(item)
    if person and not selected:
        raise ValueError(
            "Особа недоступна або призначення неоднозначне. Повторіть пошук."
        )
    forms = position_forms(office, acting)
    if selected:
        member, name, rank, p = selected
        if not office:
            forms.update(position_forms(p, acting))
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
        "recommended": sorted(
            recommended, key=lambda item: candidates.index(item["position"])
        ),
        "matches": matches[:30],
        "unavailable": len(set(candidates) - options.keys()),
    }
