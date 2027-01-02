"""Report drafts use synthetic ACL fixtures and never save a completed report."""

from copy import deepcopy
from io import BytesIO

import pytest
from docx import Document
from sqlalchemy import select

from app.models import ReportActing, ReportLayout
from app.services.report_storage import starter_layout
from tests import test_access_http as security

acl_store = security.acl_store
web = security.web
ROOT = "/admin/reports"


@pytest.mark.parametrize("role", ["master", "user"])
def test_screen_is_admin_only(web, role):
    client, _, _, _ = web
    headers = security.sign_in(client, role)
    for path in ("/1/create", "/1/edit"):
        assert client.get(ROOT + path).status_code == 403
    for action in ("/search", "/preview", "/word"):
        assert client.post(ROOT + action, json={}, headers=headers).status_code == 403


def test_draft_and_word_are_read_only_even_after_local_replacement(web):
    client, db, ids, _ = web
    for path in ("/1/create", "/1/edit"):
        assert (
            client.get(
                ROOT + path, headers={"Accept": "text/html"}, follow_redirects=False
            ).status_code
            == 303
        )
    headers = security.sign_in(client, "admin")

    def post(path, **body):
        response = client.post(ROOT + path, json=body, headers=headers)
        assert response.headers["cache-control"] == "private, no-store"
        return response

    for path in ("/search", "/preview", "/word"):
        assert client.post(ROOT + path, json={}).status_code == 403

    office = {"source": "staff", "id": ids["positions"][0]}
    layout = starter_layout(office)
    address, title, body, signature, _ = layout["reports"][0]["blocks"]
    address["candidates"] = [ids["positions"][1]]
    address["fields"] = [dict(signature["fields"][2], manual=True)]
    body["paragraphs"] = [
        [
            {"type": "text", "text": "<b>Тест</b>  — "},
            {
                "type": "field",
                "field": "tax_number",
                "format": "plain",
                "case": "",
                "register": "keep",
            },
        ]
    ]
    signature["fields"] = signature["fields"][2:]
    second = {
        "id": "second",
        "author": "Автор",
        "blocks": [
            {
                **signature,
                "id": "other",
                "source": {
                    "kind": "address",
                    "report_id": "report-1",
                    "block_id": address["id"],
                },
            }
        ],
    }
    layout["reports"].append(second)
    saved = post("/layouts", name="Пробний", layout=layout).json()
    key = saved["id"]
    create = client.get(f"{ROOT}/{key}/create")
    edit = client.get(f"{ROOT}/{key}/edit")
    for response in (create, edit):
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "private, no-store"
        )
        assert "<b>Тест</b>" not in response.text
    assert "Зберегти Word" in create.text and "Зберегти макет" not in create.text
    assert "Зберегти макет" in edit.text and "Зберегти Word" not in edit.text

    found = post(
        "/search", query="підлег", office=office, candidates=address["candidates"]
    ).json()
    assert (
        found["recommended"][0]["id"] == found["matches"][0]["id"] == ids["people"][1]
    )
    draft = {
        "layout": layout,
        "people": {"Автор": ids["people"][0]},
        "date": "12.03.2027",
    }
    title["text"] = "Заява про відпустку"
    missing = post("/word", **draft).json()["errors"]
    assert missing[0]["block_id"] == address["id"]
    draft["corrections"] = {"Адресат:full_name:sign:nominative": "Вручну"}
    draft["overrides"] = {address["id"]: {"source": "staff", "id": ids["people"][1]}}
    preview = post("/preview", **draft).json()
    assert not preview["errors"] and preview["addresses"][address["id"]]["acting"]
    assert db.scalar(select(ReportActing)) is None
    # A different case for the address keeps the inherited signature automatic.
    address["fields"][0]["case"] = "dative"
    draft["corrections"] = {"Адресат:full_name:sign:dative": "Вручну"}
    response = post("/word", **draft)
    assert (
        response.headers["content-disposition"] == 'attachment; filename="report.docx"'
    )
    doc = Document(BytesIO(response.content))
    assert [p.text for p in doc.paragraphs if p.style.name == "ReportTitle"] == [
        "Заява про відпустку", "РАПОРТ"
    ]
    text = " ".join(doc.element.itertext())
    assert "ПІДЛЕГЛИЙ" in text and "Вручну" in text and "__.03.2027" in text
    assert "<b>Тест</b>" in text and "0000000001" in text
    assert db.scalar(select(ReportActing)) is None
    dated = deepcopy(draft)
    dated["layout"]["reports"][0]["blocks"][3]["fields"][-1]["manual"] = True
    dated["corrections"]["Автор:date:hand:"] = "11.10.2026"
    assert "__.10.2026" in post("/preview", **dated).text
    dated["corrections"]["Автор:date:hand:"] = "31.02.2026"
    assert post("/word", **dated).status_code == 422
    assert (
        post(
            "/preview", layout=layout, corrections={"Інший:date:hand:": "01.01.2026"}
        ).status_code
        == 422
    )
    active = post(
        "/acting", office=office, performer=draft["overrides"][address["id"]]
    ).json()["id"]
    draft["overrides"] = {address["id"]: "standard"}
    assert not post("/preview", **draft).json()["addresses"][address["id"]]["acting"]
    assert db.get(ReportActing, active).ended_at is None
    demo = post("/preview", layout=layout, example=True).json()
    assert not demo["addresses"][address["id"]]["acting"]
    assert "ПІДЛЕГЛИЙ" not in str(demo) and "Тест КОМАНДИР" not in str(demo)
    assert post("/word", layout=layout, example=True).status_code == 422
    assert post("/preview", layout=layout, people={"Невідомий": 1}).status_code == 422
    assert post("/preview", layout=layout, date="2027-12-15").status_code == 422
    db.expire_all()
    row = db.get(ReportLayout, key)
    assert row.layout == saved["layout"] and row.revision == 1
    update = f"/layouts/{key}/update"
    assert post(update, revision=1, layout=layout).status_code == 200
    assert post(update, revision=1, layout=saved["layout"]).status_code == 409
    assert client.get(f"{ROOT}/layouts/{key}").json()["layout"] == layout
    for bad in (
        {"candidates": [True]},
        {"candidates": [office["id"]]},
        {"fields": [{**address["fields"][0], "manual": "data"}]},
    ):
        broken = deepcopy(layout)
        broken["reports"][0]["blocks"][0].update(bad)
        assert post("/preview", layout=broken).status_code == 422


def test_body_fields_are_scoped_to_the_draft_and_match_word(web):
    from tests.test_report_blocks import preview_lines, word_lines

    client, db, ids, _ = web
    headers = security.sign_in(client, "admin")

    def post(path, **data):
        response = client.post(ROOT + path, json=data, headers=headers)
        assert response.headers["cache-control"] == "private, no-store"
        return response

    layout = starter_layout({"source": "staff", "id": ids["positions"][0]})
    report = layout["reports"][0]
    field = {
        "type": "field",
        "role": "Автор",
        "field": "name",
        "format": "full",
        "case": "nominative",
        "register": "keep",
    }
    literal = "  <i>Київ</i>  — «п’ять»  "
    report["blocks"] = [
        {
            "type": "body",
            "id": "body",
            "single_person": False,
            "paragraphs": [
                [
                    {"type": "text", "text": literal},
                    field,
                    dict(field, register="upper"),
                ],
                [],
                [dict(field, role="Інша особа")],
            ],
        }
    ]
    saved = post("/layouts", name="Двоє", layout=layout).json()
    key = "Автор:name:full:nominative"
    data = {
        "layout": layout,
        "people": {"Автор": ids["people"][0], "Інша особа": ids["people"][1]},
    }
    initial = post("/preview", **data).json()
    assert initial["originals"][key]
    data["corrections"] = {key: "Виправлено"}
    result = post("/preview", **data).json()
    assert result["originals"] == initial["originals"]
    lines = preview_lines(result)
    assert literal + "ВиправленоВИПРАВЛЕНО" in lines
    assert lines[-1] == preview_lines(initial)[-1]
    assert lines == word_lines(post("/word", **data).content)
    for invalid in ({"role": "Невідома"}, {"field": "markup"}, {"person_id": 1}):
        broken = deepcopy(layout)
        broken["reports"][0]["blocks"][0]["paragraphs"][0][1].update(invalid)
        for path in ("/preview", "/word", f"/layouts/{saved['id']}/update"):
            assert post(path, layout=broken, revision=1).status_code == 422
    db.expire_all()
    row = db.get(ReportLayout, saved["id"])
    assert row.revision == 1 and row.layout == layout


def test_legacy_title_is_editable_without_changing_the_saved_layout(acl_store):
    from app.services.report_screen import screen
    from app.services.report_storage import read_layout, save_layout

    db, ids, _ = acl_store
    layout = starter_layout({"source": "staff", "id": ids["positions"][0]})
    blocks = layout["reports"][0]["blocks"]
    blocks.pop(1)
    blocks.pop()
    blocks[0]["id"] = "title-1"
    key = save_layout(db, "create", name="Старий макет", layout=layout)["id"]
    for editing in (True, False):
        draft = screen(db, key, editing)["layout"]
        title = draft["reports"][0]["blocks"][1]
        assert title == {"id": "title-2", "type": "title", "text": "РАПОРТ"}
        title["text"] = "Клопотання"
        assert read_layout(db, key)["layout"] == layout
    save_layout(db, "update", key=key, revision=1, layout=draft)
    assert screen(db, key, False)["layout"] == draft
