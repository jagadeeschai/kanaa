"""Several songs overnight: Song to video (song_video_service.py) for a whole list of songs, one after another.

Each song goes as far as it can by itself: heard, planned, its AI pictures made. Then it waits for the person, who looks
at the pictures of all the songs in one sitting (`ready`), and after that each video is built. With the person's own
photos nothing needs a look, so it goes straight through. The steps are the ordinary jobs of song_video_routes, in the
ordinary lane. One song's trouble is written beside it and the rest go on. Nothing is exported.

The list is kept in song-batch.json, so closing Kanaa loses nothing: a picture is written down the moment it is made and
never paid for twice, and Try again carries on from the step a song had reached. One list at a time."""
from __future__ import annotations

import json
import logging
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException

from app.core.config import settings
from app.services import song_story_service as story
from app.services.job_service import get_job
from app.services.render_queue_service import cancel_render

logger = logging.getLogger(__name__)

MOST_SONGS = 20
BYTES_A_SECOND = 7_500_000  # A finished video's moving pictures and working files, for each second of the song (measured: 6.7 MB).
SPARE = 5 * 1000 ** 3  # Always left free on this Mac.
EVERY = 0.5  # Seconds between two looks at the job under way.
INTERRUPTED = 'Kanaa was closed before this finished.'
NO_ROOM = 'There is not enough free space on this Mac for this video.'
_lock = threading.RLock()  # The record.
_stop = threading.Event()
_thread: threading.Thread | None = None


class Stopped(Exception):
    """The person stopped the list."""


# The record ------------------------------------------------------------------------------------------------------------

def _path() -> Path:
    return settings.data_dir / 'song-batch.json'


def _read() -> dict[str, Any] | None:
    path = _path()
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None


def _write(batch: dict[str, Any]) -> None:
    fresh = _path().with_suffix('.new')
    fresh.write_text(json.dumps(batch, ensure_ascii=False), encoding='utf-8')
    fresh.replace(_path())  # Whole or not at all.


def _set(song_id: str, **fields: Any) -> dict[str, Any]:
    with _lock:
        batch = _read()
        song = next(each for each in batch['songs'] if each['id'] == song_id)
        song.update(fields)
        _write(batch)
        return song


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def missing(song: dict[str, Any]) -> int:
    """Pictures still to be made for a song; before it is planned, as many as it was given."""
    return 0 if song['photos'] else sum(media is None for media in song['pictures']) if song['scenes'] else song['count']


def room() -> dict[str, int]:
    return {'free': shutil.disk_usage(settings.data_dir).free, 'spare': SPARE, 'a_second': BYTES_A_SECOND}


def latest() -> dict[str, Any] | None:
    """The list as the page shows it: how each song stands, and its scenes when they are to be looked at."""
    with _lock:
        batch = _read()
    if batch is None:
        return None
    at_work, songs = running(), []
    for song in batch['songs']:
        job = (get_job(song['job_id']) if song['job_id'] and song['state'] == 'working' else None) or {}
        songs.append({**{key: song[key] for key in ('id', 'name', 'seconds', 'state', 'step', 'note', 'unsure', 'project_id')}, 'progress': job.get('progress', 0), 'phase': job.get('phase'),
                      'missing': missing(song), 'scenes': [{**scene, 'media_id': media, 'drawn': media is not None and not song['photos'] and n not in song['own']} for n, (scene, media) in enumerate(zip(song['scenes'], song['pictures']))]})
    state = 'working' if at_work else 'look' if any(song['state'] == 'ready' for song in songs) else 'finished'
    return {'id': batch['id'], 'state': state, 'ai': batch['ai'], 'songs': songs}


def recover_after_restart() -> None:
    with _lock:
        batch = _read()
        if batch is None:
            return
        for song in batch['songs']:
            if song['state'] in ('waiting', 'working'):
                song.update(state='stopped', note=INTERRUPTED, job_id=None)
        _write(batch)


# What the person asks for ----------------------------------------------------------------------------------------------

def _agreed(songs: list[dict[str, Any]], pictures_to_make: int) -> None:
    """Every song may make what it is missing now, and all of them together no more than the person agreed to."""
    if sum(missing(song) for song in songs) > pictures_to_make:
        raise ValueError('More pictures would be made than you agreed to.')
    for song in songs:
        song['agreed'] = missing(song)


def _enough(seconds: float) -> None:
    now = room()
    if now['free'] - SPARE < seconds * BYTES_A_SECOND:
        raise ValueError('There is not enough free space on this Mac for these songs. Take some out, or clear space first.')


def _free() -> None:
    if running():
        raise ValueError('Kanaa is still making your songs. Wait for it, or stop it first.')


def start(songs: list[dict[str, Any]], *, ai: bool, who: str, where: str, use_ai: bool, canvas: str, build: dict[str, Any], pictures_to_make: int, base: str) -> str:
    """Each song: name, asset_id, seconds, cues or lines, feel, like, credits, photos. Everything a song needs is checked now, while the person is here."""
    from app.api import song_video_routes as steps
    from app.services import song_style_service as styles
    from app.services.ai_settings_service import read_settings
    if not 1 <= len(songs) <= MOST_SONGS:
        raise ValueError('Choose between 1 and 20 songs.')
    if ai and not read_settings()['api_key']:
        raise ValueError('Add an API key in AI settings before generating images.')
    kept = []
    for song in songs:
        steps.the_song(song['asset_id'])
        count = story.how_many(song['seconds'], len(song['cues'] or song['lines']))
        if not song['name'].strip() or not count:
            raise ValueError('Every song needs a name and its words.')
        if not ai and not song['photos']:
            raise ValueError('Every song needs at least one photo.')
        if song['like']:
            song = {**song, 'feel': steps.the_style(lambda: styles.find(song['like'].get('project_id'), song['like'].get('style_id')))['mood']}
        kept.append({**song, 'id': uuid.uuid4().hex, 'photos': [] if ai else song['photos'], 'name': song['name'].strip(), 'count': count, 'state': 'waiting', 'step': None, 'note': None, 'job_id': None, 'heard': False, 'unsure': 0, 'bible': '',
                     'scenes': [], 'pictures': [], 'own': [], 'approved': not ai, 'agreed': 0, 'project_id': None})
    _enough(sum(song['seconds'] for song in kept))
    with _lock:
        _free()
        now = _read()
        if now and any(song['state'] == 'ready' for song in now['songs']):
            raise ValueError('Look at the pictures of your last songs first.')
        _agreed(kept, pictures_to_make)
        batch = {'id': uuid.uuid4().hex, 'ai': ai, 'who': who, 'where': where, 'use_ai': use_ai, 'canvas': canvas, 'build': build, 'base': base, 'songs': kept}
        _write(batch)
        _launch()
    return batch['id']


def _looked(batch: dict[str, Any], looks: dict[str, dict[str, Any]]) -> None:
    """The person's own photos put in, and the pictures they turned down taken out. looks: {song: {swapped: {scene: media}, again: {scene: what it should show}}}."""
    from app.api import song_video_routes as steps
    from app.services.media_service import get_media
    for song in batch['songs']:
        look = looks.get(song['id'])
        if not look or song['state'] != 'ready':
            continue
        for n, media in look['swapped'].items():
            if not 0 <= n < len(song['scenes']):
                raise ValueError('That picture is no longer here.')
            try:
                kind = get_media(media)['media_type']
            except (ValueError, LookupError, HTTPException) as exc:
                raise ValueError('One of these pictures is no longer in Kanaa.') from exc
            if kind != 'image':
                raise ValueError('Choose photos for this: videos can be added afterwards, in the editor.')
            song['pictures'][n] = media
            song['own'] = sorted({*song['own'], n})
        for n, visual in look['again'].items():
            if not 0 <= n < len(song['scenes']):
                raise ValueError('That picture is no longer here.')
            if visual.strip():
                steps.english(visual, 'scene description')
                song['scenes'][n]['visual'] = visual.strip()
            song['pictures'][n] = None
            song['own'] = [each for each in song['own'] if each != n]


def go_on(looks: dict[str, dict[str, Any]], pictures_to_make: int, base: str) -> None:
    """After a look: the pictures turned down are made again and looked at again; when none were, every video is built."""
    with _lock:
        _free()
        batch = _read()
        ready = [song for song in batch['songs'] if song['state'] == 'ready'] if batch else []
        if not ready:
            raise ValueError('There is nothing left to do here.')
        _looked(batch, looks)
        again = [song for song in ready if missing(song)]
        _agreed(again, pictures_to_make)
        if not again:
            _enough(sum(song['seconds'] for song in ready))
        for song in again or ready:
            song.update(state='waiting', note=None, approved=not again)
        batch['base'] = base
        _write(batch)
        _launch()


def try_again(pictures_to_make: int, base: str) -> None:
    """The songs that failed or were stopped carry on from the step they had reached."""
    with _lock:
        _free()
        batch = _read()
        left = [song for song in batch['songs'] if song['state'] in ('failed', 'stopped')] if batch else []
        if not left:
            raise ValueError('There is nothing left to do here.')
        for song in left:
            _collect(song)
        left = [song for song in left if song['state'] != 'done']
        _agreed(left, pictures_to_make)
        for song in left:
            song.update(state='waiting', note=None)
        batch['base'] = base
        _write(batch)
        _launch()


def stop() -> bool:
    if not running():
        return False
    _stop.set()
    return True


def dismiss() -> None:
    """Forgets the list. The videos stay in Projects, and the pictures in Media."""
    with _lock:
        _free()
        _path().unlink(missing_ok=True)


# Working ---------------------------------------------------------------------------------------------------------------

def _launch() -> None:
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=_run, daemon=True, name='song-batch')
    _thread.start()


def _run() -> None:
    from app.services.export_batch_service import _keep_awake
    awake = _keep_awake()
    try:
        while song := next((each for each in _read()['songs'] if each['state'] == 'waiting'), None):
            _guard(song, _read())
    except Exception:
        logger.exception('Making several songs stopped')
    finally:
        if awake:
            awake.terminate()
            awake.wait()


def _guard(song: dict[str, Any], batch: dict[str, Any]) -> None:
    """One song's trouble is written beside it, and the rest go on."""
    try:
        if _stop.is_set():
            raise Stopped
        _work(song, batch)
    except Stopped:
        _set(song['id'], state='stopped', note=None)
    except HTTPException as exc:
        _set(song['id'], state='failed', note=str(exc.detail))
    except ValueError as exc:
        _set(song['id'], state='failed', note=str(exc))
    except Exception:
        logger.exception('Song %s failed', song['name'])
        _set(song['id'], state='failed', note='Something went wrong. Try again.')


def _collect(song: dict[str, Any]) -> None:
    """What its last job made: pictures, one that landed after a stop included, or the video, when the person ran that job again themselves."""
    job = (get_job(song['job_id']) or {}) if song['job_id'] else {}
    if song['step'] == 'make' and job.get('status') == 'done':
        song.update(state='done', step=None, note=None, job_id=None, project_id=job['project_id'])
    made = job.get('pictures') if song['step'] == 'pictures' else None
    for n, media in (made or {}).items():
        if song['pictures'][int(n)] is None:
            song['pictures'][int(n)] = media


def _wait(job_id: str, tick: Callable[[], None] = lambda: None) -> dict[str, Any]:
    while True:
        job = get_job(job_id)
        tick()
        if job is None:
            raise ValueError(INTERRUPTED)
        if job.get('done'):
            if job.get('status') == 'cancelled':
                raise Stopped
            if job.get('status') != 'done':
                raise ValueError(job.get('error') or 'That did not work.')
            return job
        if _stop.wait(EVERY):
            cancel_render(job_id)
            raise Stopped


def _work(song: dict[str, Any], batch: dict[str, Any]) -> None:
    from app.api import song_video_routes as steps
    me = song['id']

    def begin(step: str, job: dict[str, str] | None = None) -> str | None:
        song.update(_set(me, state='working', step=step, job_id=job and job['job_id']))
        return song['job_id']

    if not song['heard']:
        begin('listen')
        job = _wait(begin('listen', steps.listen(steps.ListenRequest(asset_id=song['asset_id'], seconds=song['seconds'], lines=song['lines'], cues=song['cues']))))
        song.update(_set(me, cues=job['heard']['cues'], unsure=job['heard']['unsure'], heard=True))
    if not song['scenes']:
        begin('plan')
        wanted = max(song['count'], min(60, len(song['cues']), len(song['photos'])))  # One scene for each photo, when there are more.
        plan = steps.plan(steps.PlanRequest(cues=song['cues'], seconds=song['seconds'], feel=song['feel'], who=batch['who'], where=batch['where'], canvas=batch['canvas'], count=wanted, use_ai=batch['ai'] and batch['use_ai']))
        photos = song['photos']
        song.update(_set(me, bible=plan['bible'], scenes=plan['scenes'], pictures=[photos[n % len(photos)] if photos else None for n in range(len(plan['scenes']))]))
    scenes = [{'start': scene['start'], 'visual': scene['visual']} for scene in song['scenes']]
    if short := sum(media is None for media in song['pictures']):
        if short > song['agreed']:
            raise ValueError('More pictures would be made than you agreed to.')
        asked = steps.PicturesRequest(name=song['name'][:100], canvas=batch['canvas'], bible=song['bible'], pictures_to_make=short,
                                      scenes=[{**scene, 'media_id': media, 'drawn': media is not None and n not in song['own']} for n, (scene, media) in enumerate(zip(scenes, song['pictures']))])
        begin('pictures', steps.draw(asked))

        def landed():
            before = list(song['pictures'])
            _collect(song)
            if song['pictures'] != before:  # Paid for: written down at once.
                _set(me, pictures=song['pictures'])
        try:
            _wait(song['job_id'], landed)
        finally:
            landed()
    if not song['approved']:
        _set(me, state='ready', step=None, job_id=None)
        return
    if room()['free'] - SPARE < song['seconds'] * BYTES_A_SECOND:
        raise ValueError(NO_ROOM)
    build = {**batch['build'], **{key: value for key, value in song['credits'].items() if value}, 'look': song['feel']}
    job = _wait(begin('make', steps.start_make(steps.MakeRequest(name=song['name'][:100], asset_id=song['asset_id'], seconds=song['seconds'], canvas=batch['canvas'], cues=song['cues'], like=song['like'], build=build,
                                                                 scenes=[{**scene, 'media_id': media} for scene, media in zip(scenes, song['pictures'])]), batch['base'])))
    _set(me, state='done', step=None, job_id=None, project_id=job['project_id'])
