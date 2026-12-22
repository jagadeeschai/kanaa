"""Exporting several projects at once, and what Kanaa keeps on this Mac."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.services import cache_service, export_batch_service as batches, phone_service

router = APIRouter()


def mac_only(request: Request) -> None:
    if not phone_service.is_local(request.client.host if request.client else ''):
        raise HTTPException(403, 'Do this in Kanaa on your Mac.')


def checked(call):
    try:
        return call()
    except cache_service.Busy as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


class Batch(BaseModel):
    project_ids: list[int] = Field(min_length=1, max_length=1000)
    folder: str | None = Field(default=None, max_length=1000)
    clear_local: bool = False


class Clear(BaseModel):
    kinds: list[str] = Field(min_length=1, max_length=4)


class Limit(BaseModel):
    gigabytes: int


@router.get('/export-batch')
def current():
    return {'batch': batches.latest()}


@router.get('/export-batch/choices')
def choices(request: Request, folder: str | None = None, last: bool = False):
    """The projects, with those already in `folder` marked. `last` uses the folder of the batch before."""
    mac_only(request)
    place = folder or (batches.last_folder() if last else None)
    return {'folder': batches.describe_folder(place), 'projects': batches.choices(place)}


@router.post('/export-batch/choose-folder')
def choose_folder(request: Request):
    mac_only(request)
    return {'folder': batches.describe_folder(checked(batches.choose_folder))}


@router.post('/export-batch')
def start(body: Batch, request: Request):
    mac_only(request)
    return {'id': checked(lambda: batches.start(body.project_ids, body.folder, body.clear_local))}


@router.post('/export-batch/stop')
def stop(request: Request):
    mac_only(request)
    return {'success': batches.stop()}


@router.post('/export-batch/{identifier}/try-again')
def try_again(identifier: str, request: Request):
    mac_only(request)
    checked(lambda: batches.try_again(identifier))
    return {'success': True}


@router.get('/storage')
def storage():
    return cache_service.status()


@router.post('/storage/clear')
def clear(body: Clear, request: Request):
    mac_only(request)
    return {'freed': checked(lambda: cache_service.clear(body.kinds)), **cache_service.status()}


@router.put('/storage/limit')
def limit(body: Limit, request: Request):
    mac_only(request)
    checked(lambda: cache_service.set_limit(body.gigabytes))
    cache_service.trim_redrawn()
    return cache_service.status()
