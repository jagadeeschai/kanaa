"""A release pack (release_service.py): the wide and tall videos, Shorts, thumbnails and post words of a song, in one folder."""
import json
import shutil
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from app.api.timeline_routes import project_for
from app.services import phone_service, release_service, save_copy_service
from app.services.job_service import JobCancelled, get_job, update_job
from app.services.render_queue_service import enqueue_render
from app.services.timeline_schema import Timeline
from kanaa_mcp import tall_version

router = APIRouter()


class Captions(BaseModel):
    language: str = Field(max_length=8)
    srt: str = Field(max_length=400_000)


class Post(BaseModel):
    title: str = Field(max_length=200)
    description: str = Field(default='', max_length=5000)
    hashtags: list[str] = Field(default_factory=list, max_length=40)


class Words(BaseModel):
    ta: Post | None = None
    en: Post | None = None
    credits: str = Field(default='', max_length=3000)
    captions: list[Captions] = Field(default_factory=list, max_length=4)


class ReleaseRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    timeline: dict | None = None  # The video as it is in the editor now, else as it was saved.
    pieces: list[Literal['wide', 'tall', 'shorts', 'thumbnails', 'words']] = Field(min_length=1)
    shorts: list[tuple[float, float]] = Field(default_factory=list, max_length=release_service.MOST_SHORTS)
    words: Words = Field(default_factory=Words)
    summary: dict[str, Any] | None = None  # Given only when the AI may write the words: what it reads.


@router.post('/projects/{identifier}/release')
def make_release(identifier: int, data: ReleaseRequest, request: Request):
    import httpx
    from kanaa_mcp import server as mcp
    row = project_for(identifier)
    try:
        timeline = Timeline.model_validate(data.timeline or json.loads(row['recipe'] or 'null'))
    except ValidationError as exc:
        raise HTTPException(400, str(exc.errors()[0].get('msg', 'This timeline is not valid.')).removeprefix('Value error, ')) from exc
    recipe, title, pieces = timeline.model_dump(by_alias=True, mode='json'), data.title.strip(), set(data.pieces)
    if tall_version.why_not(recipe):
        raise HTTPException(400, 'A release pack is made from a finished wide lyric video: one with pictures and lyrics.')
    if not title:
        raise HTTPException(400, 'Type the name of the song.')
    if any(not 0 <= start < end for start, end in data.shorts):
        raise HTTPException(400, 'These Shorts are not in the video.')
    if not data.shorts:
        pieces.discard('shorts')
    if not pieces:
        raise HTTPException(400, 'Choose something to make.')
    if shutil.disk_usage(Path.home()).free < release_service.space_needed(timeline.duration, data.shorts, pieces):
        raise HTTPException(400, 'There is not enough free space on this Mac for the videos.')
    base = str(request.base_url).rstrip('/') + '/api'

    def run(should_cancel):
        def say(phase, percent):
            if should_cancel():
                raise JobCancelled()
            update_job(job_id, phase=phase, progress=percent)
        with httpx.Client(base_url=base, timeout=600) as http:
            made = release_service.make(mcp.KanaaApi(http), identifier, recipe, title=title, pieces=pieces, shorts=data.shorts, plain=data.words.model_dump(), summary=data.summary, say=say, should_cancel=should_cancel,
                                        landed=lambda folder, files: update_job(job_id, folder=str(folder), folder_name=folder.name, files=files))
        return {'progress': 100, 'phase': 'Ready', **made}

    job_id = enqueue_render('release_pack', f'Release pack: {title}', run, total=100)
    return {'job_id': job_id}


@router.post('/releases/{job_id}/show')
def show_release(job_id: str, request: Request):
    """The finished pack's folder, opened in Finder on this Mac."""
    folder = Path((get_job(job_id) or {}).get('folder') or '/nowhere')
    if not phone_service.is_local(request.client.host if request.client else ''):
        raise HTTPException(403, 'This works only on the Mac Kanaa runs on.')
    if not folder.is_dir():
        raise HTTPException(404, 'This folder is no longer there.')
    save_copy_service.show(folder)
    return {'shown': True}
