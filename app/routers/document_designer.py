"""Admin-only template workshop. No upload IDs or shared file storage."""

import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from lxml import etree as ET
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.security.admin import require_admin
from app.services.document_generator import InvalidTemplate
from app.services.document_generator.catalog import (
    OPTIONS,
    Choice,
    ChoiceError,
    validate_values,
)
from app.services.document_generator.designer import Designer, example_template
from app.templating import templates

router = APIRouter(prefix="/admin/document-designer", dependencies=[Depends(require_admin)])
MAX_UPLOAD = 10 * 1024 * 1024
MAX_SETTINGS = 512 * 1024
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("")
def page(request: Request):
    return templates.TemplateResponse(
        request=request, name="admin/document_designer.html", context={"options": OPTIONS}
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


@router.post("/preview")
async def preview(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_SETTINGS:
            raise HTTPException(413, "Завеликий обсяг налаштувань.")
        raw.extend(chunk)
    payload = settings(raw.decode("utf-8", errors="replace"))
    slot, values = payload.get("slot"), payload.get("values")
    if not isinstance(slot, str) or len(slot) > 100 or not slot.isascii():
        raise HTTPException(422, "Невідоме поле.")
    try:
        choice = Choice.parse(payload.get("choice"))
        validate_values(values)
    except ChoiceError as exc:
        raise HTTPException(422, str(exc)) from None
    result = {"sources": list(choice.sources(slot))}
    try:
        result["value"] = choice.render(slot, values, payload["demo"])
    except ChoiceError as exc:
        result["error"] = str(exc)
    return result


def process(data, action, payload):
    try:
        designer = Designer(data)
        if action == "inspect":
            return {"slots": designer.inspect()}
        content = designer.export(
            payload.get("choices"),
            payload.get("values"),
            demo=payload["demo"],
            test=action == "test",
        )
        return download(content, action)
    except ChoiceError as exc:
        raise HTTPException(422, str(exc)) from None
    except (InvalidTemplate, ET.XMLSyntaxError):
        raise HTTPException(
            422, "Перевірте DOCX. Пошкоджені файли, вкладення та зовнішні зв’язки не підтримуються."
        ) from None


@router.post("/{action}")
async def upload(request: Request, action: str):
    if action not in ("inspect", "template", "test"):
        raise HTTPException(404)
    size = request.headers.get("content-length", "")
    if not size.isdecimal() or len(size) > 10 or int(size) > MAX_UPLOAD + MAX_SETTINGS + 4096:
        raise HTTPException(413, "Надішліть файл DOCX до 10 МіБ.")
    async with request.form(max_files=1, max_fields=2, max_part_size=MAX_SETTINGS) as form:
        file = form.get("file")
        if not isinstance(file, UploadFile) or not (file.filename or "").lower().endswith(".docx"):
            raise HTTPException(422, "Виберіть файл DOCX.")
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Файл перевищує 10 МіБ.")
        payload = None if action == "inspect" else settings(form.get("settings", ""))
    return await run_in_threadpool(process, data, action, payload)
