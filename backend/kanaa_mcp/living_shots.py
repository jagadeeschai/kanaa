"""Living pictures in a built lyric video: every picture shot on the main track, already cut on the beat and framed on
the faces (scene_motion.py), plays a made video of the camera moving through it instead of a flat pan or zoom. Gentle in
the verses, stronger in the chorus. A shot that cannot be made keeps its pan or zoom."""
from __future__ import annotations

from typing import Callable

# Made this much longer at each end, so a blend has frames to use and the camera is already moving at a cut
# (HANDLE in frontend/src/timeline/living-all.ts).
HANDLE = 0.6
VERSE, CHORUS = 0.85, 1.3  # How far the camera travels.
SECONDS = (1.0, 58.0)  # living_picture_service makes 1 to 60 s, the handles included.


def length_of(clip: dict) -> float:
    return (clip['out'] - clip['in']) / clip.get('speed', 1)


def steady(transform: dict) -> dict:
    """The framing without its pan, zoom or turn: held half way through the move, which shows no edge as the move showed
    none. A fade stays."""
    held = dict(transform)
    keys = dict(transform.get('keyframes') or {})
    for name in ('x', 'y', 'scale'):
        frames = keys.pop(name, None)
        if frames:
            held[name] = round((frames[0]['v'] + frames[-1]['v']) / 2, 4)
    keys.pop('rotation', None)
    held['rotation'] = 0
    held['keyframes'] = keys
    return held


def add(timeline: dict, is_picture: Callable[[int], bool], make: Callable[[int, float, str, float], int], chorus: list[tuple[float, float]] | None = None,
        on_shot: Callable[[int, int], None] = lambda done, total: None, like: dict | None = None) -> dict:
    """make(picture, seconds, move, strength) -> the made video's media id; it raises when that shot can't be made.
    `like`: another video's camera (song_style.py): its moves in turn, how far it travels, its dust, mist and weather.
    on_shot(done, total) is told before each. Run last, once every shot has its final size, place and length.
    Returns {'made': media ids, 'shots': how many live, 'still': how many kept their flat move, 'why': the first reason}."""
    from app.services.living_picture_service import MOVES
    from kanaa_mcp import scene_motion
    shots = [clip for clip in timeline['layers'][0]['items'] if not clip['id'].startswith('brand-intro') and SECONDS[0] <= length_of(clip) <= SECONDS[1]
             and clip.get('speed', 1) == 1 and not clip.get('cutout') and is_picture(int(clip['media_id']))]
    like = like or {}
    moves = [like['moves'][n % len(like['moves'])] for n in range(len(shots))] if like.get('moves') else scene_motion.pick(len(shots), moves=[move for move in MOVES if move != 'still'])
    verse, chorus_too = like.get('verse') or like.get('chorus') or VERSE, like.get('chorus') or like.get('verse') or CHORUS
    air = {'dust': like.get('dust', 0), 'mist': like.get('mist', 0), **({'weather': like['weather'], 'weather_amount': like.get('weather_amount', 0.6)} if like.get('weather', 'none') != 'none' else {})}
    made, still, why = [], 0, None
    for number, (clip, move) in enumerate(zip(shots, moves)):
        on_shot(number, len(shots))
        length, picture = length_of(clip), int(clip['media_id'])
        middle = clip['start'] + length / 2
        strength = chorus_too if any(a <= middle < b for a, b in chorus or []) else verse
        try:
            video = int(make(picture, round(length + HANDLE * 2, 2), move, strength))
        except Exception as problem:  # noqa: BLE001 - one bad picture never costs the person the whole build.
            if type(problem).__name__ == 'JobCancelled':
                raise
            still += 1
            why = why or str(problem)
            continue
        clip.update({'media_id': video, 'in': HANDLE, 'out': HANDLE + length, 'transform': steady(clip.get('transform') or {}),
                     'living': {'original_media_id': picture, 'move': move, 'strength': strength, **air}})
        made.append(video)
    return {'made': sorted(set(made)), 'shots': len(made), 'still': still, 'why': why}
