"""Admin-only layout and directory writes. No personnel or dictionary writes."""

import re
import unicodedata
from contextlib import contextmanager
from copy import deepcopy

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.database.locking import locked_get
from app.database.transactions import service_transaction
from app.models import Rank, ReportLayout, ReportOfficial, SubjectAudit
from app.name_cases import CASES, NAME_PARTS
from app.repositories import report_repository as repo
from app.services import access, name_cases
from app.services.document_generator.blocks import DEFAULT_TITLE, default_fields, validate_layout
from app.services.document_generator.catalog import Choice, ChoiceError
from app.validators.name_cases import sex, word


class Conflict(ValueError):
    """HTTP 409, never include submitted data in the message."""


def admin(db):
    user = access.actor(db)
    if user.role != "admin":
        raise PermissionError("Потрібні права адміністратора.")
    return user.id


@contextmanager
def write(db):
    try:
        with service_transaction(db, immediate=True):
            yield admin(db)
    except (IntegrityError, StaleDataError):
        raise Conflict(
            "Конфлікт записів. Перевірте унікальність і оновіть сторінку."
        ) from None


def audit(db, actor, row, action, *, created=False):
    db.flush()
    db.add(
        SubjectAudit(
            actor_user_id=actor,
            object_type=row.__tablename__,
            object_id=row.id,
            category="reports",
            operation="create" if created else "edit",
            before={},
            after={"action": action},
        )
    )


def identifier(value):
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,9}", value):
        value = int(value)
    if type(value) is not int or not 1 <= value <= 2147483647:
        raise ValueError("Перевірте ідентифікатор або номер редакції.")
    return value


def reference(value):
    if (
        not isinstance(value, dict)
        or value.keys() != {"source", "id"}
        or value["source"] not in ("staff", "directory")
    ):
        raise ValueError("Виберіть джерело та запис.")
    return value["source"], identifier(value["id"])


def _text(value, limit):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
        or re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]", value)
    ):
        raise ValueError(f"Заповніть назву без керівних символів, до {limit} символів.")
    return unicodedata.normalize("NFC", value.strip())


def _existing(db, model, key, revision):
    row = locked_get(db, model, identifier(key))
    if row is None or row.revision != identifier(revision):
        raise Conflict("Запис змінився. Оновіть сторінку перед редагуванням.")
    return row


def starter_layout(office):
    source, key = reference(office)
    return {
        "version": 1,
        "reports": [
            {
                "id": "report-1",
                "author": "Автор",
                "blocks": [
                    {
                        "id": "address-1",
                        "type": "address",
                        "role": "Адресат",
                        "office": {"source": source, "id": key},
                        "fields": default_fields("address"),
                    },
                    {"id": "title-1", "type": "title", "text": DEFAULT_TITLE},
                    {
                        "id": "body-1",
                        "type": "body",
                        "single_person": True,
                        "role": "Автор",
                        "paragraphs": [[]],
                    },
                    {
                        "id": "signature-1",
                        "type": "signature",
                        "source": {"kind": "author"},
                        "fields": default_fields("signature"),
                    },
                    {"id": "approval-1", "type": "approval"},
                ],
            }
        ],
    }


def validate_body_roles(layout):
    """Check role references after the v1 structure and choices have been validated."""
    declared = {report["author"] for report in layout["reports"]}
    used = set()
    for report in layout["reports"]:
        for block in report["blocks"]:
            if block["type"] == "address":
                declared.add(block["role"])
            elif block["type"] == "signature" and block["source"]["kind"] == "person":
                declared.add(block["source"]["role"])
            elif block["type"] == "body":
                if block["single_person"]:
                    used.add(block["role"])
                else:
                    used.update(
                        item["role"]
                        for line in block["paragraphs"]
                        for item in line
                        if item["type"] == "field"
                    )
    for role in used - declared:
        if not re.fullmatch(r"Інша особа(?: (?:[2-9]|[1-9][0-9]+))?", role):
            raise ChoiceError("Невідома роль у тілі рапорту.")


def _validate(layout):
    validate_layout(layout)
    validate_body_roles(layout)
    for report in layout["reports"]:
        for block in report["blocks"]:
            if block["type"] == "address":
                reference(block["office"])


def layout_data(row):
    _validate(row.layout)
    return {
        "id": row.id,
        "name": row.name,
        "layout": deepcopy(row.layout),
        "revision": row.revision,
        "is_active": row.is_active,
    }


def read_layout(db, key):
    admin(db)
    row = db.get(ReportLayout, identifier(key))
    if not row:
        raise ValueError("Макет не знайдено.")
    return layout_data(row)


def save_layout(db, action, *, key=None, revision=None, name=None, layout=None):
    if action not in ("create", "copy", "update", "rename", "disable"):
        raise ValueError("Невідома дія з макетом.")
    with write(db) as actor:
        if action == "create":
            row = ReportLayout()
        else:
            row = _existing(db, ReportLayout, key, revision)
            if not row.is_active:
                raise Conflict("Макет уже вимкнено.")
        if action not in ("create", "update"):
            layout = row.layout
        _validate(layout)
        if action == "copy":
            row = ReportLayout()
        if action in ("create", "copy", "rename") or (
            action == "update" and name is not None
        ):
            row.name = _text(name, 160)
        if action in ("create", "copy", "update"):
            row.layout = deepcopy(layout)
        if action == "disable":
            row.is_active = False
        if row.id is not None:
            row.revision += 1
        row.updated_by = actor
        db.add(row)
        audit(db, actor, row, action, created=action in ("create", "copy"))
        return layout_data(row)


def _official_values(db, data):
    values = {
        "name_" + case: _text(data.get("name_" + case), 500)
        for case in ("nominative", "genitive", "dative")
    }
    active = data.get("is_active", True)
    if type(active) is not bool:
        raise ValueError("Перевірте стан посади.")
    values.update(
        is_active=active,
        manual_forms={},
        rank_id=None,
        sex=None,
        **dict.fromkeys(NAME_PARTS),
    )
    if not any(data.get(k) for k in (*NAME_PARTS, "rank_id", "sex")):
        return values
    values["rank_id"] = identifier(data.get("rank_id"))
    if db.get(Rank, values["rank_id"]) is None:
        raise ValueError("Оберіть звання з довідника.")
    values["sex"] = sex(data.get("sex"))
    for part in NAME_PARTS:
        values[part] = word(data.get(part), required=part != "patronymic")
        for case in CASES:
            if case == "nominative":
                continue
            key = f"{part}_{case}"
            form = word(data.get("manual_" + key), required=False)
            if form:
                if not values[part]:
                    raise ValueError("Спочатку заповніть називний відмінок.")
                values["manual_forms"][key] = form
    return values


def official_forms(db, row):
    if not row.name:
        return {}
    rank = db.get(Rank, row.rank_id)
    values = {"rank:" + case: getattr(rank, case) or "" for case in CASES}
    for part in NAME_PARTS:
        base = getattr(row, part)
        found = name_cases.lookup(db, part, base, row.sex)["forms"] if base else {}
        for case in CASES:
            values[part + ":" + case] = (
                (base or "")
                if case == "nominative"
                else row.manual_forms.get(part + "_" + case, found.get(case, ""))
            )
    return values


def save_official(db, data, *, key=None, revision=None):
    with write(db) as actor:
        row = (
            _existing(db, ReportOfficial, key, revision)
            if key is not None
            else ReportOfficial()
        )
        values = _official_values(db, data)
        if key is not None:
            if any(
                getattr(row, k) != values[k] for k in (*NAME_PARTS, "sex", "is_active")
            ):
                row.holder_version += 1
            row.revision += 1
        for k, v in values.items():
            setattr(row, k, v)
        row.updated_by = actor
        db.add(row)
        audit(db, actor, row, "save_official", created=key is None)
        return row.id


def directory_page(db, key=None):
    admin(db)
    selected = db.get(ReportOfficial, identifier(key)) if key is not None else None
    if key is not None and selected is None:
        raise ValueError("Посаду не знайдено.")
    ranks = repo.ranks(db)
    return {
        "officials": repo.officials(db),
        "ranks": ranks,
        "by_id": {r.rank_id: r.nominative for r in ranks},
        "selected": selected,
    }


def preview_official(db, data):
    admin(db)
    row = ReportOfficial(**_official_values(db, data))
    forms = official_forms(db, row)
    values = {"Адресат:" + k: v for k, v in forms.items()}
    values["Адресат:position:dative"] = row.name_dative
    lines = []
    for field in default_fields("address"):
        field.pop("enabled")
        try:
            lines.append(Choice(role="Адресат", **field).render("", values, False))
        except ChoiceError:
            lines.append("[Бракує давального відмінка ПІБ]")
        if not row.name:
            lines.append("Вакантна")
            break
    return {"lines": lines, "forms": forms, "vacant": not row.name}
