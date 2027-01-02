"""Excel import of people uses the existing admin and CSRF policy."""
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.routers.admin import render
from app.security.admin import check_csrf, require_admin
from app.services import person_import as service

router = APIRouter(prefix='/admin/people-import', dependencies=[Depends(require_admin)])
PAGE = 'admin/people_import.html'


@router.get('')
def index(request: Request, added: int | None = None, skipped: int = 0, owner: str = Depends(require_admin)):
    return render(request, PAGE, owner, columns=service.COLUMNS, added=added, skipped=skipped)


@router.get('/template.xlsx')
def template(db: Session = Depends(get_db)):
    return Response(service.template(db), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="people.xlsx"', 'Cache-Control': 'no-store'})


@router.post('/preview')
async def preview(request: Request, file: UploadFile = File(), csrf: str = Form(''),
                  owner: str = Depends(require_admin), db: Session = Depends(get_db)):
    check_csrf(owner, csrf)
    try:
        if not (file.filename or '').lower().endswith('.xlsx'):
            raise ValueError('Оберіть файл .xlsx.')
        prepared = service.preview(db, await file.read(service.LIMIT + 1))
        token = None if prepared['errors'] else service.remember(prepared, owner)
        return render(request, PAGE, owner, columns=service.COLUMNS, prepared=prepared, token=token)
    except ValueError as error:
        return render(request, PAGE, owner, status=400, columns=service.COLUMNS, error=str(error))
    finally:
        await file.close()


@router.post('/confirm')
def confirm(request: Request, token: str = Form(''), csrf: str = Form(''), add: list[int] = Form([]),
            owner: str = Depends(require_admin), db: Session = Depends(get_db)):
    check_csrf(owner, csrf)
    try:
        result = service.confirm(db, token, owner, set(add))
    except ValueError as error:
        return render(request, PAGE, owner, status=409, columns=service.COLUMNS, error=str(error))
    return RedirectResponse(f"/admin/people-import?added={result['added']}&skipped={result['skipped']}", 303)
