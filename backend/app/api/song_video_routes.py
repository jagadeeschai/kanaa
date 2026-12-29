"""Song to video (song_video_service.py): listen, plan, pictures, make. Each is asked for by the page, one after another.
And the styles it can be made in (song_style_service.py), and several songs in one go (song_batch_service.py)."""
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from app.services import song_story_service as story, song_batch_service as batches, song_style_service as styles, song_video_service as service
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
    review: bool = False  # Kanaa was not sure of its time, so the video asks the person to check it.
    words: list[Annotated[float, Field(ge=0, le=600)]] | None = Field(default=None, max_length=200)  # When each word is sung, from the line's start.

    @model_validator(mode='after')
    def forwards(self):
        if self.end <= self.start or not self.text.strip():
            raise ValueError('Every line needs words and a length.')
        return self


def in_order(cues: list[Cue]) -> list[dict[str, Any]]:
    if any(b.start < a.start for a, b in zip(cues, cues[1:])):
        raise HTTPException(400, 'Give the lines in the order they are sung.')
    return [cue.model_dump(exclude_none=True) for cue in cues]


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


class PicturesRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    canvas: Canvas = 'landscape'
    scenes: list[Scene] = Field(min_length=1, max_length=60)
    bible: str = Field(default='', max_length=2500)
    pictures_to_make: int = Field(ge=1, le=story.MOST)  # What the person agreed to pay for. Never more than this is asked for.


class Like(BaseModel):
    """The style of a lyric video, or a saved one."""
    project_id: int | None = None
    style_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode='after')
    def one(self):
        if (self.project_id is None) == (self.style_id is None):
            raise ValueError('Choose one style.')
        return self


class SaveStyleRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    project_id: int


class MakeRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    asset_id: str
    seconds: float = Field(gt=0, le=3600)
    canvas: Canvas = 'landscape'
    cues: list[Cue] = Field(min_length=1, max_length=500)
    scenes: list[Scene] = Field(min_length=1, max_length=60)
    like: Like | None = None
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


def the_scenes(data: PicturesRequest | MakeRequest) -> tuple[str, list[dict[str, Any]]]:
    """The song's name and its scenes, each picture given still here and a photo."""
    scenes, name = [scene.model_dump() for scene in data.scenes], data.name.strip()
    if not name:
        raise HTTPException(400, 'Type the name of the song.')
    if any(b['start'] <= a['start'] for a, b in zip(scenes, scenes[1:])):
        raise HTTPException(400, 'Give the pictures in the order they are shown.')
    for media in {scene['media_id'] for scene in scenes} - {None}:
        try:
            kind = get_media(media)['media_type']
        except (ValueError, LookupError, HTTPException) as exc:
            raise HTTPException(400, 'One of these pictures is no longer in Kanaa.') from exc
        if kind != 'image':
            raise HTTPException(400, 'Choose photos for this: videos can be added afterwards, in the editor.')
    return name, scenes


def the_style(found) -> Any:
    from kanaa_mcp.song_style import NoStyle
    try:
        return found()
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (NoStyle, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get('/song-styles')
def list_styles():
    return styles.listing()


@router.get('/song-styles/of/{project_id}')
def style_of(project_id: int):
    return the_style(lambda: styles.of_project(project_id))


@router.post('/song-styles')
def save_style(data: SaveStyleRequest):
    return the_style(lambda: styles.save(data.name, data.project_id))


@router.delete('/song-styles/{style_id}')
def remove_style(style_id: str):
    the_style(lambda: styles.remove(style_id))
    return {'removed': True}


@router.post('/song-video/pictures')
def draw(data: PicturesRequest):
    """Makes the pictures nobody gave, to be looked at before the video is built. The only step that costs anything."""
    name, scenes = the_scenes(data)
    missing = [scene for scene in scenes if scene['media_id'] is None]
    if not missing:
        raise HTTPException(400, 'There is no picture to make.')
    if len(missing) > data.pictures_to_make:
        raise HTTPException(400, 'More pictures would be made than you agreed to.')
    if missing and not read_settings()['api_key']:
        raise HTTPException(400, 'Add an API key in AI settings before generating images.')
    for scene in missing:
        english(scene['visual'], 'scene description')

    def landed(pictures):
        for n, media in pictures.items():  # Kept with the job, so running it again never pays for the same picture twice.
            scenes[n].update(media_id=media, drawn=scenes[n]['drawn'] or scenes[n]['media_id'] is None)
        update_job(job_id, pictures={n: scene['media_id'] for n, scene in enumerate(scenes) if scene['drawn']})

    def run(should_cancel):
        def say(phase, percent):
            if should_cancel():
                raise JobCancelled()
            update_job(job_id, phase=phase, progress=percent)
        shown = service.draw(name, scenes, data.bible, data.canvas, say, should_cancel, landed)
        return {'progress': 100, 'phase': 'Ready to look at', 'shown': shown}

    job_id = enqueue_render('song_pictures', f'Making the pictures of {name}', run, total=100)
    return {'job_id': job_id}


def api_base(request: Request) -> str:
    return str(request.base_url).rstrip('/') + '/api'


@router.post('/song-video/make')
def make(data: MakeRequest, request: Request):
    return start_make(data, api_base(request))


def start_make(data: MakeRequest, base: str) -> dict[str, str]:
    import httpx
    from kanaa_mcp import server as mcp, song_style
    the_song(data.asset_id)
    cues, (name, scenes) = in_order(data.cues), the_scenes(data)
    if any(scene['media_id'] is None for scene in scenes):
        raise HTTPException(400, 'Every scene needs a picture.')
    build = {'house_style': True, 'lyric_motion': 'plain', **{key: value for key, value in data.build.items() if key in BUILD and value not in (None, '')}}
    if data.like:
        style = the_style(lambda: styles.find(data.like.project_id, data.like.style_id))
        build = {**build, **song_style.choices(style), 'style': style, 'brand_intro': style['credits']['brand_intro'] and bool(build.get('logo_media_id'))}

    def run(should_cancel):
        def say(phase, percent):
            if should_cancel():
                raise JobCancelled()
            update_job(job_id, phase=phase, progress=percent)
        with httpx.Client(base_url=base, timeout=600) as http:
            api = mcp.KanaaApi(http)
            made = service.make(api, mcp.build_server(api).lyric_helpers, name=name, song_asset_id=data.asset_id, seconds=data.seconds, cues=cues, canvas=data.canvas, scenes=scenes, build=build, say=say)
        return {'progress': 100, 'phase': 'Ready to review', **made}

    job_id = enqueue_render('song_video', f'Making {name}', run, total=100)
    return {'job_id': job_id}


class BatchSong(ListenRequest):
    name: str = Field(min_length=1, max_length=100)
    feel: story.Feel
    like: Like | None = None
    credits: dict[Literal['song_by', 'music', 'singers', 'presented_by'], str] = Field(default_factory=dict)  # Where they are not the same as the others'.
    photos: list[int] = Field(default_factory=list, max_length=60)


class BatchRequest(BaseModel):
    songs: list[BatchSong] = Field(min_length=1, max_length=batches.MOST_SONGS)
    ai: bool  # AI pictures for every song; else the photos given with each.
    who: story.Who = 'couple'
    where: story.Where = 'song'
    use_ai: bool = False
    canvas: Canvas = 'landscape'
    build: dict[str, Any] = Field(default_factory=dict)
    pictures_to_make: int = Field(default=0, ge=0, le=story.MOST * batches.MOST_SONGS)  # What the person agreed to pay for, over all the songs.


class LookedAt(BaseModel):
    swapped: dict[int, int] = Field(default_factory=dict)
    again: dict[int, str] = Field(default_factory=dict)


class GoOnRequest(BaseModel):
    looks: dict[str, LookedAt] = Field(default_factory=dict)
    pictures_to_make: int = Field(default=0, ge=0, le=story.MOST * batches.MOST_SONGS)


def checked(call) -> Any:
    try:
        return call()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get('/song-batch')
def batch():
    return {'batch': batches.latest(), 'room': batches.room()}


@router.post('/song-batch')
def start_batch(data: BatchRequest, request: Request):
    songs = []
    for song in data.songs:
        in_order(song.cues)
        lines = [line.strip() for line in song.lines if line.strip()]
        if not song.cues and (not lines or any(len(line) > 500 for line in lines)):
            raise HTTPException(400, 'Paste between 1 and 500 lyric lines, up to 500 characters each.')
        for media in song.photos if not data.ai else []:
            the_scenes(PicturesRequest(name=song.name, scenes=[Scene(start=0, media_id=media)], pictures_to_make=1))
        songs.append({**song.model_dump(), 'lines': lines})
    return {'id': checked(lambda: batches.start(songs, ai=data.ai, who=data.who, where=data.where, use_ai=data.use_ai, canvas=data.canvas, build=data.build, pictures_to_make=data.pictures_to_make, base=api_base(request)))}


@router.post('/song-batch/go-on')
def go_on(data: GoOnRequest, request: Request):
    checked(lambda: batches.go_on({key: look.model_dump() for key, look in data.looks.items()}, data.pictures_to_make, api_base(request)))
    return {'success': True}


@router.post('/song-batch/try-again')
def try_batch_again(data: GoOnRequest, request: Request):
    checked(lambda: batches.try_again(data.pictures_to_make, api_base(request)))
    return {'success': True}


@router.post('/song-batch/stop')
def stop_batch():
    return {'success': batches.stop()}


@router.delete('/song-batch')
def dismiss_batch():
    checked(batches.dismiss)
    return {'success': True}
