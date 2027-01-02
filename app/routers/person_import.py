"""Excel import of people uses the existing admin and CSRF policy."""
import json

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.name_cases import CASES, NAME_PARTS, SEXES
from app.routers.admin import render
from app.security.admin import check_csrf, require_admin
from app.services import person_import as service

router = APIRouter(prefix='/admin/people-import', dependencies=[Depends(require_admin)])
PAGE = 'admin/people_import.html'


def page(request, owner, **context):
    return render(request, PAGE, owner, columns=service.COLUMNS, cases=CASES, parts=NAME_PARTS, sexes=SEXES, **context)


def workbook(content, name):
    return Response(content, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': f'attachment; filename="{name}"', 'Cache-Control': 'no-store'})


@router.get('')
def index(request: Request, added: int | None = None, filled: int = 0, skipped: int = 0, owner: str = Depends(require_admin)):
    return page(request, owner, added=added, filled=filled, skipped=skipped)


@router.get('/template.xlsx')
def template(db: Session = Depends(get_db)):
    return workbook(service.template(db), 'people.xlsx')


@router.post('/preview')
async def preview(request: Request, file: UploadFile = File(), csrf: str = Form(''),
                  owner: str = Depends(require_admin), db: Session = Depends(get_db)):
    check_csrf(owner, csrf)
    try:
        if not (file.filename or '').lower().endswith('.xlsx'):
            raise ValueError('Оберіть файл .xlsx.')
        prepared = service.preview(db, await file.read(service.LIMIT + 1))
        return page(request, owner, prepared=prepared, token=service.remember(prepared, owner))
    except ValueError as error:
        return page(request, owner, status=400, error=str(error))
    finally:
        await file.close()


@router.post('/missing.xlsx')
def missing(request: Request, token: str = Form(''), csrf: str = Form(''), owner: str = Depends(require_admin)):
    check_csrf(owner, csrf)
    try:
        return workbook(service.missing_workbook(token, owner), 'missing_names.xlsx')
    except ValueError as error:
        return page(request, owner, status=409, error=str(error))


@router.post('/words')
def words(request: Request, token: str = Form(''), csrf: str = Form(''), words: str = Form(''),
          owner: str = Depends(require_admin), db: Session = Depends(get_db)):
    check_csrf(owner, csrf)
    try:
        prepared, token, saved = service.save_words(db, token, owner, json.loads(words or '[]'))
        return page(request, owner, prepared=prepared, token=token, saved=saved)
    except ValueError as error:  # JSONDecodeError included.
        message = 'Некоректний список слів.' if isinstance(error, json.JSONDecodeError) else str(error)
        try:
            return page(request, owner, status=400, prepared=service.recall(token, owner), token=token, error=message)
        except ValueError as expired:
            return page(request, owner, status=409, error=str(expired))


def choices(values):
    """'12:same' names the Excel row and the decision; anything else is rejected."""
    result = {}
    for value in values:
        row, _, choice = value.partition(':')
        if not row.isdecimal() or choice not in ('', 'new', 'same'):
            raise ValueError('Некоректний вибір для рядка.')
        result[int(row)] = choice
    return result


@router.post('/confirm')
def confirm(request: Request, token: str = Form(''), csrf: str = Form(''), choice: list[str] = Form([]),
            accept_skipped: bool = Form(False), accept_sex: bool = Form(False),
            owner: str = Depends(require_admin), db: Session = Depends(get_db)):
    check_csrf(owner, csrf)
    try:
        result = service.confirm(db, token, owner, choices(choice), accept_skipped=accept_skipped, accept_sex=accept_sex)
    except ValueError as error:
        try:
            return page(request, owner, status=409, prepared=service.recall(token, owner), token=token, error=str(error))
        except ValueError:
            return page(request, owner, status=409, error=str(error))
    return RedirectResponse(f"/admin/people-import?added={result['added']}&filled={result['filled']}&skipped={result['skipped']}", 303)
