"""Film-style credits for the lyric video builder and the MCP tools. The templates are the editor's own code
(frontend/src/timeline/film-credits.ts, run with node), so a video made here and one dressed by hand look the same."""
from __future__ import annotations

import json
import subprocess

from kanaa_mcp.lyrics import FRONTEND

KINDS = ('whole', 'opening', 'corner', 'ending', 'rolling', 'people', 'poster')  # What a person can ask for; 'tall' is tall_version.py's.


def cameo(api, media_id: int, drawing: bool, frame: str = 'round') -> dict:
    """A photo made ready for credits (portrait_service.py): round for a person, whole for one picture."""
    made = api.post(f'/photos/{int(media_id)}/portrait', {'style': 'drawing' if drawing else 'photo', 'frame': frame})
    return {'media_id': int(made['id']), 'width': made.get('width') or 960, 'height': made.get('height') or 960}


def place(timeline: dict, details: dict, **options) -> dict:
    """{'timeline', 'shown'}: `details` {title, roles [{label, name, picture}], rights}; options as film-credits.mjs."""
    result = subprocess.run(['node', 'scripts/film-credits.mjs'], input=json.dumps({'timeline': timeline, 'details': details, **options}, ensure_ascii=False), capture_output=True, text=True, cwd=FRONTEND, timeout=60)
    if result.returncode:
        raise RuntimeError(f'Could not place the credits: {result.stderr.strip()[-400:]}')
    return json.loads(result.stdout)


NO_SEQUENCE = {'title': 'Give the title first.', 'time': 'A title sequence needs at least 5 seconds before the first words.', 'layers': 'This video has too many layers for a title sequence.'}


def sequence(api, timeline: dict, title: str, roles: list[dict], style: str = 'gold') -> tuple[dict, dict]:
    """A movie title sequence (title_sequence_service.py) made and laid over the opening: the timeline, and what was planned."""
    plan = place(timeline, {'title': title, 'roles': roles, 'rights': ''}, kind='plan-sequence', style=style)['plan']
    if isinstance(plan, str):
        raise ValueError(NO_SEQUENCE[plan])
    made = api.post('/title-sequence', {'timeline': timeline, **{key: plan[key] for key in ('title', 'roles', 'style', 'start', 'length')}})
    if made.get('job_id'):
        status = api.wait(made['job_id'], timeout=1800)
        made = status if status.get('media_id') else status['result']
    return place(timeline, {}, kind='lay-sequence', plan=plan, media_id=int(made['media_id']))['timeline'], plan


def without_strays(found: dict, photo: dict) -> dict:
    """What a frame of a moving picture shows, less the small figures its own photo doesn't have: a lantern or a post taken for
    somebody. A large one stays, since the photo's look may have missed them."""
    area = lambda box: (box[2] - box[0]) * (box[3] - box[1])
    meets = lambda a, b: a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
    people, real = found.get('people') or [], photo.get('people') or []
    if not people or not real:
        return found
    largest = max(map(area, people))
    strays = [box for box in people if area(box) < largest / 2 and not any(meets(box, other) for other in real)]
    if not strays:
        return found
    left = [box for box in people if box not in strays]
    faces = [box for box in found.get('face_boxes') or [] if not any(meets(box, stray) for stray in strays) or any(meets(box, one) for one in left)]
    main = max(left, key=area)
    return {**found, 'people': left, 'face_boxes': faces, 'x': (main[0] + main[2]) / 2, 'y': (main[1] + main[3]) / 2}


def opening_focus(api, timeline: dict) -> dict | None:
    """Where the person is in the picture the opening credits stand on, so the words go on the other side of it. None when
    that can't be told: the words then stand in the middle."""
    main = next(layer for layer in timeline['layers'] if layer['kind'] == 'video')
    clip = next((clip for clip in main['items'] if not clip['id'].startswith(('brand-intro', 'signature'))), None)
    if clip is None:
        return None
    try:
        found = api.get(f"/photos/{int(clip['media_id'])}/focus?at={clip.get('in', 0) + 1:.2f}&people=true")
        photo = (clip.get('living') or {}).get('original_media_id')
        if photo and len(found.get('people') or []) > 1:
            found = without_strays(found, api.get(f'/photos/{int(photo)}/focus?at=0.00&people=true'))
        x = found.get('x')
        boxes = {key: found[key] for key in ('people', 'face_boxes', 'width', 'height') if isinstance(found.get(key), (list, int, float))}
    except Exception:  # Only a nicer place for the words: never a reason to fail the credits.
        return None
    return {**boxes, 'x': float(x)} if isinstance(x, (int, float)) else None


def dress(api, timeline: dict, title: str, roles: list[dict], rights: str = '', *, kind: str = 'whole', rolling: bool = False, drawings: bool = False,
          picture: dict | None = None, at: float | None = None, seconds: float = 6, mark: str = 'a') -> dict:
    """Credits put into `timeline`, people's photos made ready first."""
    faces = {str(role['picture']): cameo(api, role['picture'], drawings) for role in roles if role.get('picture')} if kind in ('whole', 'ending', 'rolling', 'people') else {}
    options = {'kind': kind, 'rolling': rolling, 'pictures': faces}
    if kind in ('whole', 'opening'):
        options['focus'] = opening_focus(api, timeline)
    if kind in ('people', 'poster'):
        start = float(at or 0)
        options.update(span=[start, start + seconds], id=f'credit-{kind}-{mark}', poster=picture)
    return place(timeline, {'title': title, 'roles': roles, 'rights': rights}, **options)
