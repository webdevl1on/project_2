"""Reusable template inputs. Definitions travel with the Word file, values do not."""

import json
import re
from dataclasses import dataclass

from lxml import etree as ET

from .catalog import Choice, ChoiceError, format_date, validate_values
from .ooxml import CONTENT_TYPES, _parse

SOURCES = {
    "manual": "Ручне введення",
    "staff": "Особовий склад",
    "directory": "Довідник адресатів",
}
TYPES = {
    "text": "Текст",
    "multiline": "Багаторядковий текст",
    "integer": "Ціле число",
    "date": "Дата",
    "list": "Список варіантів",
}
CP = "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
VT = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
PROP = "Project2.DocumentGenerator.1.2"
PATH = "docProps/custom.xml"
LIMIT = 32000


def validate_definition(data):
    if not isinstance(data, dict) or not {
        "participants",
        "parameters",
    } <= data.keys() <= {"participants", "parameters", "offices", "sections"}:
        raise ChoiceError("Некоректна структура шаблону.")
    people, params = data["participants"], data["parameters"]
    if (
        not isinstance(people, dict)
        or not isinstance(params, dict)
        or len(people) + len(params) > 300
    ):
        raise ChoiceError("Перевірте перелік учасників і параметрів (до 300 разом).")
    for name, source in people.items():
        Choice(name, "name", "full", "nominative", "keep")
        if not isinstance(source, str) or source not in SOURCES:
            raise ChoiceError("Невідоме джерело даних учасника.")
    offices = data.get("offices", {})
    sections = data.get("sections", {})
    if (
        not isinstance(sections, dict)
        or len(sections) > 300
        or any(
            not isinstance(slot, str)
            or not slot.isascii()
            or len(slot) > 100
            or part not in ("address", "body", "signature")
            for slot, part in sections.items()
        )
    ):
        raise ChoiceError("Перевірте частини рапорту.")
    if not isinstance(offices, dict):
        raise ChoiceError("Перевірте посади учасників.")
    for role, office in offices.items():
        if (
            people.get(role) != "staff"
            or not isinstance(office, dict)
            or office.keys() != {"target", "candidates"}
        ):
            raise ChoiceError("Перевірте штатну посаду учасника.")
        ids = office["candidates"]
        target = office["target"]
        if (
            not isinstance(ids, list)
            or len(ids) > 300
            or any(type(i) is not int or not 0 < i <= 2**53 - 1 for i in [target, *ids])
            or len(set(ids)) != len(ids)
            or target in ids
        ):
            raise ChoiceError("Перевірте перелік посад для ТВО.")
    names = set()
    for key, param in params.items():
        if (
            not re.fullmatch(r"p[a-z0-9]{1,32}", key)
            or not isinstance(param, dict)
            or set(param) != {"label", "type", "required", "options"}
        ):
            raise ChoiceError("Перевірте опис параметра.")
        label, kind, items = param["label"], param["type"], param["options"]
        if (
            not isinstance(kind, str)
            or kind not in TYPES
            or type(param["required"]) is not bool
        ):
            raise ChoiceError("Невідомий тип або ознака обов’язковості.")
        if (
            not isinstance(items, list)
            or len(items) > 100
            or bool(items) != (kind == "list")
        ):
            raise ChoiceError("Для списку потрібно від 1 до 100 варіантів.")
        validate_values(dict(enumerate([label, *items])))
        if any(
            not s.strip() or s != s.strip() or len(s) > 120 or len(s.splitlines()) != 1
            for s in [label, *items]
        ):
            raise ChoiceError("Укажіть назву й варіанти в один рядок, до 120 символів.")
        if label.casefold() in names or len(set(items)) != len(items):
            raise ChoiceError(
                "Назви параметрів та варіанти в списку мають бути унікальними."
            )
        names.add(label.casefold())
    if len(json.dumps(data, ensure_ascii=False).encode("utf-16-le")) > 2 * LIMIT:
        raise ChoiceError("Завеликий опис шаблону. Скоротіть назви або списки.")
    return data


def read_definition(package):
    if PATH in package.parts:
        root = _parse(package.parts[PATH], f"{{{CP}}}Properties")
        for prop in root:
            if prop.get("name") == PROP:
                raw = prop.findtext(f"{{{VT}}}lpwstr") or ""
                try:
                    if len(raw) > LIMIT:
                        raise ValueError()
                    data = json.loads(raw)
                except (ValueError, RecursionError):
                    raise ChoiceError("Пошкоджено налаштування DOCX.") from None
                return validate_definition(data)
    return {"participants": {}, "parameters": {}}


def write_definition(package, data):
    """Preserve other custom properties and register the part only once."""

    def save(path, root):
        package.parts[path] = ET.tostring(root, encoding="UTF-8", xml_declaration=True)

    if PATH in package.parts:
        root = _parse(package.parts[PATH], f"{{{CP}}}Properties")
    else:
        root = ET.Element(f"{{{CP}}}Properties", nsmap={None: CP, "vt": VT})
        rels = _parse(package.parts["_rels/.rels"], REL + "Relationships")
        ids = {r.get("Id") for r in rels}
        key = "rIdDG"
        while key in ids:
            key += "1"
        ET.SubElement(
            rels,
            REL + "Relationship",
            Id=key,
            Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties",
            Target=PATH,
        )
        save("_rels/.rels", rels)
        types = _parse(package.parts["[Content_Types].xml"], CONTENT_TYPES + "Types")
        ET.SubElement(
            types,
            CONTENT_TYPES + "Override",
            PartName="/" + PATH,
            ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml",
        )
        save("[Content_Types].xml", types)
    for prop in list(root):
        if prop.get("name") == PROP:
            root.remove(prop)
    ids = {p.get("pid") for p in root}
    pid = next(str(n) for n in range(2, len(ids) + 3) if str(n) not in ids)
    prop = ET.SubElement(
        root,
        f"{{{CP}}}property",
        name=PROP,
        pid=pid,
        fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}",
    )
    ET.SubElement(prop, f"{{{VT}}}lpwstr").text = json.dumps(data, ensure_ascii=False)
    save(PATH, root)


@dataclass(frozen=True)
class Parameter:
    parameter: str
    format: str
    spec: dict

    @property
    def tag(self):
        return f"dg2:{self.parameter}:{self.format}"

    def sources(self, slot):
        kind = self.spec["type"]
        example = {
            "text": "Приклад",
            "multiline": "Перший рядок\nДругий рядок",
            "date": "2026-03-12",
            "integer": "14",
        }.get(kind)
        yield {
            **self.spec,
            "part": kind,
            "key": "@" + self.parameter,
            "example": example or self.spec["options"][0],
        }

    def render(self, slot, values, demo):
        source = next(self.sources(slot))
        value = values.get(source["key"], source["example"] if demo else "")
        if not value.strip():
            if source["required"]:
                raise ChoiceError(f"Заповніть параметр «{source['label']}».")
            return ""
        kind = source["part"]
        if kind == "date":
            return format_date(value, self.format)
        if kind == "integer" and not re.fullmatch("-?[0-9]+", value):
            raise ChoiceError("Введіть ціле число.")
        if kind == "list" and value not in source["options"]:
            raise ChoiceError("Виберіть значення зі списку.")
        if kind == "text" and ("\r" in value or "\n" in value):
            raise ChoiceError("Введіть текст в один рядок.")
        return value


def parse_choice(data, definition):
    if isinstance(data, dict) and "parameter" in data:
        key = data["parameter"]
        if (
            set(data) != {"parameter", "format"}
            or not isinstance(key, str)
            or key not in definition["parameters"]
        ):
            raise ChoiceError("Параметр відсутній у шаблоні.")
        spec = definition["parameters"][key]
        if data["format"] not in (
            ("digits", "words") if spec["type"] == "date" else ("plain",)
        ):
            raise ChoiceError("Некоректний формат параметра.")
        return Parameter(key, data["format"], spec)
    return Choice.parse(data)


def runtime_prefix(choice, slot, definition, separate):
    """Split only signer inputs. Saved tags and participant identities stay unchanged."""
    if not isinstance(separate, list) or any(
        not isinstance(role, str) or role not in definition["participants"]
        for role in separate
    ):
        raise ChoiceError("Перевірте вибір підписанта.")
    if (
        isinstance(choice, Choice)
        and choice.role in separate
        and definition.get("sections", {}).get(slot) == "signature"
    ):
        return "!"
    return ""


def runtime_values(values, prefix):
    if not prefix:
        return values
    return {k[1:]: v for k, v in values.items() if k.startswith(prefix)}


def render_field(choice, slot, values, demo, prefix, corrections):
    """Use the same effective role and final value for preview and DOCX."""
    if isinstance(choice, Choice):
        return choice.render(
            slot,
            runtime_values(values, prefix),
            demo,
            correction=corrections.get(prefix + choice.correction_key),
        )
    return choice.render(slot, values, demo)
