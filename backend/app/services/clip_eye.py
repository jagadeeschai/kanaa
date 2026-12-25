"""Looks through a clip or photo once and remembers what it saw, for Clips to movie (movie_plan.py).

native/clip_eye.swift does the seeing and hearing with what is already in macOS (Vision and Sound Analysis): how good each
moment looks, the faces and how well they came out, who they are like, what is in the picture and what is heard. From its
small grey frames this file works out how the camera moves, how sharp and how light it is. A second of a phone's 4K takes
about a third of a second. The notes are kept with the clip's other prepared files, so a clip is only ever looked at once.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

import numpy as np

from app.services.asset_service import cache_root, content_key
from app.services.job_service import JobCancelled, stop_process_when

VERSION = 1
SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'clip_eye.swift'
LEAST_POINTS = 8  # Fewer points to follow and the camera's movement is not known: a covered lens, a whip.
LOST = 9.0


def notes_of(path: Path) -> Path:
    """Where what was noticed about a clip or a song is kept: a few kilobytes, apart from the clip's own folder, which is
    emptied whenever its preview copy is made again."""
    return cache_root() / 'noticed' / content_key(path)


def notes_file(path: Path) -> Path:
    return notes_of(path) / f'eye-{VERSION}.json'


def movement(grey: np.ndarray, steps: list[float]) -> dict[str, list[float]]:
    """How the camera moves from each small frame to the next, and how much moves in front of it.

    `across` and `down`: picture widths a second. `stir`: how far what moves by itself goes, in widths a second. A step
    that can't be followed has LOST in both directions."""
    import cv2
    across, down, stir = [0.0], [0.0], [0.0]
    height, width = grey.shape[1:]
    middle = np.array([width / 2, height / 2])
    for n, (before, after) in enumerate(zip(grey, grey[1:]), 1):
        passed = max(1e-3, steps[n] - steps[n - 1])
        points, found = cv2.goodFeaturesToTrack(before, 200, 0.01, 5), None
        if points is not None and len(points) >= LEAST_POINTS:
            moved, kept, _ = cv2.calcOpticalFlowPyrLK(before, after, points, None, winSize=(15, 15), maxLevel=4)
            kept = kept.ravel() > 0
            if kept.sum() >= LEAST_POINTS:
                found, _ = cv2.estimateAffinePartial2D(points[kept], moved[kept], ransacReprojThreshold=1.5)
        if found is None:
            across.append(LOST); down.append(LOST); stir.append(0.0)
            continue
        shift = found @ np.append(middle, 1) - middle
        left_over = np.hypot(*(moved[kept].reshape(-1, 2) - points[kept].reshape(-1, 2) @ found[:, :2].T - found[:, 2]).T)
        across.append(round(float(shift[0]) / width / passed, 4)); down.append(round(float(shift[1]) / width / passed, 4))
        stir.append(round(float(np.sort(left_over)[-max(1, len(left_over) // 4):].mean()) / width / passed, 4))
    # The first frame has nothing before it: it moves as the second does.
    if len(across) > 1:
        across[0], down[0], stir[0] = across[1], down[1], stir[1]
    return {'across': across, 'down': down, 'stir': stir}


def light_of(grey: np.ndarray) -> dict[str, list[float]]:
    """How light each small frame is (0 to 255) and how sharp: the more a picture changes from pixel to pixel, the sharper."""
    import cv2
    return {'light': [round(float(frame.mean()), 1) for frame in grey], 'sharp': [round(float(cv2.Laplacian(frame, cv2.CV_32F).var()), 1) for frame in grey]}


def look(path: Path, media_type: str, should_cancel: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    from app.services.cutout_service import helper
    eye = helper(SOURCE)
    with tempfile.TemporaryDirectory() as folder:
        frames = Path(folder) / 'frames'
        args = [str(eye), 'image', str(path)] if media_type == 'image' else [str(eye), 'video', str(path), str(frames)]
        with (Path(folder) / 'said').open('w+b') as said, (Path(folder) / 'wrong').open('w+b') as wrong:
            process = subprocess.Popen(args, stdout=said, stderr=wrong)
            stop_process_when(process, should_cancel)
            code = process.wait()
            if should_cancel():
                raise JobCancelled()
            if code:
                wrong.seek(0)
                raise ValueError((wrong.read().decode(errors='replace').strip().splitlines() or ['This clip could not be read.'])[-1][:200])
            said.seek(0)
            notes = json.load(said)
        if media_type == 'image':
            from PIL import Image, ImageOps
            with Image.open(path) as picture:
                small = ImageOps.exif_transpose(picture).convert('L')
                small.thumbnail((160, 160))
                grey = np.asarray(small)[None]
            return {**notes, **light_of(grey), 'seconds': 0.0, 'steps': [0.0], 'across': [0.0], 'down': [0.0], 'stir': [0.0], 'heard': [], 'loud': []}
        width, height = notes.pop('small')
        grey = np.fromfile(frames, np.uint8)
        grey = grey[:len(grey) // (width * height) * width * height].reshape(-1, height, width)
    if len(grey) < 2:
        raise ValueError('This clip is too short to use.')
    steps = notes['steps'] = notes['steps'][:len(grey)]
    return {**notes, **movement(grey, steps), **light_of(grey)}


def study(path: Path, media_type: str, should_cancel: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """The notes on this file, from the last time it was looked at when there was one."""
    target = notes_file(path)
    if target.is_file():
        try:
            return json.loads(target.read_text())
        except ValueError:
            target.unlink(missing_ok=True)
    notes = look(path, media_type, should_cancel)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(notes))
    temporary.replace(target)
    return notes
