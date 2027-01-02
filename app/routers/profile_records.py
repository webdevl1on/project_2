"""HTTP adapter; no ORM queries or personnel decisions."""
from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session
from app.database.db import get_db
from app.security.accounts import current_user
from app.routers.documents import payload, failure
from app.services import mark_photos, profile_records as service
from app.services.document_storage import MAX_FILE_SIZE

router = APIRouter(prefix='/persons/{person_id}/profile-records', tags=['Additional profile records'])


@router.get('/{kind}')
def listing(person_id: int, kind: str, user=Depends(current_user), db: Session=Depends(get_db)):
    try:
        return JSONResponse(service.page(db, user.id, person_id, kind), headers={'Cache-Control':'no-store'})
    except (ValueError, PermissionError) as error:
        return failure(error)


@router.post('/{kind}')
@router.post('/{kind}/{key:int}')
async def save(request: Request, person_id: int, kind: str, key: int | None=None,
               user=Depends(current_user), db: Session=Depends(get_db)):
    data = await payload(request)
    try:
        return {'ok': True, **service.save(db, user.id, person_id, kind, data.get('fields'),
                                          key=key, revision=data.get('revision'))}
    except (ValueError, PermissionError) as error:
        return failure(error)


@router.post('/{kind}/{key:int}/removed')
async def set_removed(request: Request, person_id: int, kind: str, key: int,
                      user=Depends(current_user), db: Session=Depends(get_db)):
    data = await payload(request)
    try:
        return {'ok': True, **service.set_removed(db, user.id, person_id, kind, key, data.get('revision'), data.get('removed'))}
    except (ValueError, PermissionError) as error:
        return failure(error)


def photo_kind(kind):
    if kind != mark_photos.KIND:
        raise ValueError('Фото додаються лише до прикмет.')


@router.post('/{kind}/{key:int}/photos')
async def add_photo(person_id: int, kind: str, key: int, file: UploadFile=File(),
                    user=Depends(current_user), db: Session=Depends(get_db)):
    try:
        photo_kind(kind)
        return {'ok': True, 'id': mark_photos.attach(db, user.id, person_id, key, await file.read(MAX_FILE_SIZE+1), file.filename)}
    except (ValueError, PermissionError, OSError) as error:
        return failure(error)
    finally:
        await file.close()


@router.post('/{kind}/photos/{photo_id:int}/removed')
async def photo_removed(request: Request, person_id: int, kind: str, photo_id: int,
                        user=Depends(current_user), db: Session=Depends(get_db)):
    data = await payload(request)
    try:
        photo_kind(kind)
        mark_photos.set_removed(db, user.id, person_id, photo_id, data.get('revision'), data.get('removed'))
        return {'ok': True}
    except (ValueError, PermissionError) as error:
        return failure(error)


@router.get('/{kind}/photos/{photo_id:int}')
def photo(person_id: int, kind: str, photo_id: int, user=Depends(current_user), db: Session=Depends(get_db)):
    try:
        photo_kind(kind)
        row, path = mark_photos.download(db, user.id, person_id, photo_id)
        return FileResponse(path, media_type=row.content_type, filename=row.original_name, content_disposition_type='inline',
            headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; sandbox"})
    except (ValueError, PermissionError) as error:
        return failure(error)
