"""Clips to movie: everything filmed on a day becomes a film cut to a song, on this Mac.

look: every clip and photo is looked through and listened to once (clip_eye.py).
plan: which moments, in what order, how long each (movie_plan.py). A blink, so the person can ask again and again: with
another song, another feel, a clip in or out.
The page builds the video from the plan (frontend/src/timeline/movie.ts). Nothing is exported.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.services import clip_eye, movie_plan
from app.services.asset_service import content_key, folder_for
from app.services.job_service import JobCancelled
from app.services.media_probe import filmed_at, probe_video
from app.services.media_service import get_media

MOST = 80
AT_ONCE = 3  # Clips looked through together: the video decoder and the Neural Engine are shared.
SONG_NOTES = 'beats-2.json'


class NotLookedAt(ValueError):
    """A plan was asked for before every clip was looked through."""


def facts_of(path: Path, media_type: str) -> dict[str, Any]:
    """Its size, frame rate, length and when it was filmed, read once."""
    target = clip_eye.notes_of(path) / 'filmed-1.json'
    if target.is_file():
        return json.loads(target.read_text())
    when = filmed_at(path)
    found: dict[str, Any] = {'at': datetime.fromisoformat(when).timestamp() if when else None, 'width': 0, 'height': 0, 'fps': None, 'seconds': None}
    if media_type == 'video':
        video = probe_video(path)
        if video is None:
            raise ValueError('This clip could not be read.')
        found.update(width=video.width or 0, height=video.height or 0, fps=video.fps, seconds=video.duration)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(found))
    return found


def look(media_ids: list[int], on_progress: Callable[..., None], should_cancel: Callable[[], bool]) -> dict[str, Any]:
    """Looks through them all, a few at a time. One that can't be read is said, and the rest go on."""
    rows = {media: get_media(media) for media in media_ids}
    done, unread = [], {}

    def one(media: int) -> None:
        if should_cancel():
            raise JobCancelled()
        path, kind = Path(rows[media]['absolute_path']), rows[media]['media_type']
        clip_eye.study(path, kind, should_cancel)
        facts_of(path, kind)

    with ThreadPoolExecutor(AT_ONCE) as pool:
        asked = {pool.submit(one, media): media for media in media_ids}
        for each in as_completed(asked):
            media = asked[each]
            try:
                each.result()
                done.append(media)
            except JobCancelled:
                for other in asked:
                    other.cancel()
                raise
            except (ValueError, OSError) as problem:  # A broken file. Anything else (no developer tools) ends the job and says so.
                unread[media] = str(problem)[:200]
            on_progress(progress=min(99, 100 * (len(done) + len(unread)) // len(media_ids)), seen=[*done], phase=f'Looking through your clips, {len(done) + len(unread)} of {len(media_ids)}')
    return {'seen': done, 'unread': unread}


def clip_of(media: int) -> movie_plan.Clip | None:
    """A clip with its notes, or None when it was never looked through (or couldn't be)."""
    row = get_media(media)
    path = Path(row['absolute_path'])
    if not clip_eye.notes_file(path).is_file():
        return None
    facts = facts_of(path, row['media_type'])
    clip = movie_plan.Clip(media, row['media_type'], clip_eye.study(path, row['media_type']), width=facts['width'], height=facts['height'], fps=facts['fps'], at=facts['at'], seconds=facts['seconds'])
    clip.name = row['filename']
    return clip


def still(media: int, at: float) -> Path:
    """A small picture of one moment, from the preview copy when there is one: quicker, and in the right colours."""
    row = get_media(media)
    source = Path(row['absolute_path'])
    if row['media_type'] != 'video':
        raise ValueError('Only a video has moments.')
    target = clip_eye.notes_of(source) / f'still-{round(at * 1000)}.jpg'
    if target.is_file():
        return target
    copy = folder_for(content_key(source)) / 'proxy.mp4'
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_name(f'{target.stem}-{uuid.uuid4().hex[:6]}.jpg')
    subprocess.run([shutil.which('ffmpeg') or 'ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{at:.3f}', '-i', str(copy if copy.is_file() else source), '-frames:v', '1', '-vf', 'scale=480:-2', '-q:v', '4', str(draft)], capture_output=True, timeout=60)
    if not draft.is_file():
        raise ValueError('This moment could not be shown.')
    draft.replace(target)
    return target


def song_notes(song: Path) -> dict[str, Any]:
    target = clip_eye.notes_of(song) / SONG_NOTES
    if target.is_file():
        return json.loads(target.read_text())
    shape = movie_plan.song_shape(song)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(shape))
    return shape


def plan(media_ids: list[int], song: Path | None, **wanted: Any) -> dict[str, Any]:
    found = {media: clip_of(media) for media in media_ids}
    clips = [clip for clip in found.values() if clip]
    if not clips:
        raise NotLookedAt('Kanaa has not looked through these clips yet.')
    order = movie_plan.in_order([{'name': clip.name, 'at': clip.at, 'clip': clip} for clip in clips])
    result = movie_plan.plan([each['clip'] for each in order], song_notes(song) if song else None, **wanted)
    result['left'] += [{'media_id': media, 'why': 'unread', 'says': movie_plan.WHY['unread']} for media, clip in found.items() if clip is None]
    return result
