"""Report setup only. Global application_access verifies MFA, origin and CSRF."""

from functools import wraps
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.routers.admin import render
from app.security.admin import require_admin
from app.services import report_addresses as addresses
from app.services import report_storage as storage

router = APIRouter(prefix="/admin/reports", dependencies=[Depends(require_admin)])
PRIVATE = {"Cache-Control": "private, no-store"}


async def payload(request: Request):
    try:
        data = await request.json()
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise HTTPException(422, "Очікується об’єкт JSON.", headers=PRIVATE)
    return data


Data = Annotated[dict, Depends(payload)]
DB = Annotated[Session, Depends(get_db)]
Owner = Annotated[str, Depends(require_admin)]


def api(handler):
    @wraps(handler)
    def call(*args, **kwargs):
        try:
            return JSONResponse(handler(*args, **kwargs), headers=PRIVATE)
        except storage.Conflict as exc:
            raise HTTPException(409, str(exc), headers=PRIVATE) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc), headers=PRIVATE) from None

    return call


@router.get("")
def index(request: Request, owner: Owner, db: DB):
    response = render(
        request, "admin/reports.html", owner, **addresses.Addresses(db).page()
    )
    response.headers.update(PRIVATE)
    return response


@router.get("/officials")
def officials(
    request: Request,
    owner: Owner,
    db: DB,
    key: int | None = None,
):
    try:
        page = storage.directory_page(db, key)
    except ValueError as exc:
        raise HTTPException(404, str(exc), headers=PRIVATE) from None
    response = render(request, "admin/report_officials.html", owner, **page)
    response.headers.update(PRIVATE)
    return response


@router.post("/officials/preview")
@api
def preview(data: Data, db: DB):
    return storage.preview_official(db, data)


@router.post("/officials")
@api
def save_official(data: Data, db: DB):
    return {
        "id": storage.save_official(
            db, data, key=data.get("id"), revision=data.get("revision")
        )
    }


@router.post("/layouts")
@api
def create_layout(data: Data, db: DB):
    if "layout" in data:
        layout = data["layout"]
    else:
        layout = storage.starter_layout(data.get("office"))
    return storage.save_layout(db, "create", name=data.get("name"), layout=layout)


@router.get("/layouts/{key}")
@api
def read_layout(key: int, db: DB):
    return storage.read_layout(db, key)


@router.post("/layouts/{key}/{action}")
@api
def modify_layout(key: int, action: str, data: Data, db: DB):
    if action not in ("rename", "update", "disable", "copy"):
        raise HTTPException(404, "Невідома дія.", headers=PRIVATE)
    return storage.save_layout(
        db,
        action,
        key=key,
        revision=data.get("revision"),
        layout=data.get("layout"),
        name=data.get("name"),
    )


@router.post("/acting")
@api
def appoint(data: Data, db: DB):
    return {
        "id": addresses.set_acting(
            db, data.get("office"), data.get("performer"), expected=data.get("expected")
        )
    }


@router.post("/acting/{key}/end")
@api
def end(key: int, data: Data, db: DB):
    addresses.end_acting(db, data.get("office"), key)
    return {"id": key}


@router.post("/resolve")
@api
def resolve(data: Data, db: DB):
    return addresses.Addresses(db).resolve(
        data.get("office"), data.get("mode", "current"), data.get("role", "Адресат")
    )
