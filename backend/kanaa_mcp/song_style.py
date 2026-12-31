"""Same style as...: what a finished lyric video looks like, read from its timeline and laid on a new song's video.

read: the letters, where the lines sit and how they come in, how the pictures follow each other, how the camera moves,
the lights, the colour of the whole video and its kind of credits. Small JSON, so it can be saved under a name.
choices + dress_words + dress_pictures: the lyric builder (lyric_builder.py) builds as always and these take the place of
the house style. Nothing that belongs to the old song goes along: its words, times, pictures, names, a line moved by hand
to one spot, a title card, a picture dimmed behind credits, or a pulse on the beat."""
from __future__ import annotations

import copy
import json
from collections import Counter
from statistics import median
from typing import Any, Callable, Iterable

from kanaa_mcp import scene_motion
from kanaa_mcp.lyrics import HOUSE_GLIDE, LOOKS, _two_lines, length_of

VERSION = 1
LETTERS = ('font', 'tamil_font', 'color', 'style', 'align', 'band_color', 'word_colors', 'spacing', 'glint', 'fill', 'depth')
TOUCHES = ('transition_in', 'enter', 'exit', 'dreamy_glow', 'old_film', 'signal_damage', 'lens_surface', 'colour_splash', 'tone_grade', 'mirror', 'zoom_blur', 'tilt_shift', 'wheels')
WHOLE = ('finish', 'lut', 'lut_amount', 'shutter_blur', 'feel')  # Of the timeline itself.
NOT_SCENES = ('brand-intro', 'credit-', 'signature')
NOT_LINES = ('opening-', 'closing-', 'credit-', 'signature')
MOST = 24  # So many lines or shots say how a video goes; after them it starts again.
GLIDE = 1.5  # A line that has come to rest by now glided in; one that moves for longer was moved by hand.
FEWEST_LINES = 4
PLAIN = {'brightness': 1, 'contrast': 1, 'saturation': 1, 'gamma': 1, 'temperature': 1, 'tint': 1}  # Colours left as they are.
QUICK = 12.0  # Seconds: a video whose pictures change sooner than this is cut into shots.
VERSE, CHORUS = (5.0, 14.0), (3.5, 10.0)  # The quickest and slowest its shots are followed.
FEELS = {'calm': 'calm', 'romantic': 'romantic', 'grand': 'energetic', 'lively': 'energetic'}


class NoStyle(ValueError):
    """This video has no lyrics to read a style from."""


def _key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def usual(values: Iterable[Any]) -> tuple[Any, float]:
    """The value most of them have, and what share does."""
    values = list(values)
    if not values:
        return None, 0.0
    first, count = Counter(map(_key, values)).most_common(1)[0]
    return copy.deepcopy(next(value for value in values if _key(value) == first)), count / len(values)


def pattern(values: list[Any]) -> list[Any]:
    """How they follow each other, to be gone through again and again: one when nearly all are alike, the shortest round
    that repeats, else the first of them as they come."""
    if not values:
        return []
    one, share = usual(values)
    if share >= 0.7:
        return [one]
    keys = list(map(_key, values))
    for period in range(2, min(12, len(keys) // 2) + 1):
        if sum(key == keys[n % period] for n, key in enumerate(keys)) >= 0.85 * len(keys):
            return copy.deepcopy(values[:period])
    return copy.deepcopy(values[:MOST])


def moves(values: list[dict | None]) -> list[dict | None]:
    """The pattern of entrances or exits, whatever time each took: a short line hurries, so the usual time stands for all."""
    names = [value and value['preset'] for value in values]
    took = {name: round(median(value['duration'] for value in values if value and value['preset'] == name), 2) for name in set(names) - {None}}
    return [name and {'preset': name, 'duration': took[name]} for name in pattern(names)]


def lyric_lines(timeline: dict) -> list[dict]:
    """The song's own lines; not the titles, credits and graphics that may share their layers."""
    return sorted((item for layer in timeline['layers'] if layer['kind'] == 'text' for item in layer['items']
                   if (item['id'].startswith('lyric-line') or layer['id'] in ('lyric-titles', 'lyrics-answer')) and not item['id'].startswith(NOT_LINES)
                   and not any(item.get(key) for key in ('layout', 'graphic', 'knockout', 'design', 'subtitle'))), key=lambda item: item['start'])


def scenes_of(timeline: dict) -> list[dict]:
    main = next((layer for layer in timeline['layers'] if layer['kind'] == 'video'), {'items': []})
    return sorted((clip for clip in main['items'] if not clip['id'].startswith(NOT_SCENES)), key=lambda clip: clip['start'])


def picture_of(clip: dict) -> int:
    for link in ('living', 'popout'):
        if clip.get(link):
            return int(clip[link]['original_media_id'])
    return int(clip['media_id'])


def _keys(line: dict, name: str) -> list[dict]:
    return ((line.get('transform') or {}).get('keyframes') or {}).get(name) or []


def _rest(line: dict) -> tuple[float, float, str] | None:
    """Where the line stands once it is in, and None for one that keeps moving."""
    place = []
    for name in ('x', 'y'):
        keys = _keys(line, name)
        if len(keys) > 1 and keys[-1]['t'] > GLIDE:
            return None
        place.append(round(keys[-1]['v'] if keys else (line.get('transform') or {}).get(name, 0.5), 2))
    return place[0], place[1], line.get('position', 'bottom')


def _in(spans: list[tuple[float, float]], item: dict) -> int | None:
    """Which return of the chorus (0 the first) the middle of this clip is in."""
    middle = item['start'] + length_of(item) / 2
    return next((number for number, (a, b) in enumerate(spans) if a <= middle < b), None)


def _words(timeline: dict) -> dict:
    from kanaa_mcp.clear_words import TALL_SIZE, is_tall
    lines = lyric_lines(timeline)
    if len(lines) < FEWEST_LINES:
        raise NoStyle('This video has no lyrics to take a style from.')
    letters, _ = usual({key: line.get(key) for key in LETTERS} for line in lines)
    if (letters.get('fill') or {}).get('kind') == 'picture':  # The old song's own picture.
        letters['fill'] = None
    alike = [line for line in lines if all(line.get(key) == letters[key] for key in ('font', 'color', 'style'))] or lines
    scale, size = usual((line.get('transform') or {}).get('scale', 1) for line in alike)[0], usual(line.get('size', 44) for line in alike)[0]
    if is_tall(timeline['format']):  # Its lines were made larger for a phone; a new tall video does so again.
        size, scale = max(20, round(size * scale / TALL_SIZE)), 1
    places = [_rest(line) for line in lines]
    counted = Counter(place for place in places if place)
    kept = [place for place in dict.fromkeys(places) if place and counted[place] >= max(3, 0.12 * len(lines))]
    glides = [line for line in lines if len(_keys(line, 'x')) > 1 and _keys(line, 'x')[-1]['t'] <= GLIDE]
    glide = None
    if len(glides) >= 0.4 * len(lines):
        start, share = usual([round(_keys(line, 'x')[0]['v'], 2), round((_keys(line, 'y') or [{'v': 0.5}])[0]['v'], 2)] for line in glides)
        glide = {'from': start if share >= 0.5 else [0.5, 0.5], 'seconds': usual(round(_keys(line, 'x')[-1]['t'], 3) for line in glides)[0]}
    long = [line['text'] for line in lines if len(line['text']) >= 16]
    lit = [line['karaoke'] for line in lines if line.get('karaoke')]
    return {'letters': {key: value for key, value in letters.items() if value not in (None, False, 0)}, 'size': int(size), 'scale': round(float(scale), 3),
            # In turn, in the order first seen. None: they were moved clear of people one by one, so they say nothing.
            'places': [list(place) for place in kept] or None, 'glide': glide,
            'two_lines': bool(long) and sum('\n' in text for text in long) >= 0.4 * len(long),
            'enter': moves([line.get('enter') for line in lines]), 'exit': moves([line.get('exit') for line in lines]),
            'karaoke': {'color': usual(each.get('color', '#ffd54a') for each in lit)[0], 'glow': bool(usual(bool(each.get('glow')) for each in lit)[0])} if len(lit) >= 0.5 * len(lines) else None}


def _pictures(timeline: dict, name_of: Callable[[int], str]) -> dict:
    lines, clips = lyric_lines(timeline), scenes_of(timeline)
    if not clips:
        raise NoStyle('This video has no pictures to take a style from.')
    spans = scene_motion.chorus_spans(lines)
    names = [name_of(picture_of(clip)) for clip in clips]
    photo = [name.split(' (')[0].rsplit('.', 1)[0] for name in names]  # A painting or a cut-out of a picture is that picture still.
    for style in scene_motion.PAINTS:
        photo = [name.split(f' {style}')[0] for name in photo]
    fresh = [n for n in range(1, len(clips)) if photo[n] != photo[n - 1]]
    again = [n for n in range(1, len(clips)) if photo[n] == photo[n - 1]]
    often = Counter((key, _key(clip[key])) for clip in clips for key in TOUCHES if clip.get(key))

    def touches(shown: list[int]) -> list[dict]:
        # Among many, a touch used once was for that one moment.
        return [{key: copy.deepcopy(clips[n][key]) for key in TOUCHES if clips[n].get(key) and (often[key, _key(clips[n][key])] > 1 or len(shown) < 4 and key == 'transition_in')} for n in shown]
    looks: dict[int | None, list[str]] = {}
    for clip in clips:
        looks.setdefault(_in(spans, clip), []).append(clip.get('look') or 'none')
    adjust, share = usual({key: value for key, value in (clip.get('adjust') or {}).items() if value != PLAIN.get(key, 0)} for clip in clips)
    living = [clip for clip in clips if clip.get('living')]
    weather = usual(clip['living'].get('weather', 'none') for clip in living)[0] or 'none'
    made3d = sum(name_of(int(clip['media_id'])).endswith(' 3D.mp4') for clip in clips)

    def strength(chorus: bool) -> float | None:
        found = [clip['living'].get('strength', 1) for clip in living if (_in(spans, clip) is not None) == chorus]
        return round(median(found), 2) if found else None

    def shot(chorus: bool) -> float | None:
        found = [length_of(clip) for clip in clips if (_in(spans, clip) is not None) == chorus]
        return round(median(found), 1) if len(found) > 1 else None
    layers = {layer.get('id') for layer in timeline['layers'] if layer['items']}
    return {'scene': pattern(touches(fresh)), 'shot': pattern(touches(again)),
            'last': {key: copy.deepcopy(clips[-1][key]) for key in ('exit', 'echo') if clips[-1].get(key)}, 'shots': len(again) >= 0.25 * len(clips) or median(map(length_of, clips)) < QUICK, 'verse_shot': shot(False), 'chorus_shot': shot(True),
            'look': {'verse': usual(looks.get(None, ['none']))[0], 'chorus': [usual(looks.get(n, ['none']))[0] for n in range(len(spans))]},
            'adjust': adjust if adjust and share >= 0.5 and adjust.get('brightness', 1) >= 0.7 else None,
            'painted': any(f' {style}' in name for name in names for style in scene_motion.PAINTS),
            'living': {'moves': [clip['living']['move'] for clip in living][:MOST], 'verse': strength(False), 'chorus': strength(True), 'dust': usual(clip['living'].get('dust', 0) for clip in living)[0] or 0,
                       'mist': usual(clip['living'].get('mist', 0) for clip in living)[0] or 0,
                       'weather': weather, 'weather_amount': usual(clip['living'].get('weather_amount', 0) for clip in living if clip['living'].get('weather', 'none') == weather)[0] or 0} if len(living) >= 0.3 * len(clips) else {'moves': []} if made3d >= 0.3 * len(clips) else None,
            'picture_lights': 'lyric-picture-lights' in layers}


def _lights(timeline: dict, name_of: Callable[[int], str]) -> dict | None:
    from app.services.effect_service import EFFECTS
    known = {f'{effect.label}.mp4': effect.id for effect in EFFECTS}
    found = sorted(((clip['start'], known[name_of(int(clip['media_id']))], (clip.get('transform') or {}).get('opacity', 1), layer['blend']) for layer in timeline['layers']
                    if layer['kind'] == 'video' and layer.get('blend') in ('screen', 'lighten', 'add') and layer.get('id') != 'house-title-shine' for clip in layer['items'] if name_of(int(clip['media_id'])) in known), key=lambda each: each[0])
    if not found:
        return None
    return {'effects': list(dict.fromkeys(effect for _, effect, _, _ in found))[:8], 'opacity': round(median(each[2] for each in found), 2), 'blend': usual(each[3] for each in found)[0]}


def read(timeline: dict, name_of: Callable[[int], str]) -> dict:
    """The style of a lyric video. name_of(media id) -> its file's name, '' when it is gone. Raises NoStyle."""
    words, pictures, lights = _words(timeline), _pictures(timeline, name_of), _lights(timeline, name_of)
    ids = [item['id'] for layer in timeline['layers'] for item in layer['items']]
    songs = [item.get('fade_out', 0) for layer in timeline['layers'] if layer['kind'] == 'audio' and not layer['id'].startswith('effect-sounds') for item in layer['items']]
    entrances = {(each or {}).get('preset') for each in words['enter']}
    near = max(LOOKS, key=lambda look: (len(set(LOOKS[look]['light']) & set((lights or {}).get('effects', []))), len(entrances & set(LOOKS[look]['enter'])), look == 'romantic'))
    return {'version': VERSION, 'mood': FEELS.get(timeline.get('feel') or '', near), 'words': words, 'pictures': pictures, 'lights': lights,
            'whole': {key: copy.deepcopy(timeline[key]) for key in WHOLE if timeline.get(key) not in (None, False)},
            'credits': {'rolling': any(each.startswith('credit-roll-') for each in ids), 'brand_intro': any(each.startswith('brand-intro') for each in ids)}, 'song_fade': max(songs, default=0)}


def choices(style: dict) -> dict:
    """What the lyric builder is asked for, so it makes the parts this style has and none it hasn't."""
    pictures, lit = style['pictures'], style['pictures']['picture_lights']
    return {'look': style['mood'], 'lights': bool(style['lights']), 'shots': pictures['shots'], 'painted': pictures['painted'] and pictures['shots'], 'living': pictures['living'] is not None,
            'night_sky': lit, 'lamp_glow': lit, 'karaoke': bool(style['words']['karaoke']), 'credit_ending': 'rolling' if style['credits']['rolling'] else 'still', 'house_style': False, 'lyric_motion': 'plain'}


def pace(style: dict) -> tuple[float, float]:
    """Seconds a shot lasts in a verse and in the chorus (scene_motion.cut_lengths)."""
    slow, quick = style['pictures']['verse_shot'], style['pictures']['chorus_shot']
    slow = slow or quick or scene_motion.VERSE_SHOT
    return min(VERSE[1], max(VERSE[0], slow)), min(CHORUS[1], max(CHORUS[0], quick or slow))


def _turn(values: list[Any], n: int) -> Any:
    return copy.deepcopy(values[n % len(values)]) if values else None


def dress_words(timeline: dict, style: dict) -> None:
    """The lines in the style's letters, places and entrances. Lines that answer each other from two places are on two
    layers, as in the house style."""
    words, lines = style['words'], lyric_lines(timeline)
    layer = next((layer for layer in timeline['layers'] if any(item is lines[0] for item in layer['items'])), None) if lines else None
    if layer is None:
        return
    places = words['places'] or ([[*HOUSE_GLIDE[1], 'bottom'], [*HOUSE_GLIDE[0], 'bottom']] if words['glide'] else [[0.5, 0.5, 'bottom']])
    answer = {'id': 'lyrics-answer', 'kind': 'text', 'name': 'Lyrics (answer)', 'ripple': False, 'items': []}
    whole = {**words['letters'], 'size': words['size'], **{key: words[key][0] for key in ('enter', 'exit') if len(words[key]) == 1 and words[key][0]}}
    for n, line in enumerate(lines):
        for key in (*LETTERS, 'enter', 'exit'):
            line.pop(key, None)
        x, y, position = _turn(places, n)
        line.update(copy.deepcopy(words['letters']), size=words['size'], position=position, text=_two_lines(line['text']) if words['two_lines'] else ' '.join(line['text'].split()))
        for key, share in (('enter', 1 / 3), ('exit', 1 / 4)):
            move = _turn(words[key], n)
            if move:
                line[key] = {**move, 'duration': round(max(0.1, min(move.get('duration', 0.5), line['length'] * share)), 2)}
        line['own'] = [key for key in ('enter', 'exit') if len(words[key]) > 1]  # Not the layer's: the next line has another.
        keys = {}
        if words['glide']:
            seconds = round(min(words['glide']['seconds'], line['length'] / 2), 3)
            keys = {name: [{'t': 0, 'v': begin, 'ease': 'linear'}, {'t': seconds, 'v': rest, 'ease': 'linear'}] for name, begin, rest in zip(('x', 'y'), words['glide']['from'], (x, y)) if begin != rest}
        line['transform'] = {'x': x, 'y': y, 'scale': words['scale'], 'opacity': 1, 'rotation': 0, 'keyframes': keys}
        if len(places) > 1 and n % 2:
            layer['items'].remove(line)
            answer['items'].append(line)
    for each in (layer, answer):
        each['style'] = copy.deepcopy(whole)
    if answer['items']:
        timeline['layers'].insert(timeline['layers'].index(layer) + 1, answer)


def light_karaoke(timeline: dict, style: dict, cues: list[dict] | None = None) -> None:
    from kanaa_mcp import lyric_touches
    karaoke = style['words']['karaoke']
    lyric_touches.karaoke(timeline, karaoke['color'], cues)
    if karaoke['glow']:
        for line in lyric_lines(timeline):
            line['karaoke']['glow'] = True


def dress_pictures(timeline: dict, style: dict) -> None:
    """How each picture comes in and what lies on it, the colour of the verses and of each return of the chorus, the
    lights, and what covers the whole video."""
    pictures, clips = style['pictures'], scenes_of(timeline)
    spans = scene_motion.chorus_spans(lyric_lines(timeline))
    turns = {'scene': 0, 'shot': 0}
    scene = lambda clip: '-'.join(clip['id'].split('-')[:3])  # Shots of one scene are lyric-scene-3, lyric-scene-3-2...
    for n, clip in enumerate(clips):
        for key in (*TOUCHES, 'echo'):
            clip.pop(key, None)
        if n:
            kind = 'shot' if scene(clip) == scene(clips[n - 1]) else 'scene'
            clip.update(_turn(pictures[kind] or pictures['scene'], turns[kind]) or {})
            turns[kind] += 1
        chorus, looks = _in(spans, clip), pictures['look']
        clip['look'] = looks['chorus'][min(chorus, len(looks['chorus']) - 1)] if chorus is not None and looks['chorus'] else looks['verse']
        if pictures['adjust']:
            clip['adjust'] = {**(clip.get('adjust') or {}), **pictures['adjust']}
        short = length_of(clip) / 2  # A quick shot can't take a long way in.
        for key in ('transition_in', 'enter', 'exit'):
            if clip.get(key):
                clip[key]['duration'] = round(max(0.1, min(clip[key].get('duration', 0.5), short)), 2)
    if clips:
        clips[-1].update(copy.deepcopy(pictures['last']))
    timeline.update(copy.deepcopy(style['whole']))
    for layer in timeline['layers']:
        if layer.get('id') == 'lyric-light' and style['lights']:
            layer['blend'] = style['lights']['blend']
            for clip in layer['items']:
                clip['transform']['opacity'] = style['lights']['opacity']
        for sound in layer['items'] if layer['kind'] == 'audio' else []:
            sound['fade_out'] = max(sound.get('fade_out', 0), style['song_fade'])
