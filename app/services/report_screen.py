"""Read-only preparation of a report draft. No persistence of selections or files."""

from collections import defaultdict
from dataclasses import replace

from app.repositories import report_repository as repo
from app.services.document_generator.blocks import (
    DEFAULT_TITLE,
    LABELS,
    MAX_BLOCKS,
    MAX_REPORTS,
    MAX_TEXT,
    MAX_TITLE,
    default_fields,
    preview_report,
    report_choices,
    with_titles,
)
from app.services.document_generator.catalog import (
    OPTIONS,
    Choice,
    ChoiceError,
    format_date,
    validate_corrections,
)
from app.services.document_generator.report_docx import export_report
from app.services.document_staff import PROFILE_FIELDS, person_fields, staff_data
from app.services.report_addresses import Addresses, person_label
from app.services.report_storage import (
    identifier,
    read_layout,
    reference,
    validate_body_roles,
)
from app.utils.date_utils import format_calendar_date, parse_exact_date


def screen(db, key, editing):
    saved = read_layout(db, key)
    if not saved["is_active"]:
        raise ValueError("Макет вимкнено.")
    addresses = Addresses(db)
    return {
        **saved,
        "layout": with_titles(saved["layout"]),
        "defaultTitle": DEFAULT_TITLE,
        "maxTitle": MAX_TITLE,
        "editing": editing,
        "exampleName": Choice(
            "Автор", "full_name", "sign", "nominative", "keep"
        ).render("", {}, True),
        "catalog": OPTIONS,
        "labels": LABELS,
        "defaults": {kind: default_fields(kind) for kind in ("address", "signature")},
        "maxReports": MAX_REPORTS,
        "maxBlocks": MAX_BLOCKS + 1,  # Includes the mandatory title.
        "maxText": MAX_TEXT,
        "date": format_calendar_date(addresses.roster.on),
        "staff": staff_data(db, roster=addresses.roster, positions_only=True),
        "directory": [
            {"id": row.id, "label": row.name_nominative}
            for row in repo.officials(db)
            if row.is_active
        ],
    }


def search(db, data):
    """POST only. Use the same scoped roster and candidate order as designer 1.3."""
    addresses = Addresses(db)
    query = data.get("query", "")
    if not isinstance(query, str) or len(query) > 120:
        raise ValueError("Перевірте запит пошуку.")
    office = data.get("office")
    target = None
    if office is not None:
        source, key = reference(office)
        if source == "staff":
            target = key
    candidates = data.get("candidates", [])
    if not isinstance(candidates, list) or len(candidates) > 300:
        raise ValueError("Перевірте перелік посад.")
    if data.get("positions_only") is True:
        return staff_data(
            db, roster=addresses.roster, target=target, positions_only=True
        )
    result = staff_data(
        db,
        roster=addresses.roster,
        target=target,
        acting=True,
        query=query,
        candidates=[identifier(i) for i in candidates],
    )
    matches = [item for item in result["matches"] if item["position"] != target]
    if office and query.strip():
        for row in repo.officials(db):
            if (
                not row.is_active
                or not row.name
                or (source == "directory" and row.id == key)
            ):
                continue
            label = f"{row.name} {row.surname.upper()} · {row.name_nominative}"
            if query.strip().casefold() in label.casefold():
                matches.append({"id": row.id, "label": label, "source": "directory"})
    return {
        "matches": matches[:30],
        "recommended": result["recommended"],
        "unavailable": result["unavailable"],
    }


def _address_data(addresses, block, mode, override, example):
    office, role = block["office"], block["role"]
    result = addresses.for_report(office, mode, role, override)
    values = result.pop("values")
    person = result.pop("person_id")
    if example:
        # Only the target title is real in the layout editor.
        values = {
            k: v
            for k, v in values.items()
            if k.startswith(role + ":position:")
            or k in (role + ":unit", role + ":short")
        }
        person = None
    else:
        result["person"] = person_label(
            {k.split(":", 1)[1]: v for k, v in values.items()}
        )
        current = addresses.appointments.get(reference(office))
        result["appointment"] = current.id if current else None
        if current:
            result["performer"] = (
                {"source": "staff", "id": current.person_id}
                if current.person_id
                else {"source": "directory", "id": current.official_id}
            )
    return values, person, result


def prepare(db, data, *, word=False):
    addresses = Addresses(db)
    layout = data.get("layout")
    choices = list(report_choices(layout))
    validate_body_roles(layout)
    example = data.get("example", False)
    mode = data.get("mode", "current")
    if (
        type(example) is not bool
        or (example and word)
        or mode not in ("current", "standard")
    ):
        raise ValueError("Перевірте режим рапорту.")
    people = data.get("people", {})
    overrides = data.get("overrides", {})
    corrections = dict(validate_corrections(data.get("corrections")))
    if corrections.keys() - {choice.correction_key for choice in choices}:
        raise ChoiceError("Виправлення не відповідає полям рапорту.")
    if not isinstance(people, dict) or not isinstance(overrides, dict):
        raise ChoiceError("Перевірте вибір учасників.")
    if example and (people or overrides or corrections):
        raise ValueError("У макеті доступний лише приклад.")
    day = parse_exact_date(
        data.get("date", format_calendar_date(addresses.roster.on)), required=True
    )
    # Manual dates are entered in the same format as the report date.
    for key, value in corrections.items():
        _, code, fmt, _ = key.split(":")
        if code == "date" and value.strip():
            manual_day = parse_exact_date(value, required=True)
            corrections[key] = format_date(manual_day.isoformat(), fmt)
    fields = defaultdict(set)
    values = {}
    for choice in choices:
        fields[choice.role].add(choice.field)
        if example:
            for source in choice.sources(""):
                values[source["key"]] = source["example"]
        values[choice.role + ":date"] = day.isoformat()

    info = {}
    roles = set()
    address_roles = set()
    for report in layout["reports"]:
        roles.add(report["author"])
        for block in report["blocks"]:
            if block["type"] == "signature" and block["source"]["kind"] == "person":
                roles.add(block["source"]["role"])
            if block["type"] != "address":
                continue
            role, key = block["role"], block["id"]
            address_roles.add(role)
            resolved, person, info[key] = _address_data(
                addresses,
                block,
                "standard" if example else mode,
                overrides.get(key),
                example,
            )
            values.update(resolved)
            requested = fields[role] & PROFILE_FIELDS
            if requested and person:
                values.update(person_fields(db, person, requested, role=role)["values"])
    if overrides.keys() - info.keys() or people.keys() - (
        (roles | fields.keys()) - address_roles
    ):
        raise ValueError("Перевірте учасників і адресатів рапорту.")
    for role, key in people.items():
        selected = staff_data(
            db,
            roster=addresses.roster,
            person=identifier(key),
            fields=fields[role] & PROFILE_FIELDS,
        )
        values.update({role + ":" + k: v for k, v in selected["values"].items()})
    if word:
        return export_report(layout, values, corrections=corrections)
    # Corrections refer to the formatted value before the per-occurrence register.
    originals = {}
    for choice in choices:
        key = choice.correction_key
        if key in originals:
            continue
        try:
            originals[key] = (
                format_calendar_date(day)
                if choice.field == "date"
                else replace(choice, register="keep").render("", values, False)
            )
        except ChoiceError:
            originals[key] = ""
    return {
        **preview_report(layout, values, corrections=corrections),
        "originals": originals,
        "addresses": info,
    }
