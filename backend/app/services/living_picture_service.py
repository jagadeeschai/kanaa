"""Living pictures: a still picture becomes a shot in which the camera really moves past what stands in front.

Three layers are made from the picture once and kept: people (found by Vision), what else stands out of the scene by its
depth (trees, pillars, rocks), and the scene itself, each filled in behind the one before on this Mac (LaMa) and each with
its own nearness (Depth Anything V2 Small). People have a layer to themselves, their nearness almost flat, because a face
that shares one with the pillar beside it is pulled out of shape as the camera moves. native/living_render.swift then
moves a camera past them on the GPU, with mist and dust in the depth between, so another move takes only seconds.

There is no CPU version: every Mac Kanaa runs on has the GPU. The lyric screen's 3D glide (depth_motion_service) uses
the same layers and keeps its older one-layer warp only for when these can't be made.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import struct
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

import numpy as np

from app.core.config import settings
from app.services import depth_motion_service, local_fill
from app.services.cutout_service import SOURCE as PERSON_FINDER, helper
from app.services.job_service import JobCancelled

logger = logging.getLogger(__name__)
RENDERER = Path(__file__).resolve().parents[2] / 'native' / 'living_render.swift'
VERSION = 2  # Of the finished videos.
LAYERS = 2  # Of the saved layers.
SIDES = (2560, 2560)  # The video's long side, least and most: a close shot shows half of it, so 1920 looked soft.
DEPTH_SIDE = 770  # The depth model's long side here: finer than the glide's 518, so outlines sit closer.
STANDS_OUT = 0.10  # How much nearer than the scene beside it a thing must be to go in front.
MIN_AREA = 0.0015
FAR = 0.18  # The farthest scene still moves this share of the nearest thing's move.
FPS = (24, 25, 30, 50, 60)
STRENGTH = (0.3, 1.6)
SECONDS = (1.0, 60.0)
# Each move, end to end, for the nearest thing: across and up (shares of the picture), nearer (share of its size).
# Orbits turn around the people, who stay put while the scene swings behind them.
MOVES = {
    'orbit-right': {'across': 0.075, 'zoom': 0.05, 'orbit': True},
    'orbit-left': {'across': -0.075, 'zoom': 0.05, 'orbit': True},
    'push-in': {'zoom': 0.22},
    'pull-out': {'zoom': 0.22, 'back': True},
    'drift-right': {'across': 0.07, 'zoom': 0.04},
    'drift-left': {'across': -0.07, 'zoom': 0.04},
    'rise': {'up': 0.07, 'zoom': 0.05},
}
_making = threading.Lock()  # One picture's layers at a time: two at once fight for the processor and take far longer.


def available() -> bool:
    return depth_motion_service.available() and local_fill.available()


def nearness(rgb: np.ndarray) -> np.ndarray:
    import cv2
    near = depth_motion_service.depth_of(rgb, DEPTH_SIDE)
    guide = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    return np.clip(cv2.ximgproc.guidedFilter(guide, near, max(4, round(max(near.shape) / 200)), 1e-4), 0, 1)


def people(rgb: np.ndarray) -> np.ndarray:
    height, width = rgb.shape[:2]
    out = subprocess.run([str(helper(PERSON_FINDER)), str(width), str(height)], input=rgb.tobytes(), capture_output=True, timeout=120).stdout
    return np.frombuffer(out, np.uint8).reshape(height, width).astype(np.float32) / 255 if len(out) == width * height else np.zeros((height, width), np.float32)


def edged(rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """A mask drawn to the picture's own outlines (hair, leaves), with a narrow soft edge."""
    import cv2
    guide = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    return np.clip((cv2.ximgproc.guidedFilter(guide, mask, max(3, round(max(mask.shape) / 300)), 1e-4) - 0.15) / 0.7, 0, 1)


def standing(near: np.ndarray) -> np.ndarray:
    """Where the picture is clearly nearer than the scene beside it."""
    import cv2
    height, width = near.shape
    small = cv2.resize(near, (max(1, width // 8), max(1, height // 8)), interpolation=cv2.INTER_AREA)
    side = max(3, round(max(small.shape) * 0.24) | 1)  # The scene beside a thing: the farthest nearby, smoothed.
    beside = cv2.GaussianBlur(cv2.erode(small, np.ones((1, side), np.uint8)), (0, 0), side / 6)
    beside = cv2.resize(beside, (width, height), interpolation=cv2.INTER_LINEAR)
    return near - beside > STANDS_OUT


def whole_people(near: np.ndarray, found: np.ndarray) -> np.ndarray:
    """People as Vision found them, with what it missed: whatever joins them, stands out and is as near as they are
    (an arm against a bright valley, the edge of dark hair)."""
    import cv2
    core = cv2.erode(found.astype(np.uint8), disc(max(near.shape) / 640)) > 0
    if not core.any():
        return found
    beside = cv2.dilate(found.astype(np.uint8), disc(max(near.shape) * 0.03)) > 0
    joined = found | (beside & standing(near) & (np.abs(near - spread(near, core)) < 0.09))
    joined = cv2.morphologyEx(joined.astype(np.uint8), cv2.MORPH_CLOSE, disc(max(near.shape) / 480))
    _, labels = cv2.connectedComponents(joined, connectivity=8)
    return np.isin(labels, np.unique(labels[core])) & (joined > 0)


def people_edge(seen: np.ndarray, whole: np.ndarray) -> np.ndarray:
    """How much of each pixel is a person: Vision's own soft outline, which has the hair and the line of a face, with
    whatever `whole_people` added only well inside its shape. Redrawing the outline from the picture's brightness
    smeared a face into a night sky as dark as the skin."""
    import cv2
    unit = max(seen.shape) / 1920
    fine = np.clip((seen - 0.08) / 0.84, 0, 1)
    inside = cv2.erode(whole.astype(np.uint8), disc(6 * unit)).astype(np.float32)
    return np.maximum(fine, cv2.GaussianBlur(inside, (0, 0), 1.2 * unit)).astype(np.float32)


def things_of(rgb: np.ndarray, near: np.ndarray) -> np.ndarray:
    """How much of each pixel is a standing thing, 0..1: whatever is clearly nearer than the scene around it."""
    import cv2
    height, width = near.shape
    on = standing(near).astype(np.uint8)
    on = cv2.morphologyEx(on, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(on, 8)
    keep = np.isin(labels, [k for k in range(1, count) if stats[k, cv2.CC_STAT_AREA] >= MIN_AREA * on.size])
    # A gap inside a big near thing (the middle of a wide pillar) is part of it: as near as the front around it.
    count, labels, stats, _ = cv2.connectedComponentsWithStats((~keep).astype(np.uint8), 8)
    for k in range(1, count):
        gap = labels == k
        if stats[k, cv2.CC_STAT_AREA] < 0.12 * on.size:
            rim = cv2.dilate(gap.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & keep
            if rim.any() and near[gap].mean() > near[rim].mean() - 0.12:
                keep = keep | gap
    return edged(rgb, keep.astype(np.float32))


def spread(values: np.ndarray, known: np.ndarray) -> np.ndarray:
    """`values` where `known`, and the nearest known value everywhere else."""
    import cv2
    if not known.any():
        return values
    _, labels = cv2.distanceTransformWithLabels((~known).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    table = np.zeros((labels.max() + 1, *values.shape[2:]), values.dtype)
    table[labels[known]] = values[known]
    return table[labels]


def disc(radius: float) -> np.ndarray:
    import cv2
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * max(1, round(radius)) + 1,) * 2)


def calm(near: np.ndarray, core: np.ndarray) -> np.ndarray:
    """Each person's nearness, almost flat: their own average with only a slow change across them, so nobody bends."""
    import cv2
    sigma = max(near.shape) * 0.05
    inside = core.astype(np.float32)
    slow = cv2.GaussianBlur(near * inside, (0, 0), sigma) / np.maximum(cv2.GaussianBlur(inside, (0, 0), sigma), 1e-4)
    count, labels = cv2.connectedComponents(core.astype(np.uint8), connectivity=8)
    out = near.copy()
    for k in range(1, count):
        one = labels == k
        out[one] = 0.7 * np.median(near[one]) + 0.3 * slow[one]
    return out


def lift(rgb: np.ndarray, near: np.ndarray, cover: np.ndarray, flat: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One layer taken off the picture: (its colours, its nearness, the picture with the space behind it filled in)."""
    import cv2
    from PIL import Image
    unit = max(rgb.shape[:2]) / 1920
    core = cover > 0.95
    if not core.any():
        return rgb, near, rgb
    colour = np.where(core[..., None], rgb, spread(rgb, core))  # The edge keeps the thing's own colour, not the scene's.
    inner = cv2.erode(core.astype(np.uint8), disc(3 * unit)) > 0
    inner = inner if inner.any() else core
    own = cv2.GaussianBlur(spread(calm(near, inner) if flat else near, inner), (0, 0), 6 * unit)
    hole = cv2.dilate((cover > 0.02).astype(np.uint8), disc(10 * unit))
    plate = np.asarray(local_fill.fill(Image.fromarray(rgb), Image.fromarray(hole * 255)))
    edge = cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 2 * unit)[..., None]
    return colour, own, np.where(hole[..., None] > 0, plate, rgb * (1 - edge) + plate * edge).astype(np.uint8)


def layers(rgb: np.ndarray, on_progress: Callable[[int], None] = lambda _: None) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """back, middle and front, each (colours, cover 0..1, nearness 0..1). The back is whole, so its cover says instead
    which things count as in front of words laid in the scene."""
    import cv2
    unit = max(rgb.shape[:2]) / 1920
    near = nearness(rgb)
    on_progress(18)
    seen = people(rgb)
    people_cover = people_edge(seen, whole_people(near, seen > 0.5))
    on_progress(26)
    people_colour, people_near, scene = lift(rgb, near, people_cover, True)
    on_progress(38)
    # What is behind people is as near as what is beside them.
    gone = cv2.dilate((people_cover > 0.02).astype(np.uint8), disc(13 * unit)) > 0
    scene_near = near
    if gone.any():
        again = nearness(scene)  # Of the filled picture: a pillar goes on behind a shoulder. Put on the first one's scale.
        seen, was = again[~gone][::97], near[~gone][::97]
        fit = np.polyfit(seen, was, 1) if seen.size > 10 and seen.std() > 1e-3 else (1, 0)
        soft = cv2.GaussianBlur(gone.astype(np.float32), (0, 0), 8 * unit)
        scene_near = near * (1 - soft) + np.clip(again * fit[0] + fit[1], 0, 1) * soft
        scene_near = np.where(gone, np.clip(again * fit[0] + fit[1], 0, 1), scene_near).astype(np.float32)
    on_progress(44)
    things = things_of(scene, scene_near)
    things_colour, things_near, back = lift(scene, scene_near, things, False)
    away = cv2.dilate((things > 0.02).astype(np.uint8), disc(16 * unit)) == 0
    back_near = spread(scene_near, away)
    back_near = np.where(away, back_near, cv2.GaussianBlur(back_near, (0, 0), 40 * unit))
    back_near = cv2.GaussianBlur(back_near, (0, 0), 5 * unit)
    # What covers words laid in the scene (the lyric screen): only what stands well out of its row, so a line stays readable.
    covers = cv2.GaussianBlur(depth_motion_service.standing(near).astype(np.float32) / 255, (0, 0), 1.5 * unit)
    return {'back': (back, covers, back_near), 'middle': (things_colour, things, things_near), 'front': (people_colour, people_cover, people_near)}


def read_picture(path: Path) -> np.ndarray:
    """The picture the right way up, RGB, at the video's size (even sides)."""
    from PIL import Image, ImageFilter, ImageOps
    try:
        with Image.open(path) as opened:
            picture = ImageOps.exif_transpose(opened)
            if 'A' in picture.getbands() and np.mean(np.asarray(picture.getchannel('A')) < 250) > 0.01:
                raise ValueError('This picture has a see-through background. Living pictures need a whole scene.')
            picture = picture.convert('RGB')
    except (OSError, SyntaxError) as exc:
        raise ValueError('Could not read this picture.') from exc
    if max(picture.size) > 6 * min(picture.size):
        raise ValueError('This picture is too long and thin for a camera move.')
    scale = min(SIDES[1], max(SIDES[0], max(picture.size))) / max(picture.size)
    sized = picture.resize(tuple(max(2, round(side * scale / 2) * 2) for side in picture.size), Image.LANCZOS)
    if scale > 1.05:  # Enlarging softens: put the edge back, gently.
        sized = sized.filter(ImageFilter.UnsharpMask(radius=scale, percent=60, threshold=2))
    return np.asarray(sized)


def layers_folder(picture: Path) -> Path:
    from app.services.asset_service import content_key, folder_for
    return folder_for(content_key(picture)) / f'living-{LAYERS}'


def light_of(rgb: np.ndarray) -> list[float]:
    """The colour of the scene's light, from its brightest parts: what dust and mist are lit by."""
    small = rgb[::8, ::8].reshape(-1, 3).astype(np.float32)
    grey = small.mean(axis=1)
    colour = small[grey >= np.percentile(grey, 94)].mean(axis=0)
    colour = colour / max(1.0, float(colour.max()))
    return [round(float(value), 4) for value in 0.8 * colour + 0.2]


def prepare(picture: Path, on_progress: Callable[[int], None] = lambda _: None) -> Path:
    """The picture's layers, as living_render reads them, made once and kept with its other prepared files."""
    import cv2
    folder = layers_folder(picture)
    with _making:
        if (folder / 'facts.json').is_file():
            return folder
        rgb = read_picture(picture)
        on_progress(5)
        made = layers(rgb, on_progress)
        front_cover, front_near = made['front'][1], made['front'][2]
        near = np.where(made['middle'][1] > 0.5, made['middle'][2], made['back'][2])
        height, width = near.shape
        people_here = front_cover > 0.5
        if people_here.mean() > 0.002:
            ys, xs = np.nonzero(people_here)
            pivot, centre = float(np.median(front_near[people_here])), [float(np.median(xs)) / width, float(np.percentile(ys, 30)) / height]
        else:
            pivot, centre = float(np.median(near[height // 3:2 * height // 3, width // 3:2 * width // 3])), [0.5, 0.5]
        folder.mkdir(parents=True, exist_ok=True)
        for name, (colour, cover, depth) in made.items():
            pixels = np.dstack([colour, (np.clip(cover, 0, 1) * 255 + 0.5).astype(np.uint8)])
            cv2.imwrite(str(folder / f'{name}.png'), cv2.cvtColor(pixels, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_PNG_COMPRESSION, 2])
            cv2.imwrite(str(folder / f'{name}-near.png'), (np.clip(depth, 0, 1) * 65535).astype(np.uint16), [cv2.IMWRITE_PNG_COMPRESSION, 2])
        # Written last: its presence says the layers are whole.
        (folder / 'facts.json').write_text(json.dumps({'width': width, 'height': height, 'pivot': max(0.01, pivot), 'centre': centre, 'light': light_of(rgb)}))
    return folder


def frames(move: dict, count: int, fps: float, facts: dict, strength: float = 1.0, dust: float = 0.0, mist: float = 0.0, seed: float = 1.0, far: float = FAR,
           people_only: bool = False) -> bytes:
    """The camera at every frame, as living_render reads it (its Frame): starts and stops gently, and zoomed in just
    enough that no edge of the picture ever shows."""
    width, height = facts['width'], facts['height']
    across, up, zoom = (move.get(key, 0.0) * strength for key in ('across', 'up', 'zoom'))
    pivot = facts['pivot'] if move.get('orbit') else 0.0
    turning = far + (1 - far) * pivot if pivot else 0.0
    reach = max(1 - turning, abs(far - turning))
    base = 1.01 + max(abs(across), abs(up)) * reach  # Half the move each way, hidden on both sides.
    # A push heads for the people; a sideways move keeps to the middle, so its edges stay hidden on both sides.
    centre = facts['centre'] if not across and not up else [0.5, 0.5]
    out = []
    for index in range(count):
        t = index / max(1, count - 1)
        eased = 0.75 * t * t * (3 - 2 * t) + 0.25 * t
        if move.get('back'):
            eased = 1 - eased
        out.append(struct.pack('<16f', across * (eased - 0.5) * width, up * (eased - 0.5) * height, zoom * eased, base,
                               centre[0] * width, centre[1] * height, pivot, far, index / fps, dust, mist, seed, *facts['light'], float(people_only)))
    return b''.join(out)


def render(folder: Path, cameras: bytes, fps: float, target: Path | None, on_progress: Callable[[int], None] = lambda _: None,
           should_cancel: Callable[[], bool] = lambda: False, mask: Path | None = None, marks: np.ndarray | None = None) -> None:
    """The move drawn on the GPU into `target`; `mask`, when given, gets what stands in front, moved with it.
    With no `target`, only the mask is made. `marks` says which standing things count, instead of the picture's own."""
    import cv2
    from app.services import cutout_service
    from app.services.lens_service import hardware_encoder
    facts = json.loads((folder / 'facts.json').read_text())
    width, height, total = facts['width'], facts['height'], len(cameras) // 64
    tool, ffmpeg = helper(RENDERER), shutil.which('ffmpeg')
    place = target or mask
    assert place
    place.parent.mkdir(parents=True, exist_ok=True)
    temporary, mask_temporary = place.with_suffix('.tmp.mp4'), place.with_suffix('.mask.tmp.mp4')
    picture = ['-map', '[picture]', *hardware_encoder(ffmpeg, height), '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-movflags', '+faststart', str(temporary)]
    convert = 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p'
    if mask:
        small = cutout_service.MASK_SIDE / max(width, height)
        size = f'{max(2, round(width * small / 2) * 2)}:{max(2, round(height * small / 2) * 2)}'
        cover = f'alphaextract,scale={size}:flags=area,gblur=sigma={cutout_service.EDGE_SOFTNESS}[mask]'
        graph = f'[0:v]split[a][b];[a]{convert}[picture];[b]{cover}' if target else f'[0:v]{cover}'
        picture = (picture if target else []) + ['-map', '[mask]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', str(mask_temporary)]
    else:
        graph = f'[0:v]{convert}[picture]'
    with tempfile.TemporaryDirectory() as raw, tempfile.TemporaryFile() as problems:
        for name in ('back', 'middle', 'front'):
            pixels = cv2.cvtColor(cv2.imread(str(folder / f'{name}.png'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA)
            if name == 'back' and marks is not None:
                pixels[..., 3] = marks
            pixels.tofile(Path(raw) / f'{name}.rgba')
            (cv2.imread(str(folder / f'{name}-near.png'), cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535).tofile(Path(raw) / f'{name}.f32')
        draw = subprocess.Popen([str(tool), str(width), str(height), raw], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=problems)
        write = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{width}x{height}', '-r', f'{fps}', '-i', '-',
                                  '-filter_complex', graph, *picture], stdin=draw.stdout, stderr=problems)
        assert draw.stdin and draw.stdout
        draw.stdout.close()
        try:
            try:
                for index in range(total):
                    if should_cancel():
                        raise JobCancelled()
                    draw.stdin.write(cameras[index * 64:(index + 1) * 64])
                    draw.stdin.flush()
                    on_progress(100 * (index + 1) // total)
                draw.stdin.close()
            except BrokenPipeError:
                pass  # The helper stopped; what it said is reported below.
            if draw.wait() or write.wait() or not (temporary if target else mask_temporary).is_file():
                problems.seek(0)
                logger.error('Could not draw the living picture: %s', problems.read()[-1500:])
                raise RuntimeError('Could not make the living picture. See the server log for details.')
            if mask:
                mask.parent.mkdir(parents=True, exist_ok=True)
                mask_temporary.replace(mask)
            if target:
                temporary.replace(target)
        finally:
            for process in (draw, write):
                if process.poll() is None:
                    process.kill()
                    process.wait()
            try:
                draw.stdin.close()
            except BrokenPipeError:
                pass
            temporary.unlink(missing_ok=True)
            mask_temporary.unlink(missing_ok=True)


def target_path(picture: Path, seconds: float, fps: int, move: str, strength: float, dust: float, mist: float) -> Path:
    from app.services.asset_service import content_key
    ident = json.dumps([VERSION, LAYERS, content_key(picture), round(seconds, 2), fps, move, round(strength, 2), round(dust, 2), round(mist, 2)])
    return settings.data_dir / 'media' / f'living-{hashlib.sha256(ident.encode()).hexdigest()[:16]}.mp4'


def seed_of(folder: Path) -> float:
    return int(hashlib.sha256(str(folder.parent.name).encode()).hexdigest()[:6], 16) % 97 + 1.0


def figures(folder: Path) -> np.ndarray | None:
    """Where nobody was recognised: the things that stand by themselves, which is where a small or dark figure was
    kept. Ground, planks and posts that reach the foot of the picture are left out. None when somebody was."""
    import cv2
    if (cv2.imread(str(folder / 'front.png'), cv2.IMREAD_UNCHANGED)[..., 3] > 127).mean() > 0.002:
        return None
    middle, back = (cv2.imread(str(folder / f'{name}.png'), cv2.IMREAD_UNCHANGED)[..., 3] for name in ('middle', 'back'))
    count, labels, facts, _ = cv2.connectedComponentsWithStats(((middle > 127) & (back > 127)).astype(np.uint8))
    height = labels.shape[0]
    kept = [n for n in range(1, count) if facts[n][cv2.CC_STAT_TOP] + facts[n][cv2.CC_STAT_HEIGHT] < height * 0.9 and facts[n][cv2.CC_STAT_AREA] > labels.size * 0.0005]
    soft = max(3, round(max(labels.shape) / 200)) | 1  # The things' own soft edge lies just outside.
    return cv2.dilate(np.isin(labels, kept).astype(np.uint8) * 255, np.ones((soft, soft), np.uint8))


def recipe_of(video: Path, seconds: float, fps: float) -> dict | None:
    """How a living picture was made, from the clips that use it: its photo, move and settings. Its file name is made
    from all of them, so a link that gives this name is the right one."""
    from app.db.database import get_connection
    from app.services.media_service import get_media

    def links(node):
        if isinstance(node, dict):
            if isinstance(node.get('living'), dict):
                yield node['living']
            for value in node.values():
                yield from links(value)
        elif isinstance(node, list):
            for value in node:
                yield from links(value)
    with get_connection() as conn:
        recipes = [row[0] for row in conn.execute("SELECT recipe FROM projects WHERE recipe LIKE '%\"living\"%'")]
    tried = set()
    for link in (link for recipe in recipes for link in links(json.loads(recipe))):
        try:
            choice = (int(link['original_media_id']), str(link['move']), float(link.get('strength', 1)), float(link.get('dust', 0)), float(link.get('mist', 0)))
        except (KeyError, TypeError, ValueError):
            continue
        if choice in tried or choice[1] not in MOVES:
            continue
        tried.add(choice)
        try:
            picture = Path(get_media(choice[0])['absolute_path'])
        except Exception:  # noqa: BLE001  The photo is no longer in Kanaa.
            continue
        if not picture.is_file():
            continue
        for step in (0, -1, 1, -2, 2):  # The video's length is whole frames; what was asked for may be a little either side.
            asked = round(seconds + step / 100, 2)
            if target_path(picture, asked, round(fps), *choice[1:]).name == video.name:
                return {'picture': picture, 'move': choice[1], 'strength': choice[2]}
    return None


def person_mask(video: Path, seconds: float, fps: float, mask: Path, on_progress: Callable[[int], None] = lambda _: None,
                should_cancel: Callable[[], bool] = lambda: False) -> bool:
    """The people in a living picture, from the layer they were moved on: exact, where finding them again in the
    finished video misses small or dark figures. False when it can't be told how the video was made."""
    recipe = recipe_of(video, seconds, fps)
    if not recipe or not (layers_folder(recipe['picture']) / 'facts.json').is_file():
        return False
    folder = layers_folder(recipe['picture'])
    marks = figures(folder)
    if marks is not None and not marks.any():
        return False
    facts = json.loads((folder / 'facts.json').read_text())
    cameras = frames(MOVES[recipe['move']], max(2, round(seconds * fps)), fps, facts, recipe['strength'], people_only=marks is None)
    render(folder, cameras, fps, None, on_progress, should_cancel, mask, marks)
    return True


def make(picture: Path, seconds: float, fps: int = 30, move: str = 'orbit-right', strength: float = 1.0, dust: float = 0.0, mist: float = 0.0,
         on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False) -> Path:
    """The picture as a silent `seconds`-long shot. Made once for each set of choices."""
    if move not in MOVES:
        raise ValueError('Choose one of the camera moves.')
    target = target_path(picture, seconds, fps, move, strength, dust, mist)
    if target.is_file():
        return target
    folder = prepare(picture, on_progress)
    if should_cancel():
        raise JobCancelled()
    on_progress(60)
    facts = json.loads((folder / 'facts.json').read_text())
    seed = seed_of(folder)
    render(folder, frames(MOVES[move], max(2, round(seconds * fps)), fps, facts, strength, dust, mist, seed), fps, target,
           lambda done: on_progress(60 + done * 39 // 100), should_cancel)
    on_progress(100)
    return target
