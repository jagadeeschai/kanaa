"""Clips to movie (movie_service.py): look through the clips, then plan the film, as often as the person likes."""
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.services import movie_plan, movie_service as service
from app.services.job_service import update_job
from app.services.media_service import get_media
from app.services.render_queue_service import enqueue_render
from app.services.video_edit_service import resolve_audio_asset

router = APIRouter()


class LookRequest(BaseModel):
    media_ids: list[int] = Field(min_length=1, max_length=service.MOST)


class PlanRequest(LookRequest):
    song_asset_id: str | None = None
    feel: movie_plan.Feel = 'romantic'
    seconds: float = Field(default=60, ge=10, le=600)
    version: int = Field(default=0, ge=0, le=99)  # Another film of the same clips.
    voices: bool = True  # Laughter and voices are kept, over the song.
    titled: bool = True  # The first shot stays long enough for a title.
    shape: float = Field(default=16 / 9, ge=0.3, le=3)  # The film's width by its height.
    must: list[int] = Field(default_factory=list, max_length=service.MOST)
    without: list[int] = Field(default_factory=list, max_length=service.MOST)


@router.get('/movie/still/{media}')
def still(media: int, at: float = Query(default=0, ge=0, le=36000)):
    """The very moment a shot shows, small."""
    known([media])
    try:
        return FileResponse(service.still(media, at), media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


def known(media_ids: list[int]) -> list[int]:
    ids = list(dict.fromkeys(media_ids))
    for media in ids:
        try:
            row = get_media(media)
        except (ValueError, LookupError, HTTPException) as exc:
            raise HTTPException(400, 'One of these clips is no longer in Kanaa.') from exc
        if row['media_type'] not in ('video', 'image'):
            raise HTTPException(400, 'Choose videos and photos.')
    return ids


@router.post('/movie/look')
def look(data: LookRequest):
    ids = known(data.media_ids)
    job: list[str] = []  # Its number, there before it starts: clips looked through before are done at once.

    def run(should_cancel):
        return {'progress': 100, 'phase': 'Looked through', **service.look(ids, lambda **values: update_job(job[0], **values), should_cancel)}

    job_id = enqueue_render('movie_look', 'Looking through your clips', run, reserve=job.append, total=100)
    return {'job_id': job_id}


@router.post('/movie/plan')
def plan(data: PlanRequest):
    try:
        song = resolve_audio_asset(data.song_asset_id) if data.song_asset_id else None
        return service.plan(known(data.media_ids), song, feel=data.feel, seconds=data.seconds, version=data.version, voices=data.voices, titled=data.titled, shape=data.shape, must=set(data.must), without=set(data.without))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
