"""Admin-only template workshop. No upload IDs or shared file storage."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from lxml import etree as ET
from pydantic import BaseModel, Field, PositiveInt
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.database.db import get_db
from app.security.admin import require_admin
from app.services.document_generator import InvalidTemplate
from app.services.document_generator.catalog import (
    OPTIONS,
    ChoiceError,
    validate_corrections,
    validate_values,
)
from app.services.document_generator.definition import (
    SOURCES,
    TYPES,
    parse_choice,
    render_field,
    runtime_prefix,
    validate_definition,
)
from app.services.document_generator.designer import Designer, example_template
from app.services.document_staff import PROFILE_FIELDS, staff_data
from app.templating import templates

router = APIRouter(
    prefix="/admin/document-designer", dependencies=[Depends(require_admin)]
)
MAX_UPLOAD = 10 * 1024 * 1024
MAX_SETTINGS = 512 * 1024
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("")
def page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/document_designer.html",
        context={
            "options": {
                **OPTIONS,
                "sources": SOURCES,
                "types": TYPES,
                "profile_fields": sorted(PROFILE_FIELDS),
            }
        },
    )


def download(content, name):
    return Response(
        content,
        media_type=MIME,
        headers={
            "Content-Disposition": f'attachment; filename="{name}.docx"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/example")
def example():
    return download(example_template(), "example")


def settings(raw):
    if not isinstance(raw, str) or len(raw) > MAX_SETTINGS:
        raise HTTPException(413, "Завеликий обсяг налаштувань.")
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(422, "Некоректні налаштування.") from None
    if not isinstance(payload, dict) or type(payload.get("demo")) is not bool:
        raise HTTPException(422, "Виберіть спосіб заповнення.")
    return payload


async def read_settings(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_SETTINGS:
            raise HTTPException(413, "Завеликий обсяг налаштувань.")
        raw.extend(chunk)
    payload = settings(raw.decode("utf-8", errors="replace"))
    try:
        payload["definition"] = validate_definition(
            payload.get("definition", {"participants": {}, "parameters": {}})
        )
    except ChoiceError as exc:
        raise HTTPException(422, str(exc)) from None
    return payload


class StaffLookup(BaseModel):
    target: PositiveInt | None = None
    candidates: list[PositiveInt] = Field(default_factory=list, max_length=300)
    person: PositiveInt | None = None
    query: str = Field(default="", max_length=120)
    acting: bool = False
    positions_only: bool = False
    fields: set[str] = Field(default_factory=set, max_length=len(PROFILE_FIELDS))


@router.post("/staff")
def staff(lookup: StaffLookup, db: Annotated[Session, Depends(get_db)]):
    if not lookup.fields <= PROFILE_FIELDS:
        raise HTTPException(422, "Невідоме поле анкети.")
    try:
        data = staff_data(db, **lookup.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return JSONResponse(data, headers={"Cache-Control": "private, no-store"})


@router.post("/inputs")
async def inputs(request: Request):
    payload = await read_settings(request)
    choices = payload.get("choices")
    if not isinstance(choices, dict) or len(choices) > 300:
        raise HTTPException(422, "Перевірте список полів.")
    sources = {}
    try:
        for slot, data in choices.items():
            if len(slot) > 100 or not slot.isascii():
                raise ChoiceError("Невідоме поле.")
            choice = parse_choice(data, payload["definition"])
            prefix = runtime_prefix(
                choice, slot, payload["definition"], payload.get("separate", [])
            )
            for item in choice.sources(slot):
                if prefix:
                    item["key"] = prefix + item["key"]
                sources[item["key"]] = {
                    **item,
                    "role": prefix + choice.role if hasattr(choice, "role") else None,
                }
    except ChoiceError as exc:
        raise HTTPException(422, str(exc)) from None
    return list(sources.values())


@router.post("/preview")
async def preview(request: Request):
    payload = await read_settings(request)
    slot, values = payload.get("slot"), payload.get("values")
    if not isinstance(slot, str) or len(slot) > 100 or not slot.isascii():
        raise HTTPException(422, "Невідоме поле.")
    try:
        choice = parse_choice(payload.get("choice"), payload["definition"])
        validate_values(values)
        corrections = validate_corrections(payload.get("corrections"))
        prefix = runtime_prefix(
            choice, slot, payload["definition"], payload.get("separate", [])
        )
    except ChoiceError as exc:
        raise HTTPException(422, str(exc)) from None
    result = {
        "sources": [
            {**item, "key": prefix + item["key"]} for item in choice.sources(slot)
        ]
    }
    try:
        result["value"] = render_field(
            choice, slot, values, payload["demo"], prefix, corrections
        )
    except ChoiceError as exc:
        result["error"] = str(exc)
    return JSONResponse(result, headers={"Cache-Control": "private, no-store"})


def process(data, action, payload):
    try:
        designer = Designer(data)
        if action == "inspect":
            return JSONResponse(
                designer.describe(), headers={"Cache-Control": "private, no-store"}
            )
        content = designer.export(
            payload.get("choices"),
            payload.get("values"),
            demo=payload["demo"],
            test=action == "test",
            definition=payload.get("definition"),
            separate=payload.get("separate"),
            corrections=payload.get("corrections"),
        )
        return download(content, action)
    except ChoiceError as exc:
        raise HTTPException(422, str(exc)) from None
    except (InvalidTemplate, ET.XMLSyntaxError):
        raise HTTPException(
            422,
            "Перевірте DOCX. Пошкоджені файли, вкладення та зовнішні зв’язки не підтримуються.",
        ) from None


@router.post("/{action}")
async def upload(request: Request, action: str):
    if action not in ("inspect", "template", "test"):
        raise HTTPException(404)
    size = request.headers.get("content-length", "")
    if (
        not size.isdecimal()
        or len(size) > 10
        or int(size) > MAX_UPLOAD + MAX_SETTINGS + 4096
    ):
        raise HTTPException(413, "Надішліть файл DOCX до 10 МіБ.")
    async with request.form(
        max_files=1, max_fields=2, max_part_size=MAX_SETTINGS
    ) as form:
        file = form.get("file")
        if not isinstance(file, UploadFile) or not (
            file.filename or ""
        ).lower().endswith(".docx"):
            raise HTTPException(422, "Виберіть файл DOCX.")
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Файл перевищує 10 МіБ.")
        payload = None if action == "inspect" else settings(form.get("settings", ""))
    return await run_in_threadpool(process, data, action, payload)
