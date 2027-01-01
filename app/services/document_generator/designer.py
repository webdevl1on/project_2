"""Stateless DOCX configuration. Slot identifiers refer to one uploaded file only."""

from io import BytesIO

from lxml import etree as ET

from .catalog import Choice, ChoiceError, validate_corrections, validate_values
from .definition import (
    parse_choice,
    read_definition,
    render_field,
    runtime_prefix,
    validate_definition,
    write_definition,
)
from .ooxml import MAIN, InvalidTemplate, Package, W, can_convert_to_text, replace_text

MAX_SLOTS = 300


def _check_upload(package):
    # Web uploads have a narrower contract than trusted templates in the core.
    for name, content in package.parts.items():
        path = name.lower()
        if (
            path.startswith(("/", "word/embeddings/", "word/activex/"))
            or "\\" in path
            or ".." in path.split("/")
            or path.endswith(".bin")
        ):
            raise InvalidTemplate("Unsupported attachment")
        if path.endswith(".rels"):
            root = ET.fromstring(
                content,
                ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True),
            )
            if root.getroottree().docinfo.doctype or any(
                rel.get("TargetMode", "").lower() == "external" for rel in root
            ):
                raise InvalidTemplate("External relationships")


def _context(node):
    # Include neighboring runs of the same paragraph, including repeated controls.
    paragraph = next(node.iterancestors(W + "p"), None)
    if paragraph is None:

        def nearby(sibling):
            if sibling is None or sibling.tag != W + "p":
                return ""
            return "".join(text.text or "" for text in sibling.iter(W + "t"))

        left, right = nearby(node.getprevious()), nearby(node.getnext())
        return (left[-80:] + " " if left else "", " " + right[:80] if right else "")
    before, after = [], []
    side = before
    for item in paragraph.iter():
        if item is node:
            side = after
        elif (
            item.tag == W + "t"
            and next(item.iterancestors(W + "sdt"), None) is not node
        ):
            side.append(item.text or "")
    return "".join(before)[-80:], "".join(after)[:80]


class Designer:
    def __init__(self, template):
        self.template = template

    def _read(self):
        # Start every export from the original. Test values must never reach a later template.
        package = Package(self.template)
        _check_upload(package)
        slots = {}
        for control, node in package.controls(include_untagged=True):
            if len(slots) >= MAX_SLOTS:
                raise ChoiceError(f"У шаблоні понад {MAX_SLOTS} елементів керування.")
            slots[f"{control.part}#{control.position}"] = (control, node)

        return package, slots

    def inspect(self):
        return self.describe()["slots"]

    def describe(self):
        package, slots = self._read()
        definition = read_definition(package)
        rows = []
        for slot, (control, node) in slots.items():
            before, after = _context(node)
            choice = None
            warning = ""
            convertible = not control.supported and can_convert_to_text(node)
            if convertible:
                warning = "Після призначення поле стане елементом звичайного тексту в копії DOCX."
            elif not control.supported:
                warning = "Цей елемент Word не підтримує просту текстову підстановку."
            elif control.tag.startswith("dg1:"):
                try:
                    choice = vars(Choice.from_tag(control.tag))
                    definition["participants"].setdefault(choice["role"], "manual")
                except ChoiceError as exc:
                    warning = str(exc)
            elif control.tag.startswith("dg2:"):
                parts = control.tag.split(":")
                try:
                    binding = {
                        "parameter": parts[1],
                        "format": parts[2] if len(parts) == 3 else "",
                    }
                    parse_choice(binding, definition)
                    choice = binding
                except ChoiceError as exc:
                    warning = str(exc)
            elif control.tag:
                warning = "Наявний тег буде збережено, доки ви не призначите нове поле."
            location = (
                "Текст"
                if control.part == MAIN
                else (
                    "Верхній колонтитул"
                    if "/header" in control.part
                    else "Нижній колонтитул"
                )
            )
            rows.append(
                {
                    "id": slot,
                    "location": location,
                    "tag": control.tag[:100],
                    "supported": control.supported or convertible,
                    "choice": choice,
                    "warning": warning,
                    "before": before,
                    "after": after,
                    "text": "".join(t.text or "" for t in node.iter(W + "t"))[:80],
                }
            )
        return {"slots": rows, "definition": definition}

    def export(
        self,
        choices,
        values,
        *,
        demo,
        test,
        definition=None,
        separate=None,
        corrections=None,
    ):
        package, slots = self._read()
        if (
            not isinstance(choices, dict)
            or not choices
            or not choices.keys() <= slots.keys()
        ):
            raise ChoiceError(
                "Призначте хоча б одне поле та перевірте відповідність шаблону."
            )
        validate_values(values)
        corrections = validate_corrections(corrections)
        original = read_definition(package)
        configured = definition is not None
        definition = validate_definition(definition) if configured else original
        changed = set()
        for index, (slot, (control, node)) in enumerate(slots.items(), 1):
            if slot not in choices:
                if control.tag.startswith(("dg1:", "dg2:")) and control.supported:
                    raise ChoiceError(f"Поле №{index} потребує налаштування.")
                continue
            if not control.supported:
                if not can_convert_to_text(node):
                    raise ChoiceError(f"Поле №{index} не підтримується.")
                ET.SubElement(node.find(W + "sdtPr"), W + "text")
                changed.add(control.part)
            try:
                choice = parse_choice(choices[slot], definition)
                if (
                    configured
                    and isinstance(choice, Choice)
                    and choice.role not in definition["participants"]
                ):
                    raise ChoiceError("Відсутній учасник шаблону.")
                if test:
                    prefix = runtime_prefix(
                        choice, slot, definition, [] if separate is None else separate
                    )
                    value = render_field(
                        choice, slot, values, demo, prefix, corrections
                    )
                    if "\n" in value or "\r" in value:
                        node.find(W + "sdtPr/" + W + "text").set(W + "multiLine", "1")
                    replace_text(node, value)
            except ChoiceError as exc:
                raise ChoiceError(f"Поле №{index} · {exc}") from exc
            if control.tag != choice.tag:
                props = node.find(W + "sdtPr")
                tag = props.find(W + "tag")
                if tag is None:
                    tag = ET.Element(W + "tag")
                    props.insert(props.index(props.find(W + "text")), tag)
                tag.set(W + "val", choice.tag)
                changed.add(control.part)
            if test:
                changed.add(control.part)
        if configured and definition != original:
            write_definition(package, definition)
        return package.save(changed)


def example_template():
    """A small, editable example for users without their own Word template."""
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.size = Pt(14)
    for prefix, label, role, field, fmt, case in [
        ("Кому — ", "Посада адресата", "Адресат", "position", "full", "dative"),
        ("", "ПІБ адресата", "Адресат", "full_name", "sign", "dative"),
        ("Від — ", "Звання автора", "Автор", "rank", "full", "genitive"),
        ("", "ПІБ автора", "Автор", "full_name", "full", "genitive"),
        ("Текст — ", "Введіть текст", "Автор", "text", "plain", ""),
        ("Підпис — ", "Ім’я та прізвище", "Автор", "full_name", "sign", "nominative"),
        ("Дата — ", "Дата документа", "Автор", "date", "words", ""),
    ]:
        paragraph = doc.add_paragraph(prefix)
        node = ET.SubElement(paragraph._p, W + "sdt")
        props = ET.SubElement(node, W + "sdtPr")
        ET.SubElement(props, W + "tag").set(
            W + "val", Choice(role, field, fmt, case, "keep").tag
        )
        ET.SubElement(props, W + "text")
        run = ET.SubElement(ET.SubElement(node, W + "sdtContent"), W + "r")
        ET.SubElement(run, W + "t").text = label
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()
