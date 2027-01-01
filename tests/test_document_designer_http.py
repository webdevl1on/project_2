import json

from app.services.document_generator.designer import Designer
from tests import test_application_security as security
from tests.test_document_generator import texts

secure = security.secure
URL = "/admin/document-designer"


def test_designer_requires_admin_and_csrf(secure):
    client = secure[0]
    assert client.get(URL).status_code == 401
    token = security.login(client, "viewer")
    assert client.get(URL).status_code == 403
    assert (
        client.post(URL + "/inspect", headers={"X-CSRF-Token": token}).status_code
        == 403
    )


def test_designer_end_to_end(secure):
    client = secure[0]
    token = security.login(client, "admin")
    assert client.post(URL + "/inspect").status_code == 403
    assert "Конструктор полів DOCX" in client.get(URL).text
    headers = {"X-CSRF-Token": token}
    example = client.get(URL + "/example")
    assert example.status_code == 200 and "no-store" in example.headers["Cache-Control"]
    files = {"file": ("test.docx", example.content)}
    response = client.post(URL + "/inspect", files=files, headers=headers)
    assert response.status_code == 200
    slots = response.json()["slots"]
    choices = {row["id"]: row["choice"] for row in slots}
    slot = slots[0]["id"]
    choices[slot]["case"] = "genitive"
    data = {
        "slot": slot,
        "choice": choices[slot],
        "demo": True,
        "values": {"Адресат:position:genitive": "Ручна форма"},
    }
    preview = client.post(URL + "/preview", json=data, headers=headers)
    assert preview.json()["value"] == "Ручна форма"
    settings = {"demo": True, "choices": choices, "values": data["values"]}
    for action in ["template", "test"]:
        download = client.post(
            URL + "/" + action,
            headers=headers,
            files=files,
            data={"settings": json.dumps(settings)},
        )
        assert download.status_code == 200
        assert "attachment" in download.headers["Content-Disposition"]
        assert Designer(download.content).inspect()[0]["choice"] == choices[slot]
        assert ("Ручна форма" in texts(download.content)) == (action == "test")
    choices[slot]["format"] = "short"
    assert client.post(URL + "/preview", json=data, headers=headers).status_code == 422
    assert (
        client.post(
            URL + "/test",
            headers=headers,
            files=files,
            data={"settings": json.dumps(settings)},
        ).status_code
        == 422
    )
    assert (
        client.post(
            URL + "/inspect", headers=headers, files={"file": ("invalid.docx", b"bad")}
        ).status_code
        == 422
    )


def test_shared_inputs_and_validation(secure):
    client = secure[0]
    headers = {"X-CSRF-Token": security.login(client, "admin")}
    spec = {
        "participants": {"Автор": "staff"},
        "parameters": {
            "p1": {"type": "date", "label": "Дата", "options": [], "required": True}
        },
    }
    choices = {
        "a": {"parameter": "p1", "format": "digits"},
        "b": {"parameter": "p1", "format": "words"},
    }
    payload = {"definition": spec, "choices": choices, "demo": False}
    response = client.post(URL + "/inputs", json=payload, headers=headers)
    assert response.status_code == 200
    assert [item["key"] for item in response.json()] == ["@p1"]
    assert client.post(URL + "/inputs", json=payload).status_code == 403
    spec["participants"]["Автор"] = "unknown"
    assert (
        client.post(URL + "/inputs", json=payload, headers=headers).status_code == 422
    )


def test_staff_lookup_requires_admin_and_csrf(secure):
    client = secure[0]
    url = URL + "/staff"
    token = security.login(client, "viewer")
    assert client.post(url, json={}, headers={"X-CSRF-Token": token}).status_code == 403


def test_staff_lookup_is_private(secure):
    client = secure[0]
    url = URL + "/staff"
    headers = {"X-CSRF-Token": security.login(client, "admin")}
    assert client.post(url, json={}).status_code == 403
    response = client.post(url, json={"positions_only": True}, headers=headers)
    assert (
        response.status_code == 200 and "no-store" in response.headers["Cache-Control"]
    )
    assert client.post(url, json={"target": 99999}, headers=headers).status_code == 422


def test_preview_and_export_share_corrections_and_cache_policy(secure):
    client = secure[0]
    headers = {"X-CSRF-Token": security.login(client, "admin")}
    example = client.get(URL + "/example").content
    choices = {row["id"]: row["choice"] for row in Designer(example).inspect()}
    slot = next(iter(choices))
    choices[slot]["register"] = "upper"
    corrections = {"Адресат:position:full:dative": "Разове"}
    payload = {
        "slot": slot,
        "choice": choices[slot],
        "values": {},
        "demo": False,
        "corrections": corrections,
    }
    preview = client.post(URL + "/preview", json=payload, headers=headers)
    assert preview.headers["cache-control"] == "private, no-store"
    assert preview.json()["value"] == "РАЗОВЕ"
    for action in ["test", "template"]:
        response = client.post(
            URL + "/" + action,
            headers=headers,
            files={"file": ("test.docx", example)},
            data={
                "settings": json.dumps({**payload, "demo": True, "choices": choices})
            },
        )
        assert response.status_code == 200
        assert (texts(response.content)[0] == "РАЗОВЕ") == (action == "test")
    corrections["Адресат:position:full:dative"] = ""
    assert (
        client.post(URL + "/preview", json=payload, headers=headers).json()["value"]
        == ""
    )
    for bad in [{"wrong": "private"}, {"Автор:date:digits:": "private\0"}]:
        response = client.post(
            URL + "/preview", json={**payload, "corrections": bad}, headers=headers
        )
        assert response.status_code == 422 and "private" not in response.text
