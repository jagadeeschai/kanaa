"""Finds when the lyric lines of a video are really sung (lyric_timing_service.py). The page moves them."""
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from app.services import lyric_timing_service
from app.services.job_service import update_job
from app.services.render_queue_service import enqueue_render
from app.services.stem_service import stems_available
from app.services.video_edit_service import resolve_audio_asset

router = APIRouter()


class SungLine(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    start: float = Field(ge=-60, le=7200)  # Lyrics that are all too early can begin before the song does.
    end: float = Field(ge=-60, le=7260)

    @model_validator(mode='after')
    def forwards(self):
        if self.end <= self.start or not self.text.strip():
            raise ValueError('Every line needs words and a length.')
        return self


class TimingRequest(BaseModel):
    asset_id: str
    language: Literal['ta', 'en', 'hi', 'te', 'ml', 'kn'] = 'ta'
    lines: list[SungLine] = Field(min_length=1, max_length=500)


@router.get('/lyric-timing')
def ready():
    """What is on this Mac: the speech model (fetched once on first use, about 480 MB) and voice separation."""
    return {'model': lyric_timing_service.model_here(), 'voice': stems_available()}


@router.post('/lyric-timing')
def find_timing(data: TimingRequest):
    try:
        song: Path = resolve_audio_asset(data.asset_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    lines = [line.model_dump() for line in data.lines]
    if any(b['start'] < a['start'] for a, b in zip(lines, lines[1:])):
        raise HTTPException(400, 'Give the lines in the order they are sung.')

    def run(should_cancel):
        found = lyric_timing_service.find_lines(song, lines, data.language, lambda **values: update_job(job_id, **values), should_cancel)
        return {'progress': 100, 'phase': 'Done', 'timing': found}

    job_id = enqueue_render('lyric_timing', 'Listening for the lyrics', run, total=100)
    return {'job_id': job_id}
