"""Song to video: a song and its lyrics become a finished lyric video, in steps the page walks through.

listen: when each line is sung, from lyrics with times (checked and corrected) or without any (found from nothing).
plan: how many pictures, where each begins and what it shows (song_story_service here, or the text model).
draw: the pictures nobody gave are made by the image provider. Only here is anything spent, and the page has asked. The
person looks at them, and only the ones they turn down are made again.
make: the lyric builder (kanaa_mcp/lyric_builder.py) makes the video, a project to look through. Nothing is exported.
"""
from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from app.core.config import settings
from app.services import lyric_image_service as pictures, lyric_timing_service, song_story_service as story, text_ai_service
from app.services.ai_settings_service import read_settings
from app.services.image_references import NoReferences, request_image_with_references
from app.services.job_service import JobCancelled
from app.services.lyric_sync_service import sync_lyrics
from app.services.media_service import get_media, index_media, song_folder

AT_ONCE = 3  # Pictures asked for together, once the first has shown who everyone is.
SHORTEST = 0.5  # Seconds between two lines whose times are only guessed.
LINGER = 0.4  # A line stays this long after its last sound.


def settled(rough: list[dict[str, Any]], heard: dict[str, Any], seconds: float) -> list[dict[str, Any]]:
    """The lines at their times: where the listening is sure, as heard; else the rough time, kept between its
    neighbours and marked `review`. A line never runs into the next."""
    found, shift = heard['lines'], heard['shift']
    starts = [line['start'] if line['sure'] else None for line in found]
    for n, start in enumerate(starts):
        if start is not None:
            continue
        before = starts[n - 1] + SHORTEST if n else 0.0
        ahead = next((k for k in range(n + 1, len(found)) if starts[k] is not None), None)
        room = starts[ahead] - SHORTEST * (ahead - n) if ahead is not None else seconds - SHORTEST * (len(found) - n)
        starts[n] = max(before, min(rough[n]['start'] + shift, room))
    lines = []
    for n, (cue, line) in enumerate(zip(rough, found)):
        after = starts[n + 1] if n + 1 < len(starts) else seconds
        end = max(line['end'] + LINGER, starts[n] + cue['end'] - cue['start']) if line['sure'] else starts[n] + cue['end'] - cue['start']
        lines.append({'text': cue['text'], 'start': round(starts[n], 3), 'end': round(max(starts[n] + 0.1, min(end, after, seconds)), 3), 'review': not line['sure'],
                      # When each word is sung, in the line's own seconds: only where it was really heard.
                      **({'words': line['words']} if line['sure'] and len(line.get('words') or []) == len(cue['text'].split()) else {})})
    return lines


def listen(song: Path, seconds: float, lines: list[str], cues: list[dict[str, Any]] | None, on_progress: Callable[..., None], should_cancel: Callable[[], bool]) -> dict[str, Any]:
    """`cues` when the lyrics came with times. The answer: cues, how much was heard, how many lines were unsure, `voice`."""
    guessed = not cues
    text = ' '.join(cue['text'] for cue in cues) if cues else ' '.join(lines)
    language, coverage, base = story.language_of(text), 1.0, 0
    if not cues:
        voice, _ = lyric_timing_service.voice_of(song, on_progress, should_cancel, 25)
        on_progress(phase='Finding the words in the song', progress=25)
        cues, coverage = sync_lyrics(voice, lines, seconds, language, lambda **values: on_progress(progress=25 + values.get('progress', 0) * 35 // 100), should_cancel, quick=True)
        base = 60
    heard = lyric_timing_service.find_lines(song, [{key: cue[key] for key in ('text', 'start', 'end', 'review') if key in cue} for cue in cues], language,
                                            lambda **values: on_progress(**{**values, **({'progress': base + values['progress'] * (100 - base) // 100} if 'progress' in values else {})}), should_cancel, guessed)
    if guessed:
        cues = [{'text': cue['text'], 'start': line['near'][0], 'end': line['near'][1]} for cue, line in zip(cues, heard['lines'])]
    ready = settled(cues, heard, seconds)
    return {'cues': ready, 'language': language, 'coverage': round(coverage, 2), 'unsure': sum(cue['review'] for cue in ready), 'voice': heard['voice']}


def plan(cues: list[dict[str, Any]], seconds: float, feel: str, who: str, canvas: str, wishes: str, use_ai: bool, where: str = 'song', count: int | None = None) -> dict[str, Any]:
    """{'bible', 'scenes': [{'start', 'lines', 'visual'}], 'by': 'ai' or 'kanaa', 'note'}. The lyrics leave this Mac only with `use_ai`."""
    language, note, by = story.language_of(' '.join(cue['text'] for cue in cues)), None, 'kanaa'
    own = story.write(cues, seconds, feel, who, wishes, language, where, count)
    if use_ai:
        from app.services.lyric_director_service import direct
        asked = ' '.join(part for part in (wishes.strip(), story.people(who, language), f'Place: {story.WHERE[where]}.' if where in story.WHERE else '', f'Mood: {story.MOODS[feel]}.') if part)
        try:
            own, by = direct([cue['text'].replace('\n', ' ') for cue in cues], len(own['scenes']), 'cinematic', canvas, asked), 'ai'
        except (ValueError, text_ai_service.NotConfigured, OSError) as problem:
            note = str(problem)
        except Exception as problem:  # noqa: BLE001 - any trouble reaching the provider: the plan made here is used.
            note = f'Could not reach the AI provider: {problem.__class__.__name__}.'
    return {'bible': own['bible'], 'by': by, 'note': note,
            'scenes': [{'start': 0.0 if not n else cues[scene['first']]['start'], 'lines': [cue['text'] for cue in cues[scene['first']:scene['end']]], 'visual': scene['visual']} for n, scene in enumerate(own['scenes'])]}


class Unfinished(ValueError):
    """Some pictures could not be made. Those that were are kept, so trying again asks only for the rest."""


def draw(name: str, scenes: list[dict[str, Any]], bible: str, canvas: str, say: Callable[[str, int], None], should_cancel: Callable[[], bool], landed: Callable[[dict[int, int]], None]) -> list[int]:
    """The media id of every scene's picture. The first one drawn shows the people and the place to the others."""
    made = {n: int(scene['media_id']) for n, scene in enumerate(scenes) if scene.get('media_id')}
    missing = [n for n in range(len(scenes)) if n not in made]
    if not missing:
        return [made[n] for n in range(len(scenes))]
    config = read_settings()
    if not config['api_key']:
        raise ValueError('Add an API key in AI settings before generating images.')
    folder, problems, total = song_folder(name), [], len(missing)

    def one(n: int, shown: Path | None) -> None:
        if should_cancel() or problems:
            return
        prompt = pictures.scene_prompt(n + 1, len(scenes), bible.rstrip('.'), f"this moment: {scenes[n]['visual'].rstrip('.')}", 'cinematic', canvas)
        size = pictures.SIZES[canvas]
        try:
            image = None
            if shown:
                try:
                    image = asyncio.run(request_image_with_references(config, prompt, size, 'medium', [shown], should_cancel))
                except NoReferences:  # A provider that cannot look at a picture still has the description of everyone.
                    pass
            image = image or asyncio.run(pictures.request_image(config, prompt, size, 'medium', should_cancel))
        except JobCancelled:
            return
        except Exception as problem:  # noqa: BLE001 - said to the person; what is made is kept.
            problems.append(str(problem) if isinstance(problem, ValueError) else 'Image generation failed. Check the provider connection and retry this scene.')
            return
        path = settings.data_dir / 'media' / f'ai-{uuid.uuid4().hex}.png'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image)
        # Paid for, so it is kept even when the making was stopped while it was on its way.
        made[n] = index_media(path, f'AI scene {n + 1}.png', folder=folder)['id']
        landed(dict(made))
        done = total - sum(k not in made for k in missing)
        if not should_cancel():
            say(f'Making the pictures, {min(total, done + 1)} of {total}', 3 + 96 * done // total)

    say(f'Making the pictures, 1 of {total}', 3)
    drawn = [n for n, scene in enumerate(scenes) if n in made and scene.get('drawn')]
    if not drawn:
        one(missing[0], None)
        drawn, missing_now = [missing[0]] if missing[0] in made else [], missing[1:]
    else:
        missing_now = missing
    shown = Path(get_media(made[drawn[0]])['absolute_path']) if drawn else None
    with ThreadPoolExecutor(AT_ONCE) as pool:
        list(pool.map(lambda n: one(n, shown), missing_now))
    if should_cancel():
        raise JobCancelled()
    if problems:
        raise Unfinished(problems[0])
    return [made[n] for n in range(len(scenes))]


def make(api: Any, helpers: Any, *, name: str, song_asset_id: str, seconds: float, cues: list[dict[str, Any]], canvas: str, scenes: list[dict[str, Any]], build: dict[str, Any],
         say: Callable[[str, int], None]) -> dict[str, Any]:
    from kanaa_mcp.lyric_builder import build_lyric_video
    say('Building your lyric video', 2)
    result = build_lyric_video(api, *helpers, **build, name=name, song_asset_id=song_asset_id, song_seconds=seconds, canvas=canvas,
                               cues=[{key: cue[key] for key in ('text', 'start', 'end', 'review') if key in cue} for cue in cues], scenes=[{'media_id': int(scene['media_id']), 'start': scene['start']} for scene in scenes],
                               progress=lambda phase, percent: say(phase, 2 + 97 * percent // 100))
    return {'project_id': result['project_id'], 'living': result.get('living')}
