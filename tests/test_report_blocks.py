"""Only synthetic layouts and runtime values. Also runnable with pytest --noconftest."""

import json
from copy import deepcopy
from io import BytesIO

import pytest
from docx import Document
from docx.shared import Mm

from app.services.document_generator.blocks import preview_report, validate_layout
from app.services.document_generator.catalog import Choice, ChoiceError
from app.services.document_generator.designer import Designer
from app.services.document_generator.ooxml import MAIN, W
from app.services.document_generator.report_docx import build_template, export_report
from scripts.report_example import example
from tests.test_document_generator import elements, parts


def preview_lines(preview):
    return [
        "".join(part["value"] for part in row["fragments"])
        for report in preview["reports"]
        for block in report["blocks"]
        for row in block["lines"]
    ]


def word_lines(data):
    return [
        "".join(
            "\t" if node.tag == W + "tab" else node.text or ""
            for node in p.iter()
            if node.tag in (W + "t", W + "tab")
        )
        for p in elements(data, "p")
    ]


def single():
    layout, values = example()
    layout["reports"].pop()
    return layout, values, layout["reports"][0]["blocks"]


def test_two_reports_share_rendering_and_keep_structure():
    layout, values = example()
    original = deepcopy((layout, values))
    key = "Автор:full_name:sign:genitive"
    corrections = {key: "Тест & <зразок>"}
    preview = preview_report(layout, values, corrections=corrections)
    assert not preview["errors"]
    json.dumps(preview)
    assert [
        block["id"] for block in preview["reports"][0]["blocks"] if block["id"]
    ] == ["address-1", "title-1", "body-1", "approval-1", "signature-1"]
    result = export_report(layout, values, corrections=corrections)
    assert not result.errors
    lines = word_lines(result.docx)
    assert lines == preview_lines(preview)
    assert lines[:3] == ["Командиру першого взводу", "лейтенанту", "Олегу ПРИКЛАДОВОМУ"]
    assert lines[11:14] == [
        values["Автор:position:nominative"].capitalize(),
        "сержант\tІван ЗРАЗКОВИЙ",
        "__.12.2026",
    ]
    assert lines[-2] == "лейтенант\tОлег ПРИКЛАДОВИЙ"
    assert lines.count("РАПОРТ") == 2
    assert sum(corrections[key] in line for line in lines) == 2
    assert [i for i, line in enumerate(lines) if not line] == [
        3,
        4,
        6,
        7,
        9,
        10,
        14,
        15,
        19,
        20,
        22,
        23,
        25,
        26,
    ]
    assert not elements(result.docx, "br") and not elements(result.docx, "tbl")
    assert not elements(result.docx, "pageBreakBefore")
    assert len(Document(BytesIO(result.docx)).paragraphs) == len(lines)
    assert (layout, values) == original


def test_word_styles_page_and_signature_pagination():
    layout, values, _ = single()
    data = export_report(layout, values).docx
    (page,) = elements(data, "pgSz")
    (margins,) = elements(data, "pgMar")
    assert [int(page.get(W + key)) for key in ("w", "h")] == [
        Mm(210).twips,
        Mm(297).twips,
    ]
    for key, mm in {"left": 30, "right": 10, "top": 15, "bottom": 10}.items():
        assert int(margins.get(W + key)) == Mm(mm).twips

    styles = {
        s.get(W + "styleId"): s for s in elements(data, "style", "word/styles.xml")
    }
    for name in (
        "Address",
        "Gap",
        "Title",
        "Body",
        "Position",
        "RankName",
        "Rank",
        "Name",
        "Detail",
        "Date",
    ):
        style = styles["Report" + name]
        assert style.get(W + "type") == "paragraph"
        font = style.find(W + "rPr")
        assert all(
            font.find(W + "rFonts").get(W + key) == "Times New Roman"
            for key in ("ascii", "hAnsi", "cs", "eastAsia")
        )
        assert font.find(W + "lang").get(W + "val") == "uk-UA"
        assert font.find(W + "sz").get(W + "val") == ("32" if name == "Title" else "28")
        assert (font.find(W + "b").get(W + "val") != "0") == (
            name not in ("Body", "Date", "Gap")
        )
        fmt = style.find(W + "pPr")
        spacing = fmt.find(W + "spacing")
        assert [
            spacing.get(W + key) for key in ("line", "lineRule", "before", "after")
        ] == ["216", "auto", "0", "0"]
        align = {"Body": "both", "Title": "center", "Name": "right"}.get(name, "left")
        assert fmt.find(W + "jc").get(W + "val") == align
        if name in ("Position", "RankName", "Rank", "Name", "Detail", "Date"):
            assert fmt.find(W + "keepLines") is not None
    for name, key, mm in (
        ("Address", "left", 105),
        ("Body", "firstLine", 12.7),
        ("Position", "right", 95),
    ):
        indent = styles["Report" + name].find(".//" + W + "ind")
        assert int(indent.get(W + key)) == Mm(mm).twips
    tab = styles["ReportRankName"].find(".//" + W + "tab")
    assert tab.get(W + "val") == "right"
    assert int(tab.get(W + "pos")) == Mm(170).twips
    paragraphs = elements(data, "p")
    assert [p.find(".//" + W + "pStyle").get(W + "val") for p in paragraphs] == [
        "Report" + name
        for name in [
            "Address",
            "Address",
            "Address",
            "Gap",
            "Gap",
            "Title",
            "Gap",
            "Gap",
            "Body",
            "Gap",
            "Gap",
            "Position",
            "RankName",
            "Date",
        ]
    ]
    assert [p.find(".//" + W + "keepNext") is not None for p in paragraphs[-3:]] == [
        True,
        True,
        False,
    ]
    assert len(elements(data, "tab")) == 1
    assert not elements(data, "b")


def test_template_reopens_as_dg1_and_does_not_accumulate_values():
    layout, values, _ = single()
    template = build_template(layout)
    before = parts(template)
    designer = Designer(template)
    slots = designer.inspect()
    assert len(slots) == 8
    for node, slot in zip(elements(template), slots, strict=True):
        assert node.getparent().tag == W + "p"
        assert node.find(W + "sdtPr/" + W + "text") is not None
        assert slot["supported"] and Choice.parse(slot["choice"]).tag == slot["tag"]
        assert slot["text"].startswith("[")
    choices = {x["id"]: x["choice"] for x in slots}
    first = designer.export(choices, values, demo=False, test=True)
    second = designer.export(
        choices, {**values, "Автор:name:nominative": "Інше"}, demo=False, test=True
    )
    assert "Іван" in word_lines(first)[-2] and "Інше" in word_lines(second)[-2]
    assert parts(designer.template) == before
    assert {k for k, v in parts(first).items() if v != before[k]} == {MAIN}
    assert len(Document(BytesIO(template)).paragraphs) == 14


@pytest.mark.parametrize(
    "disabled,expected",
    [
        ([1], ["Іван ЗРАЗКОВИЙ"]),
        ([2], ["сержант"]),
        ([1, 2], []),
    ],
)
def test_disabled_fields_leave_no_tabs_or_extra_paragraphs(disabled, expected):
    layout, values, blocks = single()
    for i in disabled:
        blocks[-1]["fields"][i]["enabled"] = False
    blocks[0]["fields"][0]["enabled"] = False
    del values["Адресат:position:dative"]
    data = export_report(layout, values).docx
    assert not elements(data, "tab")
    assert word_lines(data)[0] == "лейтенанту"
    assert word_lines(data)[11:-1] == expected
    assert len(elements(data, "keepNext")) == 1 + len(expected)


def test_order_multiple_addresses_signers_and_no_body():
    layout, values = example()
    report, other = layout["reports"]
    address, body, approval, signer = report["blocks"]
    other_address, _, _, linked = other["blocks"]
    signer["source"] = {"kind": "person", "role": "Окремий"}
    signer["fields"] = [signer["fields"][-1]]
    values["Окремий:date"] = "2026-10-01"
    report["blocks"] = [other_address, approval, address, signer, linked]
    layout["reports"] = [report]
    lines = word_lines(export_report(layout, values).docx)
    assert lines[0] == "Командиру навчальної роти"
    assert lines[3] == "Командиру першого взводу"
    assert lines[6:12] == ["", "", "РАПОРТ", "", "", "__.10.2026"]
    assert lines[-2] == "лейтенант\tОлег ПРИКЛАДОВИЙ"
    body.update(single_person=False)
    del body["role"]
    field = body["paragraphs"][0][1]
    field.update(role="Автор")
    body["paragraphs"].append([{**field, "role": "Адресат", "case": "dative"}])
    body["paragraphs"].append(
        [
            {"type": "text", "text": "Телефон "},
            {**field, "field": "phones", "format": "plain", "case": ""},
        ]
    )
    values["Автор:phones"] = "000-00-00"
    report["blocks"][2:2] = [body, {**body, "id": "more"}]
    lines = word_lines(export_report(layout, values).docx)
    assert lines.count("РАПОРТ") == 1 and lines.index("РАПОРТ") == 5
    assert lines.count("Олегу ПРИКЛАДОВОМУ") == 3
    assert lines.count("Телефон 000-00-00") == 2
    assert preview_lines(preview_report(layout, values)) == lines


def test_missing_locations_corrections_and_no_partial_output():
    layout, values = example()
    del values["Автор:name:genitive"]
    values["Автор:date"] = "invalid-private-value"
    corrections = {"Адресат:rank:full:dative": "  "}
    preview = preview_report(layout, values, corrections=corrections)
    result = export_report(layout, values, corrections=corrections)
    assert result.docx is None and result.errors == preview["errors"]
    assert [e["block_id"] for e in result.errors] == [
        "address-1",
        "body-1",
        "signature-1",
        "body-2",
    ]
    assert "invalid-private-value" not in str(result.errors)
    assert all(
        "Рапорт №" in e["message"] and "рядок" in e["message"] for e in result.errors
    )
    rank = preview["reports"][0]["blocks"][0]["lines"][1]["fragments"][0]
    assert (
        rank["missing"] and rank["corrected"] and rank["value"] == "[Військове звання]"
    )
    assert "[ПІБ]" in preview_lines(preview)[8]
    corrections.update(
        {
            "Адресат:rank:full:dative": "МАЙОРУ",
            "Автор:date:hand:": "__.03.2026",
            "Автор:full_name:sign:genitive": "Виправлено",
        }
    )
    result = export_report(layout, values, corrections=corrections)
    assert not result.errors and word_lines(result.docx)[1] == "майору"
    with pytest.raises(ChoiceError):
        preview_report(layout, values, corrections={"bad": "x"})


def test_literal_only_and_empty_paragraph():
    layout, _, blocks = single()
    body = blocks[1]
    blocks[:] = [body]
    body["paragraphs"] = [[{"type": "text", "text": " A < B & C "}], []]
    data = export_report(layout, {}).docx
    assert word_lines(data) == ["", "", "РАПОРТ", "", "", " A < B & C ", ""]
    assert not elements(data)
    layout["reports"].append({"id": "empty", "author": "Автор", "blocks": []})
    assert word_lines(build_template(layout)) == word_lines(data) + [
        "",
        "",
        "РАПОРТ",
        "",
        "",
    ]


@pytest.mark.parametrize(
    "path,change,label",
    [
        ((), {"version": True}, "версія"),
        ((), {"reports": []}, "рапортів"),
        ((), {"extra": 1}, "параметрів"),
        (("reports", 0), {"id": "report-2"}, "повторюється"),
        (("reports", 0), {"blocks": {}}, "блоків"),
        (("reports", 0), {"author": None}, "учасника"),
        ((0,), {"id": "signature-2"}, "Підписант"),
        ((0,), {"id": "bad\n"}, "Адресат"),
        ((0,), {"type": []}, "Блок"),
        ((0,), {"person_id": 1}, "Адресат"),
        ((0,), {"role": "а\x00"}, "Адресат"),
        ((0, "office"), {"id": True}, "Адресат"),
        ((0, "office"), {"source": "other"}, "Адресат"),
        ((0, "fields", 0), {"enabled": 1}, "Адресат"),
        ((0, "fields", 0), {"format": "bad", "enabled": False}, "Адресат"),
        ((1,), {"single_person": 0}, "Тіло рапорту"),
        ((1,), {"paragraphs": [None]}, "Тіло рапорту"),
        ((1, "paragraphs", 0, 0), {"type": "html"}, "Тіло рапорту"),
        ((1, "paragraphs", 0, 0), {"text": "a\x0b"}, "Тіло рапорту"),
        ((1, "paragraphs", 0, 0), {"text": "a\t"}, "Тіло рапорту"),
        ((1, "paragraphs", 0, 1), {"role": "інша"}, "Тіло рапорту"),
        ((1, "paragraphs", 0, 1), {"case": "wrong"}, "Тіло рапорту"),
        ((1, "paragraphs", 0, 1), {"register": {}}, "Тіло рапорту"),
        (
            (1, "paragraphs", 0, 1),
            {"field": "text", "format": "plain", "case": ""},
            "Тіло рапорту",
        ),
        ((2,), {"fields": []}, "Погоджувачі"),
        (
            (3, "source"),
            {"kind": "person", "role": "Хтось", "person_id": 2},
            "Підписант",
        ),
        ((3, "source"), {"kind": "unknown"}, "Підписант"),
        (
            (3, "source"),
            {"kind": "address", "report_id": "missing", "block_id": "address-1"},
            "Підписант",
        ),
        (
            (3, "source"),
            {"kind": "address", "report_id": "report-2", "block_id": "address-1"},
            "Підписант",
        ),
        (
            (3, "source"),
            {"kind": "address", "report_id": "report-1", "block_id": "body-1"},
            "Підписант",
        ),
    ],
)
def test_strict_layout(path, change, label):
    layout, _ = example()
    item = (
        layout if not path or path[0] == "reports" else layout["reports"][0]["blocks"]
    )
    for part in path:
        item = item[part]
    item.update(change)
    with pytest.raises(ChoiceError, match=label):
        validate_layout(layout)


def test_inclusive_counts_and_lengths():
    layout, _, blocks = single()
    reports = layout["reports"]
    reports.extend({"id": f"r{i}", "author": "Автор", "blocks": []} for i in range(9))
    blocks.extend({"id": f"a{i}", "type": "approval"} for i in range(26))
    validate_layout(layout)
    reports.append({"id": "more", "author": "Автор", "blocks": []})
    with pytest.raises(ChoiceError, match="10"):
        validate_layout(layout)
    reports.pop()
    blocks.append({"id": "more", "type": "approval"})
    with pytest.raises(ChoiceError, match="30"):
        validate_layout(layout)
    blocks.pop()
    text, field, end = blocks[1]["paragraphs"][0]
    text["text"] = "ї" * 19999
    blocks[1]["paragraphs"] = [[text], [end]]
    validate_layout(layout)
    end["text"] += "!"
    with pytest.raises(ChoiceError, match="20000"):
        validate_layout(layout)
    blocks[1]["paragraphs"] = [[field] * 293]
    reports[-1]["blocks"] = [blocks.pop()]
    template = build_template(layout)
    assert len(elements(template)) == 300
    assert len(export_report(layout, {}).errors) == 300
    assert word_lines(template).count("РАПОРТ") == 10
    blocks[0]["fields"][0]["enabled"] = False
    blocks[1]["paragraphs"][0].append(field)
    with pytest.raises(ChoiceError, match="300"):
        validate_layout(layout)


def test_new_docx_metadata_is_anonymous_and_current():
    from datetime import UTC, datetime

    layout, values = example()
    start = datetime.now(UTC).replace(microsecond=0)
    for data in (build_template(layout), export_report(layout, values).docx):
        props = Document(BytesIO(data)).core_properties
        assert props.author == props.comments == props.last_modified_by == ""
        assert start <= props.created == props.modified <= datetime.now(UTC)


def test_custom_title_and_implicit_legacy_title_are_independent():
    layout, values = example()
    first, second = layout["reports"]
    # An explicit ID in one report must not collide with an implicit one in another.
    text = "Заява <А & Б>"
    first["blocks"].insert(1, {"id": "title-1", "type": "title", "text": text})
    original = deepcopy(layout)
    preview = preview_report(layout, values)
    titles = [
        block for report in preview["reports"] for block in report["blocks"]
        if block["type"] == "title"
    ]
    assert [block["id"] for block in titles] == ["title-1", "title-2"]
    docx = export_report(layout, values).docx
    assert word_lines(docx) == preview_lines(preview)
    doc = Document(BytesIO(docx))
    assert [p.text for p in doc.paragraphs if p.style.name == "ReportTitle"] == [
        text, "РАПОРТ"
    ]
    assert doc.styles["ReportTitle"].font.size.pt == 16
    assert doc.styles["ReportTitle"].paragraph_format.alignment.name == "CENTER"
    assert layout == original


@pytest.mark.parametrize("text", [None, "", "   ", "a\nb", "a\t", "a\x00", "а" * 201])
def test_invalid_title(text):
    layout, _, blocks = single()
    blocks.insert(1, {"id": "heading", "type": "title", "text": text})
    with pytest.raises(ChoiceError, match="Заголовок"):
        validate_layout(layout)


def test_one_title_and_thirty_legacy_blocks():
    layout, _, blocks = single()
    blocks.extend({"id": f"item{i}", "type": "approval"} for i in range(26))
    blocks.insert(1, {"id": "heading", "type": "title", "text": "А" * 200})
    validate_layout(layout)
    blocks.pop()
    blocks.append({"id": "second", "type": "title", "text": "Дублікат"})
    with pytest.raises(ChoiceError, match="лише один заголовок"):
        validate_layout(layout)
