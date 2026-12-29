"""Synthetic Word packages. Run independently with pytest --noconftest."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as ET

from app.services.document_generator import (
    Field,
    FieldRegistry,
    InvalidTemplate,
    generate_docx,
    inspect_template,
)

REGISTRY = FieldRegistry(
    [
        Field("title", "Назва", transforms=("upper", "trim")),
        Field("note", "Примітка"),
        Field("photo", "Фото", type="image"),
    ]
)


def child(parent, name, value=None):
    node = OxmlElement("w:" + name)
    if value is not None:
        node.set(qn("w:val"), value)
    parent.append(node)
    return node


def control(parent, tag, kind="text", *, block=False):
    sdt = child(parent, "sdt")
    props = child(sdt, "sdtPr")
    if tag is not None:
        child(props, "tag", tag)
    child(props, kind)
    content = child(sdt, "sdtContent")
    if block:
        content = child(content, "p")
        child(child(content, "pPr"), "jc", "center")
    run = child(content, "r")
    props = child(run, "rPr")
    child(props, "b")
    child(props, "color", "AA3355")
    child(run, "t").text = "старий"
    child(child(content, "r"), "t").text = " текст"
    return sdt


def save(doc):
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def template(*tags):
    doc = Document()
    for tag in tags:
        control(doc.add_paragraph()._p, tag)
    return save(doc)


def parts(data):
    with ZipFile(BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def elements(data, name="sdt", part="word/document.xml"):
    return list(ET.fromstring(parts(data)[part]).iter(qn("w:" + name)))


def texts(data, part="word/document.xml"):
    return ["".join(node.itertext()) for node in elements(data, part=part)]


def test_round_trip_preserves_formatting_and_untouched_content(tmp_path):
    doc = Document()
    doc.add_heading("Заголовок", 1)
    paragraph = doc.add_paragraph("До ")
    control(paragraph._p, "title")
    paragraph.add_run(" після").italic = True
    doc.add_table(1, 1).cell(0, 0).text = "Таблиця"
    doc.sections[0].header.paragraphs[0].text = "Верхній"
    doc.sections[0].footer.paragraphs[0].text = "Нижній"
    source = tmp_path / "template.docx"
    doc.save(source)
    before = source.read_bytes()
    value = '  <w:r/> & "ї" {{7*7}}  '
    result = generate_docx(source.read_bytes(), REGISTRY, {"title": value})
    assert not result.errors and result.document != before
    assert source.read_bytes() == before
    assert Document(BytesIO(result.document)).tables[0].cell(0, 0).text == "Таблиця"
    original, generated = parts(before), parts(result.document)
    main = "word/document.xml"
    old_root = ET.fromstring(original.pop(main))
    new_root = ET.fromstring(generated.pop(main))
    assert generated == original  # includes header, footer, styles and relationships
    assert texts(result.document) == [value]
    assert (
        elements(result.document, "sdt")[0].find(".//" + qn("w:t")).get(qn("xml:space"))
        == "preserve"
    )
    for root in (old_root, new_root):
        for text in root.findall(".//" + qn("w:sdtContent") + "//" + qn("w:t")):
            text.getparent().remove(text)
    assert ET.tostring(old_root) == ET.tostring(new_root)


def test_repeats_across_parts_and_manual_priority():
    doc = Document()
    control(doc.add_paragraph()._p, "title")
    control(doc.add_paragraph()._p, "title|upper")
    control(doc.sections[0].header.paragraphs[0]._p, "title|trim")
    control(doc.sections[0].footer.paragraphs[0]._p, "note")
    data = save(doc)
    controls = inspect_template(data)
    assert [c.tag for c in controls[:2]] == ["title", "title|upper"]
    assert all(c.supported for c in controls)
    result = generate_docx(
        data, REGISTRY, {"title": "авто", "note": "текст"}, manual={"title": " їжак "}
    )
    assert texts(result.document) == [" їжак ", " ЇЖАК "]
    assert texts(result.document, "word/header1.xml") == ["їжак"]
    assert texts(result.document, "word/footer1.xml") == ["текст"]


def test_handler_only_receives_unresolved_registered_codes_once():
    calls = []

    class Handler:
        def resolve(self, codes):
            calls.append(codes)
            return {"note": "X", "title": "ignored"}

    result = generate_docx(
        template("title", "note", "note"), REGISTRY, Handler(), manual={"title": ""}
    )
    assert calls == [frozenset({"note"})]
    assert texts(result.document) == ["", "X", "X"]


def test_block_placeholder_tabs_and_breaks():
    doc = Document()
    sdt = control(doc._element.body, "title", block=True)
    doc._element.body.insert(0, sdt)
    child(sdt.find(qn("w:sdtPr")), "showingPlcHdr")
    sdt.find(".//" + qn("w:text")).set(qn("w:multiLine"), "1")
    child(sdt.find(".//" + qn("w:rPr")), "rStyle", "PlaceholderText")
    result = generate_docx(save(doc), REGISTRY, {"title": "A\r\nБ\tВ"})
    assert not elements(result.document, "showingPlcHdr")
    assert not elements(result.document, "rStyle")
    assert elements(result.document, "jc")[0].get(qn("w:val")) == "center"
    assert len(elements(result.document, "br")) == len(elements(result.document, "tab")) == 1
    assert texts(result.document) == ["AБВ"]


def test_errors_include_occurrences_and_no_partial_document():
    data = template("title", "note", "missing", "title|lower", "photo", "note", "title|eval()")
    result = generate_docx(data, REGISTRY, {"title": "X", "missing": "Y"})
    assert result.document is None
    assert [(e.code, e.control.position) for e in result.errors] == [
        ("missing_value", 2),
        ("unknown_field", 3),
        ("unsupported_transform", 4),
        ("unsupported_type", 5),
        ("missing_value", 6),
        ("unsupported_transform", 7),
    ]
    assert result.errors[1].control.tag == "missing"
    assert result.errors[1].control.part == "word/document.xml"


@pytest.mark.parametrize("value", [None, 0, "a\x00b", "\ud800"])
def test_invalid_override_never_falls_back(value):
    result = generate_docx(template("title"), REGISTRY, {"title": "auto"}, manual={"title": value})
    assert result.document is None
    assert result.errors[0].code == "invalid_value"


def test_untagged_ignored_empty_tag_unknown_empty_control_fillable():
    doc = Document()
    control(doc.add_paragraph()._p, None)
    sdt = control(doc.add_paragraph()._p, "title")
    sdt.find(qn("w:sdtContent")).clear()
    assert texts(generate_docx(save(doc), REGISTRY, {"title": "Y"}).document) == [
        "старий текст",
        "Y",
    ]
    assert generate_docx(template(""), REGISTRY).errors[0].code == "unknown_field"
    data = template(None)
    assert parts(generate_docx(data, REGISTRY).document) == parts(data)


def test_complex_controls_are_never_flattened():
    doc = Document()
    control(doc.add_paragraph()._p, "title", "picture")
    bound = control(doc.add_paragraph()._p, "title")
    child(bound.find(qn("w:sdtPr")), "dataBinding")
    outer = control(doc.add_paragraph()._p, "title")
    control(outer.find(qn("w:sdtContent")), "note")
    mixed = control(doc.add_paragraph()._p, "title")
    child(mixed.find(".//" + qn("w:r")), "drawing")
    data = save(doc)
    assert not any(c.supported for c in inspect_template(data))
    result = generate_docx(data, REGISTRY, {"title": "X", "note": "Y"})
    assert result.document is None
    assert [e.code for e in result.errors] == ["unsupported_control"] * 5


def test_invalid_registry():
    for fields in (
        [Field("a", "A"), Field("a", "B")],
        [Field("a|b", "A")],
        [Field("a", "A", transforms=("eval",))],
    ):
        with pytest.raises(ValueError):
            FieldRegistry(fields)


def test_invalid_archive_and_dtd_rejected():
    with pytest.raises(InvalidTemplate):
        inspect_template(b"not a DOCX")
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, data in parts(template("title")).items():
            if name == "word/document.xml":
                data = b'<!DOCTYPE document [<!ENTITY x "test">]>' + data.split(b"?>", 1)[1]
            archive.writestr(name, data)
    with pytest.raises(InvalidTemplate):
        generate_docx(output.getvalue(), REGISTRY)


def test_empty_block_uses_declared_run_properties():
    doc = Document()
    sdt = control(doc._element.body, "title", block=True)
    doc._element.body.insert(0, sdt)
    sdt.find(qn("w:sdtContent")).clear()
    props = sdt.find(qn("w:sdtPr"))
    child(child(props, "rPr"), "i")
    result = generate_docx(save(doc), REGISTRY, {"title": "Текст"})
    content = elements(result.document, "sdtContent")[0]
    assert content[0].tag == qn("w:p")
    assert content.find(".//" + qn("w:rPr") + "/" + qn("w:i")) is not None


def test_does_not_remove_page_breaks():
    doc = Document()
    sdt = control(doc.add_paragraph()._p, "title")
    child(sdt.find(".//" + qn("w:r")), "br").set(qn("w:type"), "page")
    result = generate_docx(save(doc), REGISTRY, {"title": "Текст"})
    assert result.document is None
    assert result.errors[0].code == "unsupported_control"


def test_transform_is_explicit_and_template_syntax_is_literal():
    registry = FieldRegistry([Field("value", "Значення", transforms=("lower",))])
    text = "ДАНІ {{1+1}} <w:br/>"
    result = generate_docx(template("value|lower", "value"), registry, {"value": text})
    assert texts(result.document) == [text.lower(), text]
    assert not elements(result.document, "br")


def test_template_size_limit(monkeypatch):
    from app.services.document_generator import ooxml

    data = template("title")
    monkeypatch.setattr(ooxml, "MAX_SIZE", len(data) + 1)
    with pytest.raises(InvalidTemplate, match="limits"):
        inspect_template(data)


def test_declared_style_replaces_placeholder_and_manual_only_skips_handler():
    class NoCalls:
        def resolve(self, codes):
            pytest.fail("nothing left to resolve")

    doc = Document()
    sdt = control(doc.add_paragraph()._p, "title")
    props = sdt.find(qn("w:sdtPr"))
    child(child(props, "rPr"), "i")
    child(props, "showingPlcHdr")
    run_props = sdt.find(".//" + qn("w:r") + "/" + qn("w:rPr"))
    run_props.clear()
    child(run_props, "rStyle", "PlaceholderText")
    result = generate_docx(save(doc), REGISTRY, NoCalls(), manual={"title": "Введено"})
    assert texts(result.document) == ["Введено"]
    assert elements(result.document, "r")[0].find(".//" + qn("w:i")) is not None
    assert not elements(result.document, "rStyle")


def test_unsupported_tag_never_reaches_report_handler():
    calls = []

    class Handler:
        def resolve(self, codes):
            calls.append(codes)
            return {}

    result = generate_docx(
        template("title|unknown", "note", "photo", "unregistered"), REGISTRY, Handler()
    )
    assert calls == [frozenset({"note"})]
    assert [e.code for e in result.errors] == [
        "unsupported_transform",
        "missing_value",
        "unsupported_type",
        "unknown_field",
    ]
