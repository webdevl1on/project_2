from io import BytesIO

import pytest
from docx import Document
from lxml import etree as ET

from app.services.document_generator.catalog import Choice, ChoiceError
from app.services.document_generator.definition import PATH, validate_definition
from app.services.document_generator.designer import Designer
from tests.test_document_generator import parts, template, texts


def definition(kind="date", required=True):
    return {
        "participants": {
            "Військовослужбовець": "staff",
            "Командир роти": "staff",
            "Командир частини": "directory",
        },
        "parameters": {
            "p1": {
                "label": "Параметр",
                "type": kind,
                "required": required,
                "options": ["Перший", "Другий"] if kind == "list" else [],
            }
        },
    }


def bind(designer, *choices):
    return {
        slot["id"]: choice
        for slot, choice in zip(designer.inspect(), choices, strict=True)
    }


def date_binding(fmt):
    return {"parameter": "p1", "format": fmt}


def test_reuse_participant_and_date_across_reports():
    source = template(*[None] * 6)
    designer = Designer(source)
    spec = definition()
    choices = bind(
        designer,
        vars(Choice("Командир роти", "rank", "full", "dative", "keep")),
        vars(Choice("Військовослужбовець", "rank", "full", "nominative", "keep")),
        date_binding("digits"),
        vars(Choice("Командир частини", "rank", "full", "dative", "keep")),
        vars(Choice("Командир роти", "rank", "full", "nominative", "first")),
        date_binding("words"),
    )
    values = {
        "Командир роти:rank:dative": "капітану",
        "Військовослужбовець:rank:nominative": "сержант",
        "Командир частини:rank:dative": "полковнику",
        "Командир роти:rank:nominative": "капітан",
        "@p1": "2028-02-29",
    }
    saved = designer.export(choices, values, demo=False, test=False, definition=spec)
    assert texts(saved) == texts(source)
    assert all("полковнику".encode() not in data for data in parts(saved).values())
    assert b"2028-02-29" not in parts(saved)[PATH]
    stream = BytesIO()
    Document(BytesIO(saved)).save(stream)
    opened = Designer(stream.getvalue())
    assert opened.describe()["definition"] == spec
    assert [s["choice"] for s in opened.inspect()] == list(choices.values())
    result = opened.export(choices, values, demo=False, test=True)
    assert texts(result) == [
        "капітану",
        "сержант",
        "29.02.2028",
        "полковнику",
        "Капітан",
        "29 лютого 2028 року",
    ]
    spec["participants"]["Командир роти"] = "manual"
    updated = opened.export(choices, {}, definition=spec, demo=False, test=False)
    assert Designer(updated).describe()["definition"] == spec
    assert (
        len(
            [
                r
                for r in ET.fromstring(parts(updated)["_rels/.rels"])
                if r.get("Target") == PATH
            ]
        )
        == 1
    )


@pytest.mark.parametrize(
    ("kind", "good", "bad"),
    [
        ("text", "А < Б", "А\nБ"),
        ("multiline", "А\nБ", ""),
        ("list", "Другий", "Третій"),
        ("integer", "0", "1.2"),
        ("date", "2028-02-29", "2026-02-29"),
    ],
)
def test_types_and_required(kind, good, bad):
    d = Designer(template(None, None))
    binding = date_binding("digits" if kind == "date" else "plain")
    choices = bind(d, binding, binding)
    spec = definition(kind)

    def render(value):
        return d.export(choices, {"@p1": value}, definition=spec, demo=False, test=True)

    result = render(good)
    expected = {"date": "29.02.2028", "multiline": "АБ"}.get(kind, good)
    assert texts(result) == [expected, expected]
    with pytest.raises(ChoiceError, match="№1"):
        render(bad)
    with pytest.raises(ChoiceError, match="Параметр"):
        render("")
    spec["parameters"]["p1"]["required"] = False
    assert texts(render("")) == ["", ""]


def test_bad_metadata_and_broken_references():
    bad = definition("list")
    bad["parameters"]["p1"]["options"] = ["A", "A"]
    with pytest.raises(ChoiceError):
        validate_definition(bad)
    bad = definition()
    bad["participants"]["Автор"] = "invalid"
    with pytest.raises(ChoiceError):
        validate_definition(bad)
    d = Designer(template(None))
    for binding in [
        date_binding("plain"),
        {"parameter": "p2", "format": "words"},
        vars(Choice("Хтось", "rank", "full", "genitive", "keep")),
    ]:
        with pytest.raises(ChoiceError):
            d.export(
                bind(d, binding), {}, definition=definition(), demo=True, test=False
            )


def test_simple_word_default_rich_text_converts_only_on_assignment():
    from app.services.document_generator import inspect_template
    from app.services.document_generator.ooxml import W
    from tests.test_document_generator import control, save

    doc = Document()
    for _ in range(2):
        node = control(doc.add_paragraph()._p, None)
        props = node.find(W + "sdtPr")
        props.remove(props.find(W + "text"))
    source = save(doc)
    d = Designer(source)
    first, second = d.inspect()
    assert first["supported"] and first["warning"]
    assert not inspect_template(source)
    result = d.export(
        {first["id"]: date_binding("digits")},
        {},
        definition=definition(),
        demo=False,
        test=False,
    )
    assert texts(result) == texts(source)
    assert inspect_template(result)[0].supported
    assert Designer(result).inspect()[1] == second


def test_signer_override_is_runtime_only():
    designer = Designer(template(None, None))
    role = "Командир роти"
    spec = definition()
    spec["offices"] = {role: {"target": 1, "candidates": [2, 3]}}
    choice = vars(Choice(role, "position", "full", "dative", "keep"))
    choices = bind(designer, choice, choice)
    address, signature = choices
    spec["sections"] = {address: "address", signature: "signature"}
    values = {
        role + ":position:dative": "Т.в.о. командира роти",
        "!" + role + ":position:dative": "Інший",
    }
    for separate, expected in [([], "Т.в.о. командира роти"), ([role], "Інший")]:
        result = designer.export(
            choices, values, demo=False, test=True, definition=spec, separate=separate
        )
        assert texts(result) == ["Т.в.о. командира роти", expected]
        assert Designer(result).describe()["definition"] == spec
    spec["offices"][role]["person"] = 123
    with pytest.raises(ChoiceError):
        validate_definition(spec)
