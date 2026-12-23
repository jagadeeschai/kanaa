"""Where the people are in a photo or a video frame, so photo moves push in towards faces instead of the middle.

Uses the same YuNet face finder as Blur faces (face_service.py), then Apple's Vision for whole people whose faces are too
small or turned away. Runs on this Mac.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image, ImageOps

from app.services.face_service import Box, yunet

logger = logging.getLogger(__name__)
BODY_FINDER = Path(__file__).resolve().parents[2] / 'native' / 'human_boxes.swift'
BODY_LONG_SIDE = 1280  # A whole figure can be small in the picture.
LEAST_SURE = 0.4
HEAD_AND_CHEST = 0.3  # How far down a figure to aim: what matters is above the middle.

WORK_LONG_SIDE = 640  # Big enough to find a face a tenth of the picture wide.
# Faces much smaller than the biggest one are usually people in the background.
MIN_SHARE_OF_BIGGEST = 0.2


def focus_point(found: list[tuple[Box, float]]) -> Optional[tuple[float, float]]:
    """The middle of the main faces, weighted by size, from 0 to 1 across the picture. None when there are none."""
    if not found:
        return None
    biggest = max(w * h for (_, _, w, h), _ in found)
    main = [(x, y, w * h * score) for (x, y, w, h), score in found if w * h >= biggest * MIN_SHARE_OF_BIGGEST]
    weight = sum(item[2] for item in main)
    return round(sum(x * k for x, _, k in main) / weight, 4), round(sum(y * k for _, y, k in main) / weight, 4)


def work_size(width: int, height: int) -> tuple[int, int]:
    scale = WORK_LONG_SIDE / max(width, height)
    return max(2, round(width * scale) // 2 * 2), max(2, round(height * scale) // 2 * 2)


def picture(path: Path, media_type: str, at: float, size: tuple[int, int]) -> np.ndarray:
    """One BGR picture of `size`: the photo itself, or the video's frame at `at` seconds."""
    if media_type == 'image':
        with Image.open(path) as image:
            rgb = ImageOps.exif_transpose(image).convert('RGB').resize(size)
        return np.asarray(rgb)[:, :, ::-1].copy()
    width, height = size
    result = subprocess.run([shutil.which('ffmpeg') or 'ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{max(0.0, at):.3f}', '-i', str(path), '-frames:v', '1',
                             '-vf', f'scale={width}:{height}', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, timeout=60)
    if len(result.stdout) < width * height * 3:
        raise ValueError('Could not read a frame from this video.')
    return np.frombuffer(result.stdout[:width * height * 3], np.uint8).reshape(height, width, 3)


def subject_point(bgr: np.ndarray) -> Optional[tuple[float, float]]:
    """Where the eye goes in a picture with no faces (AI scenery, objects): the middle of its most striking part.

    Spectral-residual saliency, built into OpenCV, so nothing is downloaded. None for a flat picture."""
    import cv2
    found, saliency = cv2.saliency.StaticSaliencySpectralResidual_create().computeSaliency(bgr)
    if not found:
        return None
    height, width = saliency.shape[:2]
    saliency = cv2.GaussianBlur(saliency.astype(np.float32), (0, 0), max(width, height) / 40)
    top = float(saliency.max())
    if top <= 1e-6 or float(saliency.mean()) > top * 0.6:  # Nothing stands out.
        return None
    weights = np.where(saliency >= top * 0.5, saliency, 0)
    total = float(weights.sum())
    ys, xs = np.mgrid[0:height, 0:width]
    clamp = lambda value: round(min(0.9, max(0.1, value)), 4)
    return clamp(float((weights * xs).sum()) / total / width), clamp(float((weights * ys).sum()) / total / height)


def figures(bgr: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Each whole figure's box: left, top, width, height, and how sure. Empty where Vision is not here (another system) or fails."""
    try:
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as folder:
            shot = Path(folder) / 'shot.png'
            Image.fromarray(bgr[:, :, ::-1]).save(shot)
            result = subprocess.run([str(helper(BODY_FINDER)), str(shot)], capture_output=True, text=True, timeout=60, check=True)
        found = json.loads(result.stdout)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        logger.warning('Could not look for whole people: %s', exc)
        return []
    return [tuple(figure) for figure in found if figure[4] >= LEAST_SURE]


def whole_people(bgr: np.ndarray) -> list[tuple[Box, float]]:
    """Each figure's box, with where to aim at as its y."""
    return [((x + w / 2, y + h * HEAD_AND_CHEST, w, h), sure) for x, y, w, h, sure in figures(bgr)]


def find_people(path: Path, media_type: str, width: int, height: int, at: float = 0.0, faces_too: bool = True,
                detector_factory: Callable[[tuple[int, int]], Callable[[np.ndarray], list[tuple[Box, float]]]] | None = None,
                bodies: Callable[[np.ndarray], list[tuple[float, float, float, float, float]]] | None = None) -> dict:
    """How much of the picture people take, so words can stand clear of them: `people` and `face_boxes`, each
    [left, top, right, bottom] as shares of the picture. A face with no figure found round it gets a head and shoulders."""
    shares = lambda x0, y0, x1, y1: [round(min(1.0, max(0.0, value)), 4) for value in (x0, y0, x1, y1)]
    size = work_size(width, height)
    shrink = min(1, BODY_LONG_SIDE / max(width, height))
    larger = picture(path, media_type, at, tuple(max(2, round(side * shrink) // 2 * 2) for side in (width, height)))
    seen = [(x - w / 2, y - h / 2, x + w / 2, y + h / 2) for (x, y, w, h), _ in ((detector_factory or yunet)(size)(picture(path, media_type, at, size)) if faces_too else [])]
    biggest = max(((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in seen), default=0)
    faces = [box for box in seen if (box[2] - box[0]) * (box[3] - box[1]) >= biggest * MIN_SHARE_OF_BIGGEST]
    people = [(x, y, x + w, y + h) for x, y, w, h, _ in (bodies or figures)(larger)]
    for x0, y0, x1, y1 in faces:
        middle = ((x0 + x1) / 2, (y0 + y1) / 2)
        if not any(a <= middle[0] <= c and b <= middle[1] <= d for a, b, c, d in people):
            wide, tall = x1 - x0, y1 - y0
            people.append((x0 - wide * 0.8, y0 - tall * 0.4, x1 + wide * 0.8, y1 + tall * 1.8))
    return {'people': [shares(*box) for box in people], 'face_boxes': [shares(*box) for box in faces], 'width': width, 'height': height}


def find_focus(path: Path, media_type: str, width: int, height: int, at: float = 0.0,
               detector_factory: Callable[[tuple[int, int]], Callable[[np.ndarray], list[tuple[Box, float]]]] | None = None, faces_too: bool = True,
               bodies: Callable[[np.ndarray], list[tuple[Box, float]]] | None = None) -> dict:
    """Faces first; without any (or without the face finder, `faces_too=False`) whole people, then the picture's most striking part."""
    size = work_size(width, height)
    frame = picture(path, media_type, at, size)
    found = (detector_factory or yunet)(size)(frame) if faces_too else []
    point = focus_point(found)
    kind = 'faces' if point else None
    if point is None:
        longest = max(width, height)
        larger = frame if longest <= WORK_LONG_SIDE else picture(path, media_type, at, tuple(max(2, round(side * min(1, BODY_LONG_SIDE / longest)) // 2 * 2) for side in (width, height)))
        point = focus_point((bodies or whole_people)(larger))
        kind = 'people' if point else None
    if point is None:
        point = subject_point(frame)
        kind = 'subject' if point else None
    return {'x': point[0] if point else None, 'y': point[1] if point else None, 'faces': len(found), 'kind': kind}


@lru_cache(maxsize=512)
def cached_focus(path: str, media_type: str, width: int, height: int, at: float, changed: float, faces_too: bool = True) -> dict:
    """`changed` (the file's modified time) keeps a replaced file from reusing an old answer."""
    return find_focus(Path(path), media_type, width, height, at, faces_too=faces_too)


@lru_cache(maxsize=1024)
def cached_people(path: str, media_type: str, width: int, height: int, at: float, changed: float, faces_too: bool = True) -> dict:
    return find_people(Path(path), media_type, width, height, at, faces_too)
