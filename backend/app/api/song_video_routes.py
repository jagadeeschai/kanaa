"""Song to video (song_video_service.py): listen, plan, make. Each is asked for by the page, one after another."""
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from app.services import song_story_service as story, song_video_service as service
from app.services.ai_settings_service import read_settings
from app.services.job_service import JobCancelled, update_job
from app.services.media_service import get_media
from app.services.render_queue_service import enqueue_render
from app.services.video_edit_service import resolve_audio_asset

router = APIRouter()
Canvas = Literal['landscape', 'portrait']


class Cue(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    start: float = Field(ge=0, le=3600)
    end: float = Field(ge=0, le=3600)

    @model_validator(mode='after')
    def forwards(self):
        if self.end <= self.start or not self.text.strip():
            raise ValueError('Every line needs words and a length.')
        return self


def in_order(cues: list[Cue]) -> list[dict[str, Any]]:
    if any(b.start < a.start for a, b in zip(cues, cues[1:])):
        raise HTTPException(400, 'Give the lines in the order they are sung.')
    return [cue.model_dump() for cue in cues]


class ListenRequest(BaseModel):
    asset_id: str
    seconds: float = Field(gt=0, le=3600)
    lines: list[str] = Field(default_factory=list, max_length=500)
    cues: list[Cue] = Field(default_factory=list, max_length=500)  # When the lyrics came with times.


class PlanRequest(BaseModel):
    cues: list[Cue] = Field(min_length=1, max_length=500)
    seconds: float = Field(gt=0, le=3600)
    feel: story.Feel
    who: story.Who
    canvas: Canvas = 'landscape'
    where: story.Where = 'song'
    wishes: str = Field(default='', max_length=600)
    count: int | None = Field(default=None, ge=1, le=60)  # When the person has more photos than a song needs.
    use_ai: bool = False


class Scene(BaseModel):
    start: float = Field(ge=0, le=3600)
    visual: str = Field(default='', max_length=600)
    media_id: int | None = None
    drawn: bool = False  # Its picture was made by an earlier try, so it shows the others who everyone is.


class MakeRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    asset_id: str
    seconds: float = Field(gt=0, le=3600)
    canvas: Canvas = 'landscape'
    cues: list[Cue] = Field(min_length=1, max_length=500)
    scenes: list[Scene] = Field(min_length=1, max_length=60)
    bible: str = Field(default='', max_length=2500)
    pictures_to_make: int = Field(default=0, ge=0, le=story.MOST)  # What the person agreed to pay for. Never more than this is asked for.
    build: dict[str, Any] = Field(default_factory=dict)


BUILD = {'look', 'karaoke', 'house_style', 'shots', 'painted', 'living', 'night_sky', 'lamp_glow', 'lyric_font', 'song_by', 'music', 'arranged_by', 'singers', 'presented_by', 'footer',
         'logo_media_id', 'brand_intro', 'song_details', 'credit_ending', 'credit_pictures', 'credit_drawings'}


def english(text: str, what: str) -> None:
    from app.services.lyric_image_service import require_english_visual_prompt
    try:
        require_english_visual_prompt(text, what)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def the_song(asset_id: str):
    try:
        return resolve_audio_asset(asset_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post('/song-video/listen')
def listen(data: ListenRequest):
    song, cues = the_song(data.asset_id), in_order(data.cues)
    lines = [line.strip() for line in data.lines if line.strip()]
    if not cues and (not lines or any(len(line) > 500 for line in lines)):
        raise HTTPException(400, 'Paste between 1 and 500 lyric lines, up to 500 characters each.')

    def run(should_cancel):
        return {'progress': 100, 'phase': 'Done', 'heard': service.listen(song, data.seconds, lines, cues or None, lambda **values: update_job(job_id, **values), should_cancel)}

    job_id = enqueue_render('song_listen', 'Listening to your song', run, total=100)
    return {'job_id': job_id}


@router.post('/song-video/plan')
def plan(data: PlanRequest):
    if data.wishes.strip() and not data.use_ai:
        english(data.wishes, 'description of the pictures')
    return service.plan(in_order(data.cues), data.seconds, data.feel, data.who, data.canvas, data.wishes, data.use_ai, data.where, data.count)


@router.post('/song-video/make')
def make(data: MakeRequest, request: Request):
    import httpx
    from kanaa_mcp import server as mcp
    the_song(data.asset_id)
    cues, scenes, name = in_order(data.cues), [scene.model_dump() for scene in data.scenes], data.name.strip()
    if not name:
        raise HTTPException(400, 'Type the name of the song.')
    if any(b['start'] <= a['start'] for a, b in zip(scenes, scenes[1:])):
        raise HTTPException(400, 'Give the pictures in the order they are shown.')
    missing = [scene for scene in scenes if scene['media_id'] is None]
    if len(missing) > data.pictures_to_make:
        raise HTTPException(400, 'More pictures would be made than you agreed to.')
    if missing and not read_settings()['api_key']:
        raise HTTPException(400, 'Add an API key in AI settings before generating images.')
    for scene in missing:
        english(scene['visual'], 'scene description')
    for scene in scenes:
        if scene['media_id'] is not None:
            try:
                kind = get_media(scene['media_id'])['media_type']
            except (ValueError, LookupError, HTTPException) as exc:
                raise HTTPException(400, 'One of these pictures is no longer in Kanaa.') from exc
            if kind != 'image':
                raise HTTPException(400, 'Choose photos for this: videos can be added afterwards, in the editor.')
    build = {'house_style': True, 'lyric_motion': 'plain', **{key: value for key, value in data.build.items() if key in BUILD and value not in (None, '')}}
    base = str(request.base_url).rstrip('/') + '/api'

    def landed(pictures):
        for n, media in pictures.items():  # Kept with the job, so running it again never pays for the same picture twice.
            scenes[n].update(media_id=media, drawn=scenes[n]['drawn'] or scenes[n]['media_id'] is None)
        update_job(job_id, pictures={n: scene['media_id'] for n, scene in enumerate(scenes) if scene['drawn']})

    def run(should_cancel):
        def say(phase, percent):
            if should_cancel():
                raise JobCancelled()
            update_job(job_id, phase=phase, progress=percent)
        with httpx.Client(base_url=base, timeout=600) as http:
            api = mcp.KanaaApi(http)
            made = service.make(api, mcp.build_server(api).lyric_helpers, name=name, song_asset_id=data.asset_id, seconds=data.seconds, cues=cues, canvas=data.canvas, scenes=scenes, bible=data.bible,
                                build=build, say=say, should_cancel=should_cancel, landed=landed)
        return {'progress': 100, 'phase': 'Ready to review', **made}

    job_id = enqueue_render('song_video', f'Making {name}', run, total=100)
    return {'job_id': job_id}
