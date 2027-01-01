from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree as ET

from app.services.document_generator import InvalidTemplate, inspect_template
from app.services.document_generator.catalog import CASES, CATALOG, Choice, ChoiceError
from app.services.document_generator.designer import Designer, example_template
from tests.test_document_generator import (
    control,
    elements,
    parts,
    save,
    template,
    texts,
)


def choice(**changes):
    return {
        "role": "Автор",
        "field": "position",
        "format": "full",
        "case": "dative",
        "register": "keep",
    } | changes


def test_entire_catalog_round_trips_and_renders():
    for field, metadata in CATALOG.items():
        for fmt, variant in metadata["formats"].items():
            for case in variant["cases"] or [""]:
                for register in variant["registers"]:
                    item = Choice("А" * 22, field, fmt, case, register)
                    assert len(item.tag) <= 64
                    assert Choice.from_tag(item.tag) == item
                    assert item.render("A", {}, True)


@pytest.mark.parametrize(
    "params",
    [
        {"format": "short"},
        {"field": "unit"},
        {"case": "unknown"},
        {"register": "eval"},
        {"role": "bad:tag"},
        {"role": " "},
        {"extra": True},
        {"field": []},
        {"field": "name", "format": "initial"},
        {"field": "full_name", "format": "sign", "register": "lower"},
    ],
)
def test_invalid_combinations(params):
    with pytest.raises(ChoiceError):
        Choice.parse(choice(**params))


def test_untagged_repeated_and_old_controls():
    original = template(None, None, "title|upper")
    assert len(inspect_template(original)) == 1
    designer = Designer(original)
    a, b, c = designer.inspect()
    assert c["tag"] == "title|upper" and c["warning"]
    mapping = {a["id"]: choice(), b["id"]: choice(case="genitive")}
    configured = designer.export(mapping, {}, demo=False, test=False)
    assert texts(configured) == texts(original)
    assert [entry["choice"] for entry in Designer(configured).inspect()] == [
        *mapping.values(),
        None,
    ]
    assert inspect_template(configured)[2].tag == "title|upper"
    mapping[b["id"]] = choice(format="short", case="")
    generated = Designer(configured).export(
        mapping, {"Автор:position:dative": "<слово> &"}, demo=True, test=True
    )
    assert texts(generated) == ["<слово> &", "ком. роти", "старий текст"]
    assert len(inspect_template(original)) == 1
    assert len(elements(generated, "b")) == 3
    before, after = parts(original), parts(configured)
    for name in before.keys() - {"word/document.xml"}:
        assert before[name] == after[name]


def test_context_location_and_independent_repeated_formats():
    doc = Document()
    paragraph = doc.add_paragraph("Від ")
    control(paragraph._p, None)
    paragraph.add_run(" до ")
    control(paragraph._p, None)
    control(doc.sections[0].header.paragraphs[0]._p, None)
    control(doc.sections[0].footer.paragraphs[0]._p, None)
    designer = Designer(save(doc))
    a, b, *others = designer.inspect()
    assert a["before"] == "Від " and a["after"].startswith(" до ")
    assert b["before"].endswith(" до ")
    assert {o["location"] for o in others} == {"Верхній колонтитул", "Нижній колонтитул"}
    assert len({o["id"] for o in [a, b, *others]}) == 4
    mapping = {a["id"]: choice(field="full_name", format="sign"), b["id"]: choice(field="surname")}
    assert texts(
        designer.export(mapping, {"Автор:surname:dative": "Тестовому"}, demo=True, test=True)
    ) == ["Іванові ТЕСТОВОМУ", "Тестовому"]


def test_demo_and_manual_sources_do_not_fall_back_when_missing():
    item = Choice("Адресат", "full_name", "initials", "genitive", "keep")
    assert item.render("A", {}, True) == "Коваля О. І."
    with pytest.raises(ChoiceError, match="Прізвище"):
        item.render("A", {"Адресат:surname:nominative": "Відоме"}, False)
    with pytest.raises(ChoiceError, match="Прізвище"):
        item.render("A", {"Адресат:surname:genitive": ""}, True)
    for case in CASES:
        assert Choice("Автор", "rank", "full", case, "upper").render("A", {}, True).isupper()
    assert (
        Choice("Автор", "date", "words", "", "keep").render(
            "A", {"Автор:date": "2024-02-29"}, False
        )
        == "29 лютого 2024 року"
    )
    with pytest.raises(ChoiceError, match="дату"):
        Choice("Автор", "date", "digits", "", "keep").render(
            "A", {"Автор:date": "2025-02-29"}, False
        )


def test_example_and_invalid_slot():
    data = example_template()
    designer = Designer(data)
    mapping = {row["id"]: row["choice"] for row in designer.inspect()}
    assert len(mapping) == 7
    assert parts(designer.export(mapping, {}, demo=False, test=False)) == parts(data)
    with pytest.raises(ChoiceError, match="№1"):
        designer.export(mapping, {}, demo=False, test=True)
    for invalid in [{}, {"wrong": choice()}, dict(list(mapping.items())[1:])]:
        with pytest.raises(ChoiceError):
            designer.export(invalid, {}, demo=True, test=True)
    generated = designer.export(mapping, {}, demo=True, test=True)
    assert texts(generated)[0] == "командирові першої роти"
    assert Document(BytesIO(generated)).paragraphs
    assert parts(designer.export(mapping, {}, demo=False, test=False)) == parts(data)


def test_rejects_unsupported_and_external_content():
    doc = Document()
    control(doc.add_paragraph()._p, None, "picture")
    designer = Designer(save(doc))
    (row,) = designer.inspect()
    assert not row["supported"]
    with pytest.raises(ChoiceError):
        designer.export({row["id"]: choice()}, {}, demo=True, test=False)
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, content in parts(template(None)).items():
            if name == "_rels/.rels":
                root = ET.fromstring(content)
                root[0].set("TargetMode", "External")
                content = ET.tostring(root)
            archive.writestr(name, content)
    with pytest.raises(InvalidTemplate):
        Designer(output.getvalue()).inspect()


def test_block_context_and_separate_role_values():
    doc = Document()
    doc.add_paragraph("Звертаюся до")
    node = control(doc._element.body, None, block=True)
    doc._element.body.insert(1, node)
    doc.add_paragraph("з проханням")
    (row,) = Designer(save(doc)).inspect()
    assert row["before"] == "Звертаюся до "
    assert row["after"] == " з проханням"
    author = Choice("Автор", "name", "full", "dative", "keep")
    receiver = Choice("Адресат", "name", "full", "dative", "keep")
    manual = {"Автор:name:dative": "Свідку"}
    assert author.render("1", manual, True) == "Свідку"
    assert receiver.render("2", manual, True) == "Олегові"


def test_corrections_replace_formatted_value_before_register_and_never_persist():
    choices = [
        Choice("Автор", "full_name", "initials", "dative", register)
        for register in ("keep", "first", "lower", "upper", "keep")
    ]
    choices += [
        Choice("Автор", "full_name", "initials", "genitive", "keep"),
        Choice("Автор", "full_name", "sign", "dative", "keep"),
        Choice("Адресат", "full_name", "initials", "dative", "keep"),
        Choice("Автор", "date", "hand", "", "keep"),
        Choice("Автор", "date", "digits", "", "keep"),
    ]
    d = Designer(template(*[None] * len(choices)))
    mapping = {row["id"]: vars(item) for row, item in zip(d.inspect(), choices, strict=True)}
    definition = {
        "participants": {"Автор": "staff", "Адресат": "staff"},
        "parameters": {},
    }
    source = {"Автор:date": "2026-12-31"}
    corrections = {
        choices[0].correction_key: "їЖак & <склад>",
        choices[-1].correction_key: "",
    }

    def export(test, changes=None):
        return d.export(
            mapping,
            source,
            demo=True,
            test=test,
            definition=definition,
            corrections=changes,
        )

    baseline = parts(export(False))
    filled = export(True, corrections)
    assert texts(filled) == [
        "їЖак & <склад>",
        "ЇЖак & <склад>",
        "їжак & <склад>",
        "ЇЖАК & <СКЛАД>",
        "їЖак & <склад>",
        "Петренка І. М.",
        "Іванові ПЕТРЕНКОВІ",
        "Ковалеві О. І.",
        "__.12.2026",
        "",
    ]
    assert parts(filled)["docProps/custom.xml"] == baseline["docProps/custom.xml"]
    assert parts(export(False, corrections)) == parts(export(False)) == baseline
    assert all("їЖак".encode() not in part for part in baseline.values())
    assert texts(export(True))[0] == "Петренкові І. М."
    assert source == {"Автор:date": "2026-12-31"}


def test_corrections_allow_unfilled_source_and_split_signature():
    d = Designer(template(None, None))
    item = Choice("Автор", "full_name", "sign", "nominative", "keep")
    mapping = {row["id"]: vars(item) for row in d.inspect()}
    signature = list(mapping)[1]
    spec = {
        "participants": {"Автор": "staff"},
        "parameters": {},
        "sections": {signature: "signature"},
    }
    corrections = {
        item.correction_key: "Довільний текст",
        "!" + item.correction_key: "",
    }
    result = d.export(
        mapping,
        {},
        demo=False,
        test=True,
        definition=spec,
        separate=["Автор"],
        corrections=corrections,
    )
    assert texts(result) == ["Довільний текст", ""]
    with pytest.raises(ChoiceError):
        d.export(mapping, {}, demo=False, test=True, definition=spec)


@pytest.mark.parametrize("invalid", [None, 42, "\x00", "\udfff", "я" * 4001])
def test_invalid_correction_never_falls_back(invalid):
    d = Designer(template(None))
    item = Choice("Автор", "tax_number", "plain", "", "keep")
    with pytest.raises(ChoiceError):
        d.export(
            {d.inspect()[0]["id"]: vars(item)},
            {},
            demo=True,
            test=True,
            corrections={item.correction_key: invalid},
        )
