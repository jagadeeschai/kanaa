"""A film's title sequence: the camera flies through dust and light past the makers' names, solid 3D letters standing in
the air, to the song's own name, and on through that into the first scene. Drawn on the GPU (native/title_sequence.swift)
once per words, look, size and first scene, as a video laid over the opening. No CPU version.

`plan` decides everything that can be decided without a GPU: where each name stands, how the camera moves, what is in
focus. One unit is a share of the frame: a thing 2 units away fills the frame's height when it is 2 units tall."""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Callable

import numpy as np

from app.core.config import settings
from app.services.job_service import JobCancelled

logger = logging.getLogger(__name__)
SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'title_sequence.swift'
FONTS = Path(__file__).resolve().parents[1] / 'assets' / 'fonts'
VERSION = 1
STYLES = ('gold', 'moon', 'ember')
SHORTEST, LONGEST = 5.0, 20.0
MOST_NAMES = 6
# How long each part takes when there is time for all of it, and the least it can be read in.
START, NAME, LEAST_NAME, TITLE = 0.5, 2.3, 1.7, 3.4
OUT = 0.9  # The last of it: through the name and out into the scene, which moves on meanwhile.
APART = 3.1  # From one name to the next.
AWAY, CLOSE, LAST = 2.75, 2.05, 0.9  # How far a name is when it is first read, when the camera hurries on, and how near the film's own name comes.
MOMENTS, MOST_MOMENTS = 24, 96  # Moments of the shutter, and points of the lens, in each frame: more when letters rush past.
SHUTTER = 0.5
LATIN = ['Avenir Next Demi Bold', 'AvenirNext-DemiBold', 'Inter-SemiBold']
TAMIL = {'label': 'Pavanam', 'name': 'Arima-Bold', 'title': 'Arima-Bold'}


def _clean(text: Any, most: int = 80) -> str:
    return ' '.join(str(text or '').split())[:most]


def fits(roles: int, seconds: float) -> int:
    """How many names there is time to read before the film's own."""
    return max(0, min(roles, MOST_NAMES, int((seconds - START - TITLE) / LEAST_NAME + 1e-6)))


def out_frames(fps: float) -> int:
    """How many of the scene's own frames are seen while the camera comes out into it."""
    return round(OUT * fps)


def rows(title: str) -> list[str]:
    """A long name in two lines of about the same length, so it stands large."""
    parts = title.split(' ')
    seen = lambda text: sum(not unicodedata.combining(c) and unicodedata.category(c) != 'Mc' for c in text)
    if len(parts) < 2 or seen(title) < 9:
        return [title]
    cut = min(range(1, len(parts)), key=lambda n: abs(seen(' '.join(parts[:n])) - seen(' '.join(parts[n:]))))
    return [' '.join(parts[:cut]), ' '.join(parts[cut:])]


def _smooth(values: np.ndarray, sigma: float) -> np.ndarray:
    reach = max(1, int(sigma * 4))
    weights = np.exp(-0.5 * (np.arange(-reach, reach + 1) / sigma) ** 2)
    return np.convolve(np.pad(values, reach, mode='reflect', reflect_type='odd'), weights / weights.sum(), 'valid')


def _step(low: float, high: float, t: np.ndarray) -> np.ndarray:
    p = np.clip((t - low) / max(1e-6, high - low), 0, 1)
    return p * p * (3 - 2 * p)


def plan(title: str, roles: list[dict], seconds: float, fps: float, width: int, height: int, style: str = 'gold') -> dict:
    """The names in the air and every frame's cameras. `roles`: {label, name} each."""
    title = _clean(title)
    people = [(_clean(role.get('label'), 40), _clean(role.get('name'))) for role in roles]
    people = [(label, name) for label, name in people if name]
    if not title:
        raise ValueError('Give the title first.')
    if style not in STYLES or not SHORTEST - 1e-6 <= seconds <= LONGEST + 1e-6:
        raise ValueError('This title sequence is not possible.')
    people = people[:fits(len(people), seconds)]
    wide = width > height * 1.2
    aspect = width / height
    room = seconds - START - TITLE
    each = min(NAME, room / len(people)) if people else 0.0
    begin = START + max(0.0, room - each * len(people)) * 0.4  # Time left over: a longer look at the dust, then at the title.
    cards: list[dict] = []
    for index, (label, name) in enumerate(people):
        side = -1 if index % 2 == 0 else 1
        lines = ([{'text': label if any('\u0b80' <= c <= '\u0bff' for c in label) else label.upper(), 'kind': 'label', 'size': 0.135}] if label else []) + [{'text': name, 'kind': 'name', 'size': 0.40}]
        at = [side * 0.86, 0.10 * side, AWAY + APART * index] if wide else [side * 0.05, 0.42 * -side, AWAY + APART * index]
        cards.append({'lines': lines, 'at': at, 'yaw': side * (-0.30 if wide else -0.16), 'wide': 1.95 if wide else 1.62 * aspect, 'tall': 0.9, 'title': False})
    far = AWAY + APART * len(people) + (0.6 if people else 0.0)
    cards.append({'lines': [{'text': row, 'kind': 'title', 'size': 0.72} for row in rows(title)], 'at': [0.0, 0.0, far], 'yaw': 0.0, 'wide': (CLOSE - 0.35) * aspect * (0.84 if wide else 0.98), 'tall': 1.15, 'title': True})

    # The camera slows as each name is read, then hurries by; the lens turns to the next name on the way.
    fine = 240
    t = np.arange(int(seconds * fine) + fine) / fine
    keys: list[tuple[float, float]] = [(0.0, -1.1)]
    for index in range(len(people)):
        start = begin + each * index
        keys += [(start + each * 0.14, APART * index), (start + each * 0.80, APART * index + AWAY - CLOSE)]
    leave = seconds - OUT
    keys += [(max(seconds - TITLE + 0.55, keys[-1][0] + 0.45), far - AWAY), (leave, far - CLOSE + 0.35), (seconds - OUT * 0.25, far + LAST), (seconds + 1.0, far + LAST + 2.4)]
    z = _smooth(np.interp(t, [key[0] for key in keys], [key[1] for key in keys]), 0.13 * fine)
    x, y, focus = np.zeros_like(t), np.zeros_like(t), np.full_like(t, far)
    for index, card in enumerate(cards):
        from_ = begin + each * index if not card['title'] else begin + each * len(people)
        until = from_ + each if not card['title'] else seconds + 2
        now = (t >= from_ - 0.08 * bool(index)) & (t < until)
        focus[now] = card['at'][2]
        if not card['title']:  # It leans a little to the side the name is on, never into its way.
            x[now], y[now] = card['at'][0] * (0.30 if wide else 0.0), card['at'][1] * (0.30 if wide else 0.12)
    if people:
        focus[t < begin] = cards[0]['at'][2]
    x, y, focus = _smooth(x, 0.32 * fine), _smooth(y, 0.32 * fine), _smooth(focus, 0.10 * fine)
    x = x + 0.035 * np.sin(t * 0.9 + 0.4)
    y = y + 0.025 * np.sin(t * 0.7 + 1.9)
    x, y = (values * (1 - _step(seconds - TITLE + 0.4, leave, t)) for values in (x, y))  # Straight through the middle of the title.
    roll = _smooth(np.gradient(x, 1 / fine), 0.2 * fine) * 0.05

    at_ = lambda values, when: float(np.interp(when, t, values))
    count = max(1, round(seconds * fps))
    frames = []
    for index in range(count):
        when = index / fps
        rush = abs(at_(z, when + 0.5 / fps) - at_(z, max(0.0, when - 0.5 / fps)))
        many = int(min(MOST_MOMENTS, max(MOMENTS, rush * 900)))
        moments = [when + SHUTTER / fps * (k / many - 0.5) for k in range(many)]
        out = float(_step(leave + OUT * 0.15, seconds - 0.10, np.array(when)))
        burst = float(np.exp(-((when - (seconds - OUT * 0.42)) / (OUT * 0.18)) ** 2))
        frames.append({'cameras': [[round(at_(values, max(0.0, moment)), 5) for values in (x, y, z, roll)] for moment in moments],
                       'focus': round(max(0.5, at_(focus, when) - at_(z, when)), 4), 'lens': 0.034 * (1 - out),
                       'light': round(0.9 * float(_step(0.0, 1.6, np.array(when))) * (1 - out), 4), 'dark': round(1 - out, 4), 'soft': round(0.045 * (1 - out) ** 2, 5),
                       'near': round(1.0 + 0.10 * (1 - out) * (0.4 + 0.6 * when / seconds), 5), 'fade': round(float(_step(0.0, 0.7, np.array(when + 1 / fps))), 4), 'burst': round(0.85 * burst, 4), 'seconds': round(when, 4), 'scene': max(0, index - (count - out_frames(fps)))})
    seed = int(hashlib.sha256(title.encode()).hexdigest()[:4], 16) / 65536
    return {'width': width, 'height': height, 'seed': seed, 'style': style, 'fonts': [str(path) for path in sorted(FONTS.glob('*.ttf'))], 'latin': LATIN, 'tamil': TAMIL,
            'cards': cards, 'frames': frames}


def scene_of(timeline: dict, at: float) -> dict:
    """The video's own pictures by themselves, for the frame the sequence comes out into: no words, no logo, and no finish,
    which is put over the whole video once more when it plays."""
    main = next(layer for layer in timeline['layers'] if layer['kind'] == 'video')
    return {'version': 2, 'format': timeline['format'], 'layers': [{key: value for key, value in main.items() if key in ('id', 'kind', 'magnetic', 'items')}]}


def scene_key(timeline: dict, at: float) -> str:
    """Names what is seen then: the clips on screen, and the video's shape."""
    items = [item for item in scene_of(timeline, at)['layers'][0]['items'] if item['start'] - 3 < at < item['start'] + (item['out'] - item['in']) / (item.get('speed') or 1) + 3]
    return hashlib.sha256(json.dumps([timeline['format'], items, round(at, 3)], sort_keys=True).encode()).hexdigest()[:16]


def target_path(title: str, roles: list[dict], seconds: float, fps: float, width: int, height: int, style: str, scene: str) -> Path:
    """`scene` names the picture it comes out into, so another picture gets its own."""
    words = [_clean(title), [[_clean(role.get('label'), 40), _clean(role.get('name'))] for role in roles]]
    ident = json.dumps([VERSION, words, round(seconds, 3), fps, width, height, style, scene], ensure_ascii=False)
    return settings.data_dir / 'media' / f'titles-{hashlib.sha256(ident.encode()).hexdigest()[:20]}.mp4'


def make(target: Path, scenes: list[Path], title: str, roles: list[dict], seconds: float, fps: float, width: int, height: int, style: str = 'gold',
         on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False) -> Path:
    """The whole sequence, coming out into `scenes`: the video's own last out_frames before that moment, at the video's size."""
    if target.is_file():
        return target
    spec = {**plan(title, roles, seconds, fps, width, height, style), 'scenes': [str(scene) for scene in scenes], 'view': [0, 0, 1, 1]}
    return film(SOURCE, spec, target, fps, 'the title sequence', on_progress, should_cancel)


def film(source: Path, spec: dict, target: Path, fps: float, what: str, on_progress: Callable[[int], None], should_cancel: Callable[[], bool]) -> Path:
    """Runs a Swift helper that draws `spec`'s frames, and writes them as a video. The memory gallery is made with it too."""
    from app.services.cutout_service import helper
    from app.services.lens_service import hardware_encoder
    width, height = spec['width'], spec['height']
    ffmpeg, temporary, size, total = shutil.which('ffmpeg'), target.with_suffix('.tmp.mp4'), width * height * 4, len(spec['frames'])
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as problems:
        words = Path(folder) / 'spec.json'
        words.write_text(json.dumps(spec, ensure_ascii=False))
        draw = subprocess.Popen([str(helper(source)), str(words)], stdout=subprocess.PIPE, stderr=problems)
        write = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{width}x{height}', '-r', f'{fps}', '-i', '-',
                                  '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', *hardware_encoder(ffmpeg, height), '-pix_fmt', 'yuv420p', '-colorspace', 'bt709',
                                  '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-movflags', '+faststart', str(temporary)], stdin=subprocess.PIPE, stderr=problems)
        assert draw.stdout and write.stdin
        done = 0
        try:
            try:
                while done < total and len(frame := draw.stdout.read(size)) == size:
                    if should_cancel():
                        raise JobCancelled()
                    write.stdin.write(frame)
                    done += 1
                    on_progress(100 * done // total)
                write.stdin.close()
            except BrokenPipeError:
                pass  # The encoder stopped; what it said is reported below.
            if draw.wait() or write.wait() or done < total or not temporary.is_file():
                problems.seek(0)
                logger.error('Could not draw %s: %s', what, problems.read()[-1500:])
                raise RuntimeError(f'Could not make {what}. See the server log for details.')
            temporary.replace(target)
        finally:
            for process in (draw, write):
                if process.poll() is None:
                    process.kill()
                    process.wait()
            draw.stdout.close()
            try:
                write.stdin.close()
            except BrokenPipeError:
                pass
            temporary.unlink(missing_ok=True)
    return target
