"""A person's picture for film credits: the photo itself or a pencil drawing made from it, in a round frame with a thin
gold rim (their face found by Apple Vision), or a whole picture as a drawing. Made on the GPU (native/portrait_render.swift)
once per photo and style, as a picture with see-through corners in the media store. No CPU version."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

from app.core.config import settings

SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'portrait_render.swift'
STYLES, FRAMES = ('photo', 'drawing'), ('round', 'whole')
SIDE = {'round': 960, 'whole': 1920}
VERSION = 1
ROOM = 2.3  # The circle's width in face heights: hair and shoulders, still a portrait.


def part(faces: list[list[float]], width: int, height: int) -> tuple[float, float, float, float]:
    """The square to show round, as shares of the photo: the largest face with room, or the upper middle without one."""
    aspect = width / height
    if faces:
        x, y, w, h = max(faces, key=lambda face: face[2] * face[3])
        side, cx, cy = max(w * aspect, h) * ROOM, x + w / 2, y + h * 0.62
    else:
        side, cx, cy = 1.0, 0.5, 0.42
    side = min(side, 1.0, aspect)  # In shares of the height.
    across = side / aspect
    return min(max(0.0, cx - across / 2), 1 - across), min(max(0.0, cy - side / 2), 1 - side), across, side


def target_path(photo: Path, style: str, frame: str) -> Path:
    from app.services.asset_service import content_key
    return settings.data_dir / 'media' / f"portrait-{hashlib.sha256(f'{content_key(photo)}|{style}|{frame}|{VERSION}'.encode()).hexdigest()[:20]}.png"


def make(photo: Path, style: str, frame: str) -> Path:
    from PIL import Image, ImageOps
    from app.services.cutout_service import helper
    from app.services.lamp_glow_service import faces_in
    target = target_path(photo, style, frame)
    if target.is_file():
        return target
    with Image.open(photo) as picture:
        width, height = ImageOps.exif_transpose(picture).size
    shown = part(faces_in(photo), width, height) if frame == 'round' else (0.0, 0.0, 1.0, 1.0)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.making.png')
    side = SIDE[frame] if frame == 'round' else min(SIDE[frame], max(width, height))
    done = subprocess.run([str(helper(SOURCE)), str(photo), str(temporary), style, frame, str(side), *(f'{value:.6f}' for value in shown)], capture_output=True, text=True, timeout=120)
    if done.returncode or not temporary.is_file():
        temporary.unlink(missing_ok=True)
        raise RuntimeError('This picture could not be made ready for the credits.')
    temporary.replace(target)
    return target
