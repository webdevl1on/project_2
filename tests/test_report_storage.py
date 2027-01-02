"""Synthetic settings, real authorization and staff selections."""

from copy import deepcopy
from datetime import date

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.models import (
    PersonAssignment,
    Position,
    Rank,
    ReportActing,
    ReportLayout,
    ReportOfficial,
    SubjectAudit,
)
from app.models.name_cases import NameDictionary
from app.models.reference_data.ranks import ReferenceRanks
from app.name_cases import CASES
from app.services import report_storage as storage
from app.services.backups.emergency import TABLES, columns
from app.services.document_generator.report_docx import export_report
from app.services.name_cases import dictionary_values
from app.services.report_addresses import Addresses, end_acting, set_acting
from tests import test_access_http as security
from tests.test_access_http import sign_in

acl_store = security.acl_store
web = security.web

URL = "/admin/reports"


def ref(key, source="staff"):
    return {"source": source, "id": key}


def official_data(db):
    rank = Rank(**ReferenceRanks.RANKS[0])
    db.add(rank)
    db.commit()
    return {
        "name_nominative": "командир частини",
        "name_genitive": "командира частини",
        "name_dative": "командиру частини",
        "rank_id": rank.rank_id,
        "surname": "Зразковий",
        "name": "Іван",
        "patronymic": "Тестович",
        "sex": "male",
        "manual_surname_dative": "Зразковому",
        "manual_name_dative": "Івану",
    }


def test_layout_versions_copy_disable_and_no_sensitive_audit(acl_store):
    db, i, _ = acl_store
    layout = storage.starter_layout(ref(i["positions"][0]))
    blocks = layout["reports"][0]["blocks"]
    assert [b["type"] for b in blocks] == [
        "address", "title", "body", "signature", "approval"
    ]
    assert blocks[1]["text"] == "РАПОРТ"
    assert blocks[2]["paragraphs"] == [[]] and blocks[3]["source"] == {"kind": "author"}
    first = storage.save_layout(db, "create", name=" Відпустка ", layout=layout)
    assert first["revision"] == 1
    with pytest.raises(storage.Conflict):
        storage.save_layout(db, "create", name="ВІДПУСТКА", layout=layout)
    key = first["id"]
    copied = storage.save_layout(db, "copy", key=key, revision=1, name="Копія")
    blocks[2]["paragraphs"][0].append({"type": "text", "text": "Секретний текст"})
    saved = storage.save_layout(db, "update", key=key, revision=1, layout=layout)
    assert (
        saved["revision"] == 2
        and storage.read_layout(db, copied["id"])["layout"] == first["layout"]
    )
    with pytest.raises(storage.Conflict):
        storage.save_layout(db, "rename", key=key, revision=1, name="Інша")
    blocks[0]["person_id"] = i["people"][0]
    with pytest.raises(ValueError):
        storage.save_layout(db, "update", key=key, revision=2, layout=layout)
    assert storage.read_layout(db, key) == saved
    assert not storage.save_layout(db, "disable", key=key, revision=2)["is_active"]
    assert [row["id"] for row in Addresses(db).page()["layouts"]] == [copied["id"]]
    events = db.scalars(select(SubjectAudit).filter_by(category="reports")).all()
    assert len(events) == 4
    assert all(
        e.actor_user_id == i["admin"] and not e.before and set(e.after) == {"action"}
        for e in events
    )
    assert db.get(ReportLayout, key).updated_by == i["admin"]


def test_staff_modes_history_atomic_replacement_and_lapsed_assignment(acl_store):
    db, i, _ = acl_store
    position = i["positions"][0]
    target = ref(position)
    original, other, third = i["people"]
    standard = Addresses(db).resolve(target, "standard")
    assert standard["values"]["Адресат:surname:nominative"] == "Командир"
    with pytest.raises(ValueError, match="себе"):
        set_acting(db, target, ref(original))
    first = set_acting(db, target, ref(other))
    assert Addresses(db).resolve(target, "standard") == standard
    current = Addresses(db).resolve(target, role="Перший")
    assert current["values"]["Перший:surname:nominative"] == "Підлеглий"
    assert current["values"]["Перший:position:dative"].startswith("Т.в.о. ")
    assert current["values"]["Перший:short"] == ""
    with pytest.raises(storage.Conflict):
        set_acting(db, target, ref(third))
    row = db.get(ReportActing, first)
    db.add(
        ReportActing(
            position_id=position,
            person_id=third,
            started_at=row.started_at,
            started_by=i["admin"],
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    def fail_after_close(mapper, connection, target):
        raise RuntimeError("synthetic insert error")

    event.listen(ReportActing, "before_insert", fail_after_close)
    try:
        with pytest.raises(RuntimeError):
            set_acting(db, target, ref(third), expected=first)
    finally:
        event.remove(ReportActing, "before_insert", fail_after_close)
    assert db.get(ReportActing, first).ended_at is None
    second = set_acting(db, target, ref(third), expected=first)
    assert db.get(ReportActing, first).ended_by == i["admin"]
    with pytest.raises(storage.Conflict):
        end_acting(db, target, first)
    assert db.get(ReportActing, second).started_by == i["admin"]
    assert (
        db.query(PersonAssignment).filter_by(staff_position_id=position).one().person_id
        == original
    )
    assignment = db.query(PersonAssignment).filter_by(person_id=third).one()
    assignment.assigned_to = date(2021, 1, 1)
    db.commit()
    stale = Addresses(db).resolve(target)
    assert (
        stale["warnings"]
        and stale["vacant"]
        and "Адресат:name:nominative" not in stale["values"]
    )
    end_acting(db, target, second)
    assert Addresses(db).resolve(target) == standard
    assert Addresses(db).resolve(ref(i["positions"][2]))["vacant"]
    db.get(Position, i["positions"][2]).valid_to = date(2021, 1, 2)
    db.commit()
    inactive = Addresses(db).resolve(ref(i["positions"][2]))
    assert inactive["warnings"] and not inactive["values"]


def test_external_forms_vacancy_mixed_sources_and_no_silent_reassignment(acl_store):
    db, i, _ = acl_store
    data = official_data(db)
    data.pop("manual_name_dative")
    preview = storage.preview_official(db, data)
    assert preview["forms"]["name:dative"] == ""
    entry = NameDictionary(
        **dictionary_values(
            {
                "kind": "name",
                "base_form": "Іван",
                "sex": "male",
                **dict.fromkeys(CASES, "Іван"),
                "dative": "Іванові",
            },
            verified=False,
        )
    )
    db.add(entry)
    db.commit()
    assert not storage.preview_official(db, data)["forms"]["name:dative"]
    entry.is_verified = True
    db.commit()
    official = storage.save_official(db, data)
    office = ref(official, "directory")
    standard = Addresses(db).resolve(office)
    assert standard["values"]["Адресат:name:dative"] == "Іванові"
    assert standard["values"]["Адресат:rank:dative"] == "солдату"
    assert standard["values"]["Адресат:surname:dative"] == "Зразковому"
    assert standard["values"]["Адресат:surname:genitive"] == ""
    with pytest.raises(ValueError):
        set_acting(db, office, office)
    vacant = storage.save_official(
        db,
        {
            "name_dative": "начальнику",
            "name_genitive": "начальника",
            "name_nominative": "начальник",
        },
    )
    target = ref(vacant, "directory")
    assert Addresses(db).resolve(target)["vacant"]
    with pytest.raises(ValueError):
        set_acting(db, office, target)
    first = set_acting(db, target, office)
    assert (
        Addresses(db).resolve(target)["values"]["Адресат:position:dative"]
        == "Т.в.о. начальника"
    )
    staff = ref(i["positions"][0])
    set_acting(db, staff, office)
    assert Addresses(db).resolve(staff)["values"]["Адресат:rank:dative"] == "солдату"
    layout = storage.starter_layout(target)
    layout["reports"][0]["blocks"].pop(3)
    assert export_report(layout, Addresses(db).resolve(target)["values"]).docx
    storage.save_official(db, {**data, "name": "Олег"}, key=official, revision=1)
    assert Addresses(db).resolve(target)["vacant"]
    assert Addresses(db).resolve(staff)["warnings"]
    set_acting(db, target, ref(i["people"][0]), expected=first)
    assert (
        Addresses(db).resolve(target)["values"]["Адресат:surname:nominative"]
        == "Командир"
    )
    storage.save_official(db, {**data, "is_active": False}, key=official, revision=2)
    assert not Addresses(db).resolve(office)["values"]
    with pytest.raises(storage.Conflict):
        storage.save_official(db, data, key=official, revision=2)
    assert db.query(NameDictionary).one().dative == "Іванові"
    assert not db.new and not db.dirty
    assert db.get(ReportOfficial, official).revision == 3


def test_emergency_inventory():
    for table in (ReportLayout, ReportOfficial, ReportActing):
        assert table.__tablename__ in TABLES
        names = dict(columns(table.__tablename__))
        assert set(table.__table__.columns.keys()) - {"normalized_name"} <= names.keys()


@pytest.mark.parametrize("role", ["master", "user"])
def test_non_admin_cannot_read_or_write_reports(web, role):
    client, db, i, _ = web
    headers = sign_in(client, role)
    for page in ("", "/officials", "/layouts/1"):
        assert client.get(URL + page).status_code == 403
    for path in (
        "/officials",
        "/officials/preview",
        "/acting",
        "/acting/1/end",
        "/layouts",
        "/layouts/1/update",
        "/resolve",
    ):
        assert client.post(URL + path, json={}, headers=headers).status_code == 403
    db.info["access_actor"] = i[role]
    with pytest.raises(PermissionError):
        Addresses(db)
    with pytest.raises(PermissionError):
        storage.save_layout(
            db, "create", name="Недоступно", layout=storage.starter_layout(ref(1))
        )
    db.add(ReportLayout(name="Інший", updated_by=i[role], layout={}))
    with pytest.raises(PermissionError):
        db.flush()
    db.rollback()


def test_pages_and_api_real_mfa_csrf_revision_conflict(web):
    client, db, i, _ = web
    for page in ("", "/officials"):
        assert (
            client.get(
                URL + page, headers={"Accept": "text/html"}, follow_redirects=False
            ).status_code
            == 303
        )
    headers = sign_in(client, "admin")

    def post(path, **data):
        return client.post(URL + path, json=data, headers=headers)

    assert client.post(URL + "/layouts", json={}).status_code == 403
    assert client.post(URL + "/officials", json={}).status_code == 403
    assert client.post(URL + "/acting", json={}).status_code == 403
    assert client.post(URL + "/resolve", json={}).status_code == 403
    office = ref(i["positions"][0])
    created = post("/layouts", name="Перший", office=office)
    assert (
        created.status_code == 200
        and created.headers["Cache-Control"] == "private, no-store"
    )
    key = created.json()["id"]
    path = f"/layouts/{key}"
    changed = deepcopy(created.json()["layout"])
    changed["reports"][0]["blocks"][2]["paragraphs"] = [
        [{"type": "text", "text": "Тест"}]
    ]
    assert post(path + "/update", revision=1, layout=changed).status_code == 200
    assert (
        post(path + "/update", revision=1, layout=created.json()["layout"]).status_code
        == 409
    )
    assert client.get(URL + path).json()["layout"] == changed
    assert post(path + "/copy", revision=2, name="Копія").status_code == 200
    assert post(path + "/rename", revision=2, name="КОПІЯ").status_code == 409
    assert post(path + "/rename", revision=2, name="Новий").status_code == 200
    assert post(path + "/disable", revision=3).status_code == 200
    assert post("/layouts", name="Помилка", layout={"person_id": 1}).status_code == 422
    nested = []
    for _ in range(600):
        nested = [nested]
    assert post("/layouts", name="Помилка", layout=nested).status_code == 422
    data = official_data(db)
    assert post("/officials/preview", **data).json()["forms"]["name:dative"] == "Івану"
    saved = post("/officials", **data).json()["id"]
    appointment = post(
        "/acting", office=office, performer=ref(saved, "directory")
    ).json()["id"]
    resolved = post("/resolve", office=office)
    assert resolved.headers["Cache-Control"] == "private, no-store"
    assert resolved.json()["values"]["Адресат:surname:dative"] == "Зразковому"
    for page in ("", f"/officials?key={saved}"):
        response = client.get(URL + page)
        assert (
            response.status_code == 200
            and response.headers["Cache-Control"] == "private, no-store"
        )
        assert "ЗРАЗКОВИЙ" in response.text
    assert post(f"/acting/{appointment}/end", office=office).status_code == 200
    assert not post("/resolve", office=office).json()["acting"]
    external = ref(saved, "directory")
    key = post("/acting", office=external, performer=ref(i["people"][0])).json()["id"]
    assert (
        post("/officials", **data, id=saved, revision=1, is_active=False).status_code
        == 200
    )
    response = client.get(URL)
    assert "Посада нечинна" in response.text and "ЗРАЗКОВИЙ" not in response.text
    assert ">Замінити</button>" not in response.text
    assert post(f"/acting/{key}/end", office=external).status_code == 200
