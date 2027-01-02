"""Version 1 report layouts. Roles are keys into runtime values, never personnel records."""

import re
from dataclasses import dataclass

from . import _INVALID_XML
from .catalog import (
    CATALOG,
    Choice,
    ChoiceError,
    validate_corrections,
    validate_role,
    validate_values,
)
from .definition import render_field
from .designer import MAX_SLOTS
from .ooxml import MAIN

VERSION = 1
MAX_REPORTS = 10
MAX_BLOCKS = 30
MAX_TEXT = 20_000
MAX_TITLE = 200
DEFAULT_TITLE = "РАПОРТ"
LABELS = {
    "address": "Адресат",
    "title": "Заголовок",
    "body": "Тіло рапорту",
    "signature": "Підписант",
    "approval": "Погоджувачі",
}
FIELD_KEYS = {"field", "format", "case", "register"}
BASE_KEYS = {"id", "type"}


def default_fields(kind):
    """Return fresh editable defaults for an address or signature."""
    if kind not in ("address", "signature"):
        raise ChoiceError("Оберіть блок «Адресат» або «Підписант».")
    case = "dative" if kind == "address" else "nominative"
    items = [
        ("position", "full", case, "first"),
        ("rank", "full", case, "lower"),
        ("full_name", "sign", case, "keep"),
    ]
    if kind == "signature":
        items.append(("date", "hand", "", "keep"))
    return [
        {
            "field": code,
            "format": fmt,
            "case": form,
            "register": register,
            "enabled": True,
        }
        for code, fmt, form, register in items
    ]


@dataclass(frozen=True)
class Line:
    style: str
    fragments: tuple[str | Choice, ...] = ()


@dataclass(frozen=True)
class Block:
    id: str | None
    type: str
    lines: list[Line]


def _keys(obj, expected):
    if not isinstance(obj, dict) or obj.keys() != expected:
        raise ChoiceError("Перевірте склад і назви параметрів.")


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ChoiceError("Некоректний ідентифікатор.")
    return value


def _unique(obj, seen):
    key = _identifier(obj.get("id"))
    if key in seen:
        raise ChoiceError("Ідентифікатор повторюється.")
    seen.add(key)


def _validate_address(block):
    keys = BASE_KEYS | {"role", "office", "fields"}
    if "candidates" in block:
        keys.add("candidates")
        ids = block["candidates"]
        if (
            not isinstance(ids, list)
            or len(ids) > 300
            or any(type(i) is not int or not 0 < i <= 2147483647 for i in ids)
            or len(ids) != len(set(ids))
        ):
            raise ChoiceError("Перевірте перелік посад для Т.в.о.")
    _keys(block, keys)
    office = block["office"]
    _keys(office, {"source", "id"})
    if (
        office["source"] not in ("staff", "directory")
        or type(office["id"]) is not int
        or office["id"] <= 0
        or (office["source"] == "staff" and office["id"] in block.get("candidates", []))
    ):
        raise ChoiceError("Перевірте посилання на посаду.")
    validate_role(block["role"])


def _index(layout):
    """Check identities before resolving references, including forward references."""
    _keys(layout, {"version", "reports"})
    if type(layout["version"]) is not int or layout["version"] != VERSION:
        raise ChoiceError("Непідтримувана версія макета.")
    reports = layout["reports"]
    if not isinstance(reports, list) or not 1 <= len(reports) <= MAX_REPORTS:
        raise ChoiceError(f"У документі має бути від 1 до {MAX_REPORTS} рапортів.")
    seen = set()
    addresses = {}
    for number, report in enumerate(reports, 1):
        try:
            _keys(report, {"id", "author", "blocks"})
            _unique(report, seen)
            validate_role(report["author"])
            blocks = report["blocks"]
            if not isinstance(blocks, list) or len(blocks) > MAX_BLOCKS + 1:
                raise ChoiceError(f"Очікується до {MAX_BLOCKS} блоків і заголовок.")
            titles = sum(
                isinstance(b, dict) and b.get("type") == "title" for b in blocks
            )
            if titles > 1:
                raise ChoiceError("У рапорті може бути лише один заголовок.")
            if len(blocks) - titles > MAX_BLOCKS:
                raise ChoiceError(f"Очікується список до {MAX_BLOCKS} блоків.")
        except ChoiceError as exc:
            raise ChoiceError(f"Рапорт №{number} · {exc}") from exc
        for index, block in enumerate(blocks, 1):
            kind = block.get("type") if isinstance(block, dict) else None
            if not isinstance(kind, str) or kind not in LABELS:
                raise ChoiceError(
                    f"Рапорт №{number} · Блок №{index} · Невідомий тип блока."
                )
            try:
                _unique(block, seen)
                if kind == "address":
                    _validate_address(block)
                    addresses[report["id"], block["id"]] = block["role"]
            except ChoiceError as exc:
                raise ChoiceError(
                    f"Рапорт №{number} · {LABELS[kind]} №{index} · {exc}"
                ) from exc
    return addresses


def _signer(source, author, addresses):
    kind = source.get("kind") if isinstance(source, dict) else None
    if kind == "author":
        _keys(source, {"kind"})
        return author
    if kind == "person":
        _keys(source, {"kind", "role"})
        validate_role(source["role"])
        return source["role"]
    if kind == "address":
        _keys(source, {"kind", "report_id", "block_id"})
        key = _identifier(source["report_id"]), _identifier(source["block_id"])
        if key not in addresses:
            raise ChoiceError("Не знайдено вказаний рапорт або його адресата.")
        return addresses[key]
    raise ChoiceError("Невідоме джерело підписанта.")


def _choice(item, role):
    if item["field"] == "text":
        raise ChoiceError("Вільний текст додають фрагментом тіла рапорту.")
    return Choice(role=role, **{key: item[key] for key in FIELD_KEYS})


def _signature_lines(fields):
    lines = []
    for field in fields:
        if field.field in ("full_name", "name"):
            if lines and lines[-1].style == "ReportRank":
                (rank,) = lines.pop().fragments
                lines.append(Line("ReportRankName", (rank, "\t", field)))
            else:
                lines.append(Line("ReportName", (field,)))
        else:
            style = {
                "rank": "ReportRank",
                "rank_short": "ReportRank",
                "date": "ReportDate",
                "position": "ReportPosition",
            }.get(field.field, "ReportDetail")
            lines.append(Line(style, (field,)))
    return lines


def _body(block, remaining):
    single = block.get("single_person")
    if type(single) is not bool:
        raise ChoiceError("Укажіть, чи дані належать одній особі.")
    _keys(
        block,
        BASE_KEYS | {"single_person", "paragraphs"} | ({"role"} if single else set()),
    )
    if single:
        validate_role(block["role"])
    if not isinstance(block["paragraphs"], list):
        raise ChoiceError("Очікується список абзаців.")
    lines, count, length = [], 0, 0
    for paragraph in block["paragraphs"]:
        if not isinstance(paragraph, list):
            raise ChoiceError("Абзац має містити список фрагментів.")
        parts = []
        for item in paragraph:
            kind = item.get("type") if isinstance(item, dict) else None
            if kind == "text":
                _keys(item, {"type", "text"})
                text = item["text"]
                if (
                    not isinstance(text, str)
                    or _INVALID_XML.search(text)
                    or re.search(r"[\t\n\r\x7f-\x9f]", text)
                ):
                    raise ChoiceError("Перевірте текст і вилучіть керівні символи.")
                length += len(text)
                if length > MAX_TEXT:
                    raise ChoiceError(f"У тілі дозволено до {MAX_TEXT} символів.")
                if text:
                    parts.append(text)
            elif kind == "field":
                _keys(item, FIELD_KEYS | {"type"} | (set() if single else {"role"}))
                count += 1
                if count > remaining:
                    raise ChoiceError(f"У документі дозволено до {MAX_SLOTS} полів.")
                parts.append(_choice(item, block["role"] if single else item["role"]))
            else:
                raise ChoiceError("Невідомий тип фрагмента.")
        lines.append(Line("ReportBody", tuple(parts)))
    return lines, count


def _lines(block, author, addresses, remaining, manual):
    kind = block["type"]
    if kind == "title":
        _keys(block, BASE_KEYS | {"text"})
        text = block["text"]
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > MAX_TITLE
            or _INVALID_XML.search(text)
            or re.search(r"[\t\n\r\x7f-\x9f\u2028\u2029]", text)
        ):
            raise ChoiceError(f"Введіть заголовок одним рядком до {MAX_TITLE} символів.")
        return [Line("ReportTitle", (text,))], 0
    if kind == "approval":
        _keys(block, BASE_KEYS)
        return [], 0
    if kind == "body":
        return _body(block, remaining)
    if kind == "signature":
        _keys(block, BASE_KEYS | {"source", "fields"})
        role = _signer(block["source"], author, addresses)
    else:
        role = block["role"]
    items = block["fields"]
    if not isinstance(items, list):
        raise ChoiceError("Очікується список полів.")
    if len(items) > remaining:
        raise ChoiceError(f"У документі дозволено до {MAX_SLOTS} полів.")
    enabled = []
    for item in items:
        keys = FIELD_KEYS | {"enabled"}
        if isinstance(item, dict) and "manual" in item:
            keys.add("manual")
            if type(item["manual"]) is not bool:
                raise ChoiceError("Перевірте джерело поля.")
        _keys(item, keys)
        if type(item["enabled"]) is not bool:
            raise ChoiceError("Укажіть, чи поле увімкнене.")
        choice = _choice(item, role)
        if item["enabled"]:
            enabled.append(choice)
            if item.get("manual") and manual is not None:
                manual.add(choice.correction_key)
    if kind == "address":
        return [Line("ReportAddress", (field,)) for field in enabled], len(items)
    return _signature_lines(enabled), len(items)


def with_titles(layout):
    """Expose implicit v1 headings in their original positions after indexing IDs."""
    reports = layout["reports"]
    used = {r["id"] for r in reports}
    used.update(b["id"] for r in reports for b in r["blocks"])
    result = []
    serial = 0
    for report in reports:
        blocks = report["blocks"]
        kinds = [b["type"] for b in blocks]
        if "title" in kinds:
            result.append(report)
            continue
        serial += 1
        while f"title-{serial}" in used:
            serial += 1
        title = {"id": f"title-{serial}", "type": "title", "text": DEFAULT_TITLE}
        if "body" in kinds:
            index = kinds.index("body")
        else:
            index = max((i + 1 for i, k in enumerate(kinds) if k == "address"), default=0)
        result.append({**report, "blocks": [*blocks[:index], title, *blocks[index:]]})
    return {**layout, "reports": result}


def _with_spacing(blocks, previous):
    """Share one pair of blank paragraphs where a title meets a report boundary."""
    gap = Block(None, "gap", [Line("ReportGap"), Line("ReportGap")])
    result = []
    first = True
    for block in blocks:
        if not block.lines:
            result.append(block)
            continue
        between_reports = first and previous is not None
        before_signature = previous == "body" and block.type == "signature"
        if previous != "title" and (
            between_reports or block.type == "title" or before_signature
        ):
            result.append(gap)
        result.append(block)
        if block.type == "title":
            result.append(gap)
        previous = block.type
        first = False
    return result, previous


def _plan(layout, manual=None):
    addresses = _index(layout)
    remaining = MAX_SLOTS
    previous = None
    reports = []
    for number, report in enumerate(with_titles(layout)["reports"], 1):
        blocks = []
        for index, block in enumerate(report["blocks"], 1):
            kind = block["type"]
            try:
                lines, count = _lines(
                    block, report["author"], addresses, remaining, manual
                )
            except ChoiceError as exc:
                raise ChoiceError(
                    f"Рапорт №{number} · {LABELS[kind]} №{index} · {exc}"
                ) from exc
            remaining -= count
            blocks.append(Block(block["id"], kind, lines))
        arranged, previous = _with_spacing(blocks, previous)
        reports.append((report["id"], arranged))
    return reports


def validate_layout(layout):
    """Raise ChoiceError on invalid input, without changing the JSON supplied by the caller."""
    _plan(layout)


def report_choices(layout):
    """Validated, enabled fields with signature roles already resolved."""
    for _, blocks in _plan(layout):
        for block in blocks:
            for line in block.lines:
                for fragment in line.fragments:
                    if isinstance(fragment, Choice):
                        yield fragment


def _field_fragment(choice, slot, values, corrections):
    label = CATALOG[choice.field]["label"]
    try:
        value = render_field(choice, slot, values, False, "", corrections)
    except ChoiceError as exc:
        value, reason = "", str(exc)
    else:
        reason = f"Заповніть поле «{label}»."
    missing = not value.strip()
    return {
        "type": "field",
        "slot": slot,
        "choice": vars(choice),
        "tag": choice.tag,
        "correction_key": choice.correction_key,
        "label": label,
        "value": f"[{label}]" if missing else value,
        "missing": missing,
        "corrected": choice.correction_key in corrections,
    }, reason if missing else None


def preview_report(layout, values, *, corrections=None):
    """Resolve all occurrences, including missing ones, without creating a Word package."""
    validate_values(values)
    manual = set()
    plan = _plan(layout, manual)
    corrections = {**dict.fromkeys(manual, ""), **validate_corrections(corrections)}
    reports, errors = [], []
    slot_number = 0
    for number, (report_id, blocks) in enumerate(plan, 1):
        rendered = []
        block_number = 0
        for block in blocks:
            if block.id is not None:
                block_number += 1
            rows = []
            for index, line in enumerate(block.lines, 1):
                parts = []
                for fragment in line.fragments:
                    if isinstance(fragment, str):
                        parts.append(
                            {
                                "type": "text",
                                "value": fragment,
                                "missing": False,
                                "corrected": False,
                            }
                        )
                        continue
                    slot_number += 1
                    slot = f"{MAIN}#{slot_number}"
                    part, reason = _field_fragment(fragment, slot, values, corrections)
                    parts.append(part)
                    if reason:
                        errors.append(
                            {
                                "report_id": report_id,
                                "block_id": block.id,
                                "line": index,
                                "slot": slot,
                                "message": (
                                    f"Рапорт №{number} · {LABELS[block.type]} №{block_number} · "
                                    f"рядок {index} · {part['label']} · {reason}"
                                ),
                            }
                        )
                rows.append({"style": line.style, "fragments": parts})
            rendered.append({"id": block.id, "type": block.type, "lines": rows})
        reports.append({"id": report_id, "blocks": rendered})
    return {"reports": reports, "errors": errors}
