"""A release pack: everything a finished lyric video is posted with, in one folder in Downloads. The wide video, the tall
version (kanaa_mcp/tall_version.py, a project of its own), Shorts cut from the tall one, thumbnails and the words to post.

make() works through Kanaa's REST API, as the tall version does; the exports wait in the ordinary export lane. A piece that
fails is named in the result and the others are still made. Each piece lands in the folder as soon as it is finished.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from app.core.config import settings
from app.db.database import get_connection
from app.services import save_copy_service, shelf_service
from app.services.job_service import JobCancelled

logger = logging.getLogger(__name__)
PIECES = ('wide', 'tall', 'shorts', 'thumbnails', 'words')
MOST_SHORTS, THUMBNAILS = 3, 3
MEGABYTES_A_SECOND = 2.2  # Of a 1080p fast export, a little over.
SPARE = 2 * 1024 ** 3
SAME_SCENE = 0.85  # How alike two small grey pictures are when they show one scene.
# How much of the whole each piece takes, for the progress bar.
WEIGHT = {'thumbnails': 4, 'words': 3, 'wide': 35, 'tall': 45, 'shorts': 13}


def digest(timeline: dict) -> str:
    return hashlib.sha256(json.dumps(timeline, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ---- The tall version made of a video, so another pack uses it (with whatever the person fixed in it) --------------------

def _links() -> Path:
    return settings.data_dir / 'release-packs.json'


def remembered(project_id: int, source: str) -> int | None:
    """The tall project made of exactly this video, while it is still there."""
    try:
        link = json.loads(_links().read_text(encoding='utf-8')).get(str(project_id)) or {}
    except (OSError, ValueError):
        return None
    if link.get('source') != source:
        return None
    with get_connection() as conn:
        row = conn.execute('SELECT id FROM projects WHERE id=?', (link['tall'],)).fetchone()
    return int(row['id']) if row else None


def remember(project_id: int, source: str, tall: int) -> None:
    try:
        links = json.loads(_links().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        links = {}
    links[str(project_id)] = {'source': source, 'tall': tall}
    part = _links().with_suffix('.part')
    part.write_text(json.dumps(links), encoding='utf-8')
    part.replace(_links())


# ---- Thumbnails --------------------------------------------------------------------------------------------------------

def song_colour(timeline: dict) -> str:
    """The colour the opening credits give the song's name."""
    for layer in timeline['layers']:
        for item in layer['items']:
            if layer['kind'] == 'text' and item['id'] == 'credit-open-1' and item.get('color'):
                return item['color']
    return '#ffd76a'


def fingerprint(photo: int) -> Any:
    """A picture in 32 x 18 greys, to tell when two are the same scene (an edited copy, or painted). None when it can't be read."""
    import cv2
    with get_connection() as conn:
        row = conn.execute('SELECT absolute_path FROM photos WHERE id=?', (photo,)).fetchone()
    grey = cv2.imread(row['absolute_path'], cv2.IMREAD_GRAYSCALE) if row else None
    if grey is None:
        return None
    small = cv2.resize(grey, (32, 18), interpolation=cv2.INTER_AREA).astype('float32')
    return (small - small.mean()) / (small.std() + 1e-3), float(cv2.Laplacian(cv2.resize(grey, (960, 540), interpolation=cv2.INTER_AREA), cv2.CV_32F).var())


def alike(one: Any, other: Any) -> bool:
    return one is not None and other is not None and float((one[0] * other[0]).mean()) > SAME_SCENE


def best_pictures(timeline: dict, people_in: Callable[[int, float], dict | None], count: int = THUMBNAILS, look: Callable[[int], Any] = fingerprint) -> list[tuple[int, dict]]:
    """The scene photos that make the best thumbnails: a face that can be seen when small, and room beside it. Each scene
    once, in its sharpest picture."""
    main = next(layer for layer in timeline['layers'] if layer['kind'] == 'video')
    photos = []
    for clip in main['items']:
        if clip['id'].startswith(('brand-intro', 'signature', 'credit-')):
            continue
        photo = int((clip.get('living') or {}).get('original_media_id') or clip['media_id'])
        if photo not in photos:
            photos.append(photo)
    scored = []
    for order, photo in enumerate(photos):
        found = people_in(photo, 0.0)
        if not found:
            continue
        area = lambda box: (box[2] - box[0]) * (box[3] - box[1])
        face = max(map(area, found['face_boxes']), default=0.0)
        body = max(map(area, found['people']), default=0.0)
        taken = min(1.0, sum(map(area, found['people'])))
        scored.append((min(face, 0.05) * 20 + min(body, 0.3) - max(0.0, taken - 0.55), -order, photo, found))
    chosen: list[tuple[int, dict, Any]] = []
    for *_, photo, found in sorted(scored, key=lambda each: each[:2], reverse=True):
        seen = look(photo)
        same = next((n for n, each in enumerate(chosen) if alike(each[2], seen)), None)
        if same is None and len(chosen) < count:
            chosen.append((photo, found, seen))
        elif same is not None and seen[1] > chosen[same][2][1] * 1.5:
            chosen[same] = (photo, found, seen)
    return [(photo, found) for photo, found, _ in chosen]


def thumbnail(photo: int, found: dict, title: str, colour: str, measure: Callable | None = None) -> dict:
    """A one-second 1920 x 1080 timeline of the picture with the song's name large on its clear side."""
    from kanaa_mcp import clear_words
    measure = measure or clear_words.ink
    fmt = {'width': 1920, 'height': 1080, 'fps': 30}
    width, height = float(found['width']), float(found['height'])
    fit = min(fmt['width'] / width, fmt['height'] / height)
    scale = max(fmt['width'] / (width * fit), fmt['height'] / (height * fit))
    tall = height * fit / fmt['height'] * scale
    top = min((box[1] for box in found['face_boxes'] or found['people']), default=0.5)
    room = (tall - 1) / 2  # A picture taller than the frame keeps its heads, with a little air over them.
    y = min(0.5 + room, max(0.5 - room, 0.12 - (top - 0.5) * tall))
    clip = {'id': 'picture', 'media_id': photo, 'start': 0, 'in': 0, 'out': 1, 'transform': {'x': 0.5, 'y': round(y, 4), 'scale': round(scale, 4)},
            'adjust': {'brightness': 0.96, 'contrast': 1.1, 'saturation': 1.15}}
    on = lambda boxes: [box for box in (clear_words.on_frame(each, clip, 0, (width, height), fmt) for each in boxes) if box]
    people, faces = on(found['people']), on(found['face_boxes'])
    line = {'id': 'title', 'text': title, 'start': 0, 'length': 1, 'size': 20, 'style': 'shadow', 'position': 'center', 'color': colour, 'font': 'Arima', 'tamil_font': 'Arima'}
    best, line_high = None, 0.0
    for rows in (1, 2, 3):
        text = clear_words.rows_of(title, rows)
        box = measure({**line, 'text': text}, fmt) if text else None
        if box is None:
            continue
        wide, high = box[2] - box[0], box[3] - box[1]
        line_high = line_high or high  # One row's height at the measuring size.
        for share in (0.84, 0.74, 0.64, 0.54, 0.44):
            grow = min(share / wide, 0.6 / high)
            size = (wide * grow, high * grow)
            place = clear_words.spot(size, (0.5, 0.72), [(people, faces)], (0.05, 0.93))
            words = (place[0] - size[0] / 2, place[1] - size[1] / 2, place[0] + size[0] / 2, place[1] + size[1] / 2)
            # Large letters on few rows. Across someone's clothes is how such pictures are made; across a face never is.
            score = min(0.3, grow * line_high) - 0.02 * rows - 0.12 * clear_words.covered(words, people, []) - 3 * clear_words.covered(words, [], faces, 1)
            if best is None or score > best[0]:
                best = (score, text, grow, place, box)
    if best is None:
        raise ValueError('The song’s name could not be drawn.')
    _, text, grow, place, box = best
    letters = min(100, max(12, int(20 * grow)))
    more = 20 * grow / letters  # Past the largest letters, the title itself is enlarged.
    off = lambda n: ((box[n] + box[n + 2]) / 2 - 0.5) * grow
    line.update(text=text, size=letters, transform={'x': round(place[0] - off(0), 4), 'y': round(place[1] - off(1), 4), 'scale': round(more, 4)})
    return {'version': 2, 'format': fmt, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [clip]}, {'id': 'words', 'kind': 'text', 'items': [line]}]}


def draw_thumbnail(timeline: dict, target: Path, should_cancel: Callable[[], bool]) -> None:
    """The timeline's own render (the GPU engine), its middle frame kept as a JPEG that YouTube takes (under 2 MB)."""
    import subprocess
    import tempfile
    from app.api.timeline_routes import media_facts, resolve_audio_asset
    from app.services.timeline_schema import Timeline
    from app.services.timeline_service import render_timeline
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.thumbnail-') as folder:
        video, picture = Path(folder) / 'one.mp4', Path(folder) / 'one.jpg'
        render_timeline(Timeline.model_validate(timeline), media_facts, resolve_audio_asset, video, lambda progress: None, should_cancel, require_gpu=True)
        for quality in ('2', '4', '7', '12'):
            subprocess.run([shutil.which('ffmpeg') or 'ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', '0.5', '-i', str(video), '-frames:v', '1', '-q:v', quality, str(picture)], check=True, capture_output=True, timeout=60)
            if picture.stat().st_size < 2_000_000:
                break
        shutil.move(picture, target)


# ---- The words -----------------------------------------------------------------------------------------------------------

def words_file(title: str, plain: dict, written: dict[str, dict]) -> str:
    """Post words.txt: what the AI wrote in each language when it was asked, else what the project itself says."""
    parts = []
    for language, heading in (('ta', 'தமிழ்'), ('en', 'ENGLISH')):
        if post := written.get(language) or plain.get(language):
            parts.append('\n'.join([f'===== {heading} =====', '', 'TITLE', post['title'], '', 'DESCRIPTION', post['description'], *([plain['credits']] if plain.get('credits') else []), '', 'HASHTAGS', ' '.join(post['hashtags'])]))
    return '\n\n\n'.join(parts or [title]) + '\n'


# ---- The pack ------------------------------------------------------------------------------------------------------------

def folder_name(title: str) -> str:
    return save_copy_service.safe_name(title)[:80].strip(' .') or 'Song'


def space_needed(seconds: float, shorts: list, pieces: set[str]) -> int:
    whole = seconds * (('wide' in pieces) + ('tall' in pieces))
    return int((whole + (sum(end - start for start, end in shorts) if 'shorts' in pieces else 0)) * MEGABYTES_A_SECOND * 1e6) + SPARE


def finished_export(project_id: int, timeline: dict) -> dict | None:
    """An export of exactly this, still on this Mac: it is used instead of making it again."""
    from app.services.export_batch_service import _finished_export
    from app.services.timeline_schema import Timeline
    with get_connection() as conn:
        project = conn.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
    try:
        saved = Timeline.model_validate(json.loads(project['recipe'])).model_dump(by_alias=True, mode='json')
    except (TypeError, ValueError):
        return None
    media = _finished_export(project) if saved == timeline else None
    return dict(media) if media else None


def make(api, project_id: int, timeline: dict, *, title: str, pieces: set[str], shorts: list[tuple[float, float]], plain: dict, summary: dict | None,
         say: Callable[[str, int], None], should_cancel: Callable[[], bool], root: Path | None = None, landed: Callable[[Path, list[str]], None] = lambda folder, files: None) -> dict:
    """`plain`: the words the project itself gives (a post in ta and en, credits, captions). `summary`: what the AI may
    read to write better ones; none when it was not asked. `landed` hears of each file, so a stopped pack can still be shown."""
    from kanaa_mcp import clear_words, tall_version
    root = root or Path.home() / 'Downloads'
    root.mkdir(parents=True, exist_ok=True)
    folder = save_copy_service.free_name(root, folder_name(title) + ' – release')
    folder.mkdir()
    made: list[str] = []
    problems: list[dict[str, str]] = []
    total, done = sum(WEIGHT[piece] for piece in pieces), 0.0

    def add(name: str) -> None:
        made.append(name)
        landed(folder, list(made))

    def step(piece: str, phase: str, share: float) -> None:
        say(phase, min(99, int(100 * (done + WEIGHT[piece] * share) / total)))

    def exported(path: str, body: dict, tell: Callable[[int], None]) -> dict:
        job = api.post(path, body)['job_id']
        while True:
            status = api.get(f'/jobs/{job}/status')
            if status.get('status') in ('done', 'failed', 'cancelled'):
                break
            if should_cancel():
                api.post(f'/jobs/{job}/cancel')
                raise JobCancelled()
            tell(int(status.get('progress') or 0))
            time.sleep(0.5)
        if status['status'] != 'done':
            raise ValueError(status.get('error') or 'The export did not finish.')
        with get_connection() as conn:
            return dict(conn.execute('SELECT * FROM photos WHERE id=?', (status['output_photo_id'],)).fetchone())

    def keep(media: dict, filename: str) -> None:
        add(save_copy_service.save_copy(Path(media['absolute_path']), filename, folder).name)
        shelf_service.mark_downloaded(media['id'])

    def attempt(piece: str, work: Callable[[], None]) -> None:
        nonlocal done
        if piece not in pieces:
            return
        try:
            work()
        except JobCancelled:
            raise
        except Exception as problem:  # noqa: BLE001 - the other pieces are still worth having.
            logger.exception('Release pack: %s', piece)
            problems.append({'piece': piece, 'why': str(problem).removeprefix('Kanaa said: ')})
        done += WEIGHT[piece]

    def thumbnails() -> None:
        step('thumbnails', 'Choosing pictures for the thumbnails', 0)
        chosen = best_pictures(timeline, clear_words.finder(api))
        if not chosen:
            raise ValueError('No picture in this video could be used for a thumbnail.')
        for number, (photo, found) in enumerate(chosen, 1):
            step('thumbnails', 'Drawing the thumbnails', number / (len(chosen) + 1))
            name = f'Thumbnail {number}.jpg'
            draw_thumbnail(thumbnail(photo, found, title, song_colour(timeline)), folder / name, should_cancel)
            add(name)

    def words() -> None:
        written: dict[str, dict] = {}
        for number, language in enumerate(('ta', 'en') if summary else ()):
            step('words', 'Writing the words to post', number / 2)
            try:
                written[language] = api.post('/ai/describe', {'project': summary, 'language': language})
            except Exception as problem:  # noqa: BLE001 - the project's own words are still there.
                problems.append({'piece': 'ai', 'why': str(problem).removeprefix('Kanaa said: ')})
                break
        (folder / 'Post words.txt').write_text(words_file(title, plain, written), encoding='utf-8')
        add('Post words.txt')
        for track in plain.get('captions') or []:
            name = save_copy_service.safe_name(f"Captions - {'Tamil' if track['language'] == 'ta' else 'English'}.srt")
            (folder / name).write_text(track['srt'], encoding='utf-8')
            add(name)

    def wide() -> None:
        step('wide', 'Making the wide video', 0)
        media = finished_export(project_id, timeline) or exported(f'/projects/{project_id}/export', timeline, lambda percent: step('wide', 'Making the wide video', percent / 100))
        keep(media, f'{title} - Wide.mp4')

    standing: dict[str, Any] = {}

    def tall_project() -> tuple[int, dict]:
        """The tall version as a project, made once for the tall video and the Shorts."""
        if 'why' in standing:
            raise ValueError(standing['why'])
        if 'id' not in standing:
            piece = 'tall' if 'tall' in pieces else 'shorts'
            source = digest(timeline)
            found = remembered(project_id, source)
            if found is None:
                try:
                    result = tall_version.create(api, project_id, timeline, lambda phase, percent: step(piece, phase, percent / 200))
                except JobCancelled:
                    raise
                except Exception as problem:
                    standing['why'] = str(problem)
                    raise
                found = result['project_id']
                remember(project_id, source, found)
            standing.update(id=found, timeline=api.get(f'/projects/{found}')['recipe'])
        return standing['id'], standing['timeline']

    def tall() -> None:
        identifier, recipe = tall_project()
        media = finished_export(identifier, recipe) or exported(f'/projects/{identifier}/export', recipe, lambda percent: step('tall', 'Making the tall video', 0.5 + percent / 200))
        keep(media, f'{title} - Tall.mp4')

    def short_pieces() -> None:
        identifier, recipe = tall_project()
        for number, (start, end) in enumerate(shorts, 1):
            tell = lambda percent, number=number: step('shorts', f'Making the Shorts, {number} of {len(shorts)}', (number - 1 + percent / 100) / len(shorts))
            tell(0)
            keep(exported(f'/projects/{identifier}/export-short', {'timeline': recipe, 'start': start, 'end': end}, tell), f'{title} - Short {number}.mp4')

    # The quick ones first: they are in the folder while the videos are made.
    for piece, work in (('thumbnails', thumbnails), ('words', words), ('wide', wide), ('tall', tall), ('shorts', short_pieces)):
        try:
            if should_cancel():
                raise JobCancelled()
            attempt(piece, work)
        except JobCancelled:
            if not any(folder.iterdir()):
                folder.rmdir()
            raise
    if not made:
        folder.rmdir()
        raise ValueError(problems[0]['why'] if problems else 'Nothing was made.')
    return {'folder': str(folder), 'folder_name': folder.name, 'files': made, 'problems': problems, 'tall_project_id': standing.get('id')}
