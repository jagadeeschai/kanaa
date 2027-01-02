"""Clothes in another colour (dye_service.py): a look while tapping, the same clothes in other pictures, and keeping them."""
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app.db.database import get_connection
from app.services import dye_service
from app.services.job_service import update_job
from app.services.media_service import describe, get_media, index_media
from app.services.render_queue_service import enqueue_render

router = APIRouter()


class Tap(BaseModel):
    model_config = ConfigDict(extra='forbid')
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    keep: bool = True  # False: this is not part of it.


class Part(BaseModel):
    model_config = ConfigDict(extra='forbid')
    taps: list[Tap] = Field(min_length=1, max_length=dye_service.MOST_TAPS)
    colour: str = Field(pattern=r'^#[0-9a-fA-F]{6}$')
    everywhere: bool = False  # All over the person, not only the piece that was tapped.
    much: Literal['little', 'some', 'lots'] = 'some'


class Change(BaseModel):
    parts: list[Part] = Field(min_length=1, max_length=dye_service.MOST_PARTS)
    others: list[int] = Field(default_factory=list, max_length=200)


class Kept(BaseModel):
    pictures: dict[int, str] = Field(min_length=1, max_length=201)  # {the picture it was: its token}


def _photo(identifier: int) -> Path:
    from app.services import click_select
    if not click_select.available():
        raise HTTPException(409, 'This needs the click-to-choose model, which is not on this Mac.')
    item = dict(get_media(identifier))
    if item['media_type'] != 'image':
        raise HTTPException(400, 'Clothes can change colour in photos, not in videos.')
    path = Path(item['absolute_path'])
    if not path.is_file():
        raise HTTPException(404, 'This picture is not on this Mac any more.')
    return path


def _parts(change: Change) -> list[dict]:
    parts = [part.model_dump() for part in change.parts]
    if not all(any(tap['keep'] for tap in part['taps']) for part in parts):
        raise HTTPException(400, 'Tap the clothes you mean first.')
    return parts


@router.post('/photos/{identifier}/clothes/preview')
def preview_clothes(identifier: int, change: Change):
    try:
        return dye_service.preview(_photo(identifier), _parts(change))
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post('/photos/{identifier}/clothes')
def change_clothes(identifier: int, change: Change):
    """A job whose result has the picture's token, and `found` and `missed` among the others. Nothing is kept yet."""
    photo, parts = _photo(identifier), _parts(change)
    others = {}
    for other in dict.fromkeys(change.others):
        try:
            if other != identifier:
                others[other] = _photo(other)
        except HTTPException:
            continue  # A video, or gone since: the rest go on.
    holder: dict[str, str] = {}

    def run(should_cancel):
        return {'progress': 100, **dye_service.make_all(photo, parts, others, lambda value: update_job(holder['id'], progress=min(99, value)), should_cancel)}
    return {'job_id': enqueue_render('dye', 'New colours for the clothes', run, reserve=lambda job: holder.update(id=job), total=100)}


@router.get('/clothes/{token}')
def clothes_picture(token: str):
    if len(token) != 20 or not all(letter in '0123456789abcdef' for letter in token) or not dye_service.made_path(token).is_file():
        raise HTTPException(404, 'This picture is not ready any more. Make it again.')
    return FileResponse(dye_service.made_path(token), media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=3600'})


@router.post('/clothes/keep')
def keep_clothes(kept: Kept):
    """Puts the chosen ones among the media, in the folder of the picture each was. {the picture it was: the new one}."""
    made = {}
    for identifier, token in kept.pictures.items():
        if len(token) != 20 or not all(letter in '0123456789abcdef' for letter in token):
            raise HTTPException(400, 'This picture is not valid.')
        item = dict(get_media(identifier))
        try:
            path = dye_service.keep(token)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        with get_connection() as conn:
            known = conn.execute('SELECT id FROM photos WHERE absolute_path = ?', (str(path.resolve()),)).fetchone()
        made[identifier] = (describe(get_media(known[0])) if known else index_media(path, f"{Path(item['filename']).stem} (new colours).jpg", folder=item.get('folder')))
    return {'made': made}
