"""Weather, light and dust in a real video: weather that falls behind and in front of the people in it, light that circles them or burns
along their outline, people who blow away as dust or gather out of it, people whom a ring of sparks takes or brings (teleport), and time that stands still
round somebody who goes on moving (time_stop). The same effects, drawn by the same shaders, as a living picture's
(living_picture_service, native/living_render.swift, its `video` mode).

A part of a clip is studied once and kept: who is in it (Apple Vision), how near everything is (Depth Anything), which figure
the light and the dust are for (the largest over the part, or whom the person chose, people_apart; followed through it), and how its camera turned, so what falls stays
in the place and not on the lens. For dust the scene behind them is needed too: it is put together from the moments when it could
be seen, lined up by the camera's movement, and what never was is filled in (LaMa). Changing the weather or the light afterwards
only draws again. The result is a new video of the part, with its sound; the original is kept to go back to. GPU only.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import struct
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Callable

import numpy as np

from app.core.config import settings
from app.services import living_picture_service as living
from app.services import people_apart, teleport, time_stop
from app.services.cutout_service import EDGE_SOFTNESS, Steadier, colour, helper, mask_size
from app.services.job_service import JobCancelled
from app.services.media_probe import MediaFacts

logger = logging.getLogger(__name__)
VERSION = 1  # Of the finished videos.
STUDY = 1  # Of what is kept about a part.
BEHIND = 2  # Of the scene behind them; 2: with what they hold.
WEATHERS, ENERGY, TO_DUST = living.WEATHERS, living.ENERGY, (*living.TO_DUST, 'away-ring', 'form-ring')  # A ring of sparks takes them, or brings them (teleport).
SECONDS = (0.5, 60.0)
ROOM = 1_000_000_000  # Bytes the cut-outs of a part may take while it is worked on; a long part gets smaller ones.
WORK = 640  # Distance, the camera and the figures are worked out at this width.
READS = 6  # Times a second the distance is read; it is blended between.
GRID = 160  # Cells across the small sheets that fit the scene behind them to each frame.
FITS = 10.0  # How far off a moment may be round the hidden place (0..255) to give what is behind them.
HOLDS, HOLDS_OFF = 0.5, 10  # What they hold is this near them (of their height), and at least this unlike the scene behind it (0..255).
CLOSE_UP = 0.6  # Somebody who takes up less of the picture than this is looked for again, close up.
SMALLEST = 0.004  # A figure smaller than this share of the picture has no light or dust of its own.
LONGEST_LOOK = 60  # Moments looked at for the scene behind them.
PLATE_ROOM = 0.35  # The plate reaches this much of the picture past each of its edges.
RECORD = living.FRAME_BYTES + 64 + 64  # living_render's Frame, Film and Ring.
NOBODY = 'Kanaa found no person large enough in this part of the video.'
NOT_HERE = 'The person you chose is not in this part of the video. Choose again.'
_making = threading.Lock()


def available() -> bool:
    from app.services import depth_mask_service
    return depth_mask_service.available()


def target_path(source: Path, start: float, end: float, weather: str, amount: float, energy: str, to_dust: str, who: list[list[float]] | None = None, place: tuple[MediaFacts, float] | None = None, freeze: tuple[float, float] | None = None) -> Path:
    ring = [f'ring-{teleport.VERSION}', *([str(place[0].path), round(place[1], 2)] if place else [])] if to_dust.endswith('ring') else []
    ident = json.dumps([VERSION, STUDY, str(source), source.stat().st_size, round(start, 3), round(end, 3), weather, round(amount, 2) if weather != 'none' else 0, energy, to_dust, *([people_apart.VERSION, who] if who and for_somebody(energy, to_dust, freeze) else []), *([f'behind-{BEHIND}'] if to_dust != 'none' or freeze else []), *ring, *([f'freeze-{time_stop.VERSION}-{people_apart.VERSION}', *(round(each, 2) for each in freeze)] if freeze else [])])
    return settings.data_dir / 'media' / f'magic-{hashlib.sha256(ident.encode()).hexdigest()[:16]}.mp4'


def check(weather: str, amount: float, energy: str, to_dust: str, seconds: float = SECONDS[1], freeze: tuple[float, float] | None = None) -> None:
    if weather not in WEATHERS or energy not in ENERGY or to_dust not in TO_DUST or not 0 <= amount <= 1:
        raise ValueError('Choose the weather, the light or the dust.')
    if weather == 'none' and energy == 'none' and to_dust == 'none' and not freeze:
        raise ValueError('Choose the weather, the light or the dust.')
    if to_dust.endswith('ring') and seconds < teleport.LEAST:
        raise ValueError('This part is too short to teleport anybody. It needs a second and a half.')
    if freeze:
        if to_dust != 'none':
            raise ValueError('Somebody who goes on moving while time stands still can not vanish or appear too. Choose one of them.')
        if seconds < time_stop.LEAST:
            raise ValueError('This part is too short for time to stand still in it. It needs a second and a half.')
        if freeze[0] < 0 or not time_stop.HOLDS[0] <= freeze[1] <= time_stop.HOLDS[1]:
            raise ValueError('Time can stand still for half a second to twenty seconds.')


def for_somebody(energy: str, to_dust: str, freeze: tuple[float, float] | None = None) -> bool:
    """Whether it matters who it is for; weather falls on everyone."""
    return energy != 'none' or to_dust != 'none' or freeze is not None


def study_folder(source: Path, start: float, end: float) -> Path:
    from app.services.asset_service import content_key, folder_for
    return folder_for(content_key(source)) / f'magic-{STUDY}-{round(start * 1000)}-{round(end * 1000)}'


def _reader(facts: MediaFacts, start: float, end: float, size: tuple[int, int], pix: str, hardware: bool = False, into: Path | None = None) -> subprocess.Popen:
    return subprocess.Popen([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', *(['-hwaccel', 'videotoolbox'] if hardware else []), '-ss', f'{start:.3f}', '-t', f'{end - start:.3f}', '-i', str(facts.path), '-an',
                             '-vf', f'{colour(facts)},scale={size[0]}:{size[1]}', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', pix, *(['-y', str(into)] if into else ['-'])], stdout=subprocess.DEVNULL if into else subprocess.PIPE, stderr=subprocess.DEVNULL)


# ---- The camera ---------------------------------------------------------------------------------------------------

def step(before: np.ndarray, after: np.ndarray, clear: np.ndarray) -> np.ndarray:
    """How the scene moved from one grey frame to the next, as a matrix in pixels, from its corners outside the people
    (`clear`: 255 where the scene shows): turned, moved and grown, never tipped, or what stands would lean with the ground. No
    movement when too little of it can be followed."""
    import cv2
    points = cv2.goodFeaturesToTrack(before, 400, 0.01, 8, mask=clear)
    if points is None or len(points) < 12:
        return np.eye(3)
    there, found, _ = cv2.calcOpticalFlowPyrLK(before, after, points, None, winSize=(21, 21), maxLevel=3)
    back, again, _ = cv2.calcOpticalFlowPyrLK(after, before, there, None, winSize=(21, 21), maxLevel=3)
    good = (found.ravel() == 1) & (again.ravel() == 1) & (np.abs(back - points).reshape(-1, 2).max(axis=1) < 0.7)
    if good.sum() < 12:
        return np.eye(3)
    matrix, _ = cv2.estimateAffinePartial2D(points[good], there[good], method=cv2.RANSAC, ransacReprojThreshold=2.0)
    if matrix is None or not 0.8 < matrix[0, 0] < 1.25:
        return np.eye(3)
    return np.vstack([matrix, [0, 0, 1]])


# ---- The figure ---------------------------------------------------------------------------------------------------

def followed(masks: np.ndarray) -> np.ndarray:
    """Of everyone in these small masks (frames, height, width; 0..255), the figure that is largest over the part, with
    whoever is close beside, followed forwards and backwards from its largest moment. When they walk apart, all of them stay in
    it, or somebody who blew away would be back."""
    import cv2
    reach = max(3, round(max(masks.shape[1:]) * 0.02)) | 1
    kernel = np.ones((reach, reach), np.uint8)
    grouped = []
    for mask in masks:
        on = (mask > 127).astype(np.uint8)
        _, groups = cv2.connectedComponents(cv2.dilate(on, kernel))
        grouped.append(np.where(on > 0, groups, 0))
    sizes = [np.bincount(groups.ravel(), minlength=2)[1:].max() for groups in grouped]
    first = int(np.argmax(sizes))
    out = np.zeros(masks.shape, bool)

    def pick(groups: np.ndarray, before: np.ndarray | None) -> np.ndarray:
        if before is None or not before.any():
            return groups == 1 + int(np.argmax(np.bincount(groups.ravel(), minlength=2)[1:])) if groups.any() else np.zeros(groups.shape, bool)
        shared = np.bincount(groups[cv2.dilate(before.astype(np.uint8), kernel) > 0], minlength=2)
        shared[0] = 0
        if not shared.max():
            return np.zeros(groups.shape, bool)
        area = np.bincount(groups.ravel(), minlength=len(shared))
        return np.isin(groups, [each for each in range(1, len(shared)) if shared[each] and (each == shared.argmax() or shared[each] > area[each] * 0.35)])
    out[first] = pick(grouped[first], None)
    for way in (range(first + 1, len(masks)), range(first - 1, -1, -1)):
        last = out[first]
        for index in way:
            here = pick(grouped[index], last)
            out[index] = here
            last = here if here.any() else last  # Behind a pillar for a moment: looked for where they were.
    return out


def boxes(figure: np.ndarray, fps: float) -> np.ndarray:
    """The box round the figure at each frame (left, top, right, bottom; shares of the picture), eased over half a second."""
    import cv2
    height, width = figure.shape[1:]
    found = np.full((len(figure), 4), np.nan, np.float32)
    for index, on in enumerate(figure):
        if on.any():
            down, across = np.flatnonzero(on.any(axis=1)), np.flatnonzero(on.any(axis=0))
            found[index] = across[0] / width, down[0] / height, (across[-1] + 1) / width, (down[-1] + 1) / height
    known = np.flatnonzero(~np.isnan(found[:, 0]))
    if not len(known):
        return np.tile(np.float32([0, 0, 1, 1]), (len(figure), 1))
    every = np.arange(len(figure))
    filled = np.stack([np.interp(every, known, found[known, side]) for side in range(4)], axis=1).astype(np.float32)
    return cv2.GaussianBlur(filled, (1, 0) if len(filled) < 3 else (1, 2 * max(1, round(fps * 0.5)) + 1), 0, borderType=cv2.BORDER_REPLICATE) if len(filled) >= 3 else filled


def between(masks: np.ndarray, every: int) -> None:
    """The cut-outs of the frames nobody was looked for in: half way between their neighbours."""
    if every == 1:
        return
    for index in range(1, len(masks), 2):
        after = masks[min(index + 1, len(masks) - 1 - (len(masks) - 1) % 2)]
        masks[index] = ((masks[index - 1].astype(np.uint16) + after) // 2).astype(np.uint8)


def window_round(facts: MediaFacts, found: np.ndarray, size: tuple[int, int], least: float) -> tuple[tuple[int, int], tuple[int, int], np.ndarray] | None:
    """Where to look again for somebody small: (the size the video is read at, one window for the whole part, a good deal larger
    than they are, and its corner at each of the boxes `found`). None when they are large in the picture already."""
    width, height = size
    sizes = np.percentile(found[:, 2:] - found[:, :2], 95, axis=0) * [width, height]
    if sizes.max() < 8 or max(sizes[0] / width, sizes[1] / height) > least:
        return None
    scale = min(2.0, max(facts.width or width, facts.height or height) / max(width, height))
    whole = tuple(round(side * scale / 2) * 2 for side in (width, height))
    cut_h = min(whole[1], round(max(sizes[1] * 1.5, sizes[0] * 0.9) * scale / 2) * 2)
    cut_w = min(whole[0], round(max(sizes[0] * 1.6, cut_h * 0.8 / scale) * scale / 2) * 2)
    middles = (found[:, :2] + found[:, 2:]) / 2 * whole
    return whole, (cut_w, cut_h), np.clip(np.round(middles - [cut_w / 2, cut_h / 2]), 0, [whole[0] - cut_w, whole[1] - cut_h]).astype(int)


def close_up(facts: MediaFacts, start: float, end: float, masks: np.ndarray, found: np.ndarray, every: int, find: list[str], on_progress: Callable[[int], None], should_cancel: Callable[[], bool]) -> None:
    """The cut-outs again round somebody small in the picture, into `masks`. The finder always looks at the whole of what it is
    given, so in a wide shot it misses a head here and a foot there; given only the place where they are, it sees them well."""
    import cv2
    many, height, width = masks.shape
    window = window_round(facts, found, (width, height), CLOSE_UP)
    if window is None:
        return
    whole, (cut_w, cut_h), corners = window
    scale = min(2.0, max(facts.width or width, facts.height or height) / max(width, height))
    read = _reader(facts, start, end, whole, 'rgb24', hardware=True)
    look = subprocess.Popen([*find, str(cut_w), str(cut_h), 'all'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    steady, cuts = Steadier(fps=(facts.fps or 30) / every), []
    try:
        for index in range(many):
            if should_cancel():
                raise JobCancelled()
            chunk = read.stdout.read(whole[0] * whole[1] * 3)
            if len(chunk) < whole[0] * whole[1] * 3:
                break
            if index % every:
                continue
            left, top = corners[index]
            look.stdin.write(np.frombuffer(chunk, np.uint8).reshape(whole[1], whole[0], 3)[top:top + cut_h, left:left + cut_w].tobytes())
            look.stdin.flush()
            mask = look.stdout.read(cut_w * cut_h)
            if len(mask) < cut_w * cut_h:
                raise RuntimeError('Could not find the people in this clip.')
            cuts += steady.push(np.frombuffer(mask, np.uint8).reshape(cut_h, cut_w))
            if index % 10 == 0:
                on_progress(index * 100 // many)
        cuts += steady.finish()
    finally:
        for process in (read, look):
            if process.poll() is None:
                process.kill()
            process.wait()
    for index, cut in zip(range(0, many, every), cuts):
        left, top = np.round(corners[index] / scale).astype(int)
        small = cv2.resize(cut, (round(cut_w / scale), round(cut_h / scale)), interpolation=cv2.INTER_AREA)[:height - top, :width - left]
        # Its own edge is left to the first look: somebody cut in half there is not found as well.
        trim = 4 if min(cut_w, cut_h) > 60 else 0
        masks[index, top + trim:top + small.shape[0] - trim, left + trim:left + small.shape[1] - trim] = cv2.GaussianBlur(small, (0, 0), EDGE_SOFTNESS)[trim:small.shape[0] - trim, trim:small.shape[1] - trim]
    between(masks, every)


def how_near(figure: np.ndarray, near: np.ndarray, fps: float) -> np.ndarray:
    """How near the figure is at each frame (0..1), eased: weather is laid behind and in front of it by this."""
    import cv2
    whom = figure if figure.mean() > 0.0005 else np.zeros_like(figure)
    there = np.array([np.median(cv2.resize(near[k], figure.shape[:0:-1], interpolation=cv2.INTER_AREA)[whom[k]]) / 255 if whom[k].any() else np.nan for k in range(len(figure))], np.float32)
    known = np.flatnonzero(~np.isnan(there))
    who = np.interp(np.arange(len(figure)), known, there[known]) if len(known) else np.full(len(figure), 0.6)
    ease = 2 * max(1, round(fps * 0.5)) + 1
    return cv2.GaussianBlur(who.astype(np.float32).reshape(-1, 1), (1, ease), 0, borderType=cv2.BORDER_REPLICATE).ravel() if len(who) > 2 else who


def only(kept: dict, known: dict, place: Path, who: list[list[float]], start: float) -> None:
    """Makes the light and the dust be for those chosen (people_apart), in place of the largest."""
    import cv2
    people_apart.with_the_missed(kept['masks'], place)
    region, every = people_apart.regions(place, who, start, kept['near'], kept['masks'])
    count, (height, width) = len(kept['masks']), kept['figure'].shape[1:]
    kept['region'], kept['every'] = region, every
    figure = np.zeros((count, height, width), bool)
    for index in range(count):
        figure[index] = cv2.resize(cutouts(kept, index)[1], (width, height), interpolation=cv2.INTER_AREA) > 127
    kept['figure'] = figure
    known['largest'] = float(figure.mean(axis=(1, 2)).max())
    if known['largest'] >= SMALLEST:
        kept['boxes'], kept['who'] = boxes(figure, known['fps']), how_near(figure, kept['near'], known['fps'])


def all_of_them(kept: dict, known: dict, place: Path) -> None:
    """Whoever the finder of whole people missed for a while (people_apart) is one of the largest group too, or the world would
    stand still in the middle of somebody who goes on moving."""
    import cv2
    people_apart.with_the_missed(kept['masks'], place)
    height, width = kept['figure'].shape[1:]
    kept['figure'] = followed(np.stack([cv2.resize(mask, (width, height), interpolation=cv2.INTER_AREA) for mask in kept['masks']]))
    kept['boxes'], kept['who'] = boxes(kept['figure'], known['fps']), how_near(kept['figure'], kept['near'], known['fps'])


# ---- Studying a part ----------------------------------------------------------------------------------------------

def study(facts: MediaFacts, start: float, end: float, on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False,
          finder: list[str] | None = None, model=None) -> Path:
    """What the effects need to know about a part, made once: study.npz (cut-outs, distances) and facts.json."""
    import cv2
    from app.services.depth_mask_service import DepthStream, _raw
    folder = study_folder(facts.path, start, end)
    with _making:
        if (folder / 'facts.json').is_file():
            return folder
        width, height = mask_size(facts)
        room = min(1.0, (ROOM / (width * height * max(1, (end - start) * (facts.fps or 30)))) ** 0.5)
        width, height = (max(2, round(side * room / 2) * 2) for side in (width, height))
        small = (WORK, max(2, round(height * WORK / width / 2) * 2)) if width >= height else (max(2, round(width * WORK / height / 2) * 2), WORK)
        fps = facts.fps or 30
        total = max(1, round((end - start) * fps))
        every = 2 if fps > 40 else 1  # At 60 frames a second people are found in every other one, and are half way between in the rest.
        read = _reader(facts, start, end, (width, height), 'rgb24')
        find = subprocess.Popen([*(finder or [str(helper())]), str(width), str(height), 'all'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        steady, depths = Steadier(fps=fps / every), DepthStream(model or _raw, every=max(1, round(fps / READS)))
        cuts, nears, greys, lights, levels = [], [], [], [], []
        size, asked = width * height * 3, []
        try:
            assert read.stdout and find.stdin and find.stdout
            with ThreadPoolExecutor(1) as aside:  # The distance beside the people: one uses the processor, the other the Neural Engine.
                while len(chunk := read.stdout.read(size)) == size:
                    if should_cancel():
                        raise JobCancelled()
                    rgb = np.frombuffer(chunk, np.uint8).reshape(height, width, 3)
                    little = cv2.resize(rgb, small, interpolation=cv2.INTER_AREA)
                    asked.append(aside.submit(depths.push, cv2.cvtColor(little, cv2.COLOR_RGB2BGR)))
                    if len(greys) % every == 0:
                        find.stdin.write(chunk)
                        find.stdin.flush()
                        mask = find.stdout.read(width * height)
                        if len(mask) < width * height:
                            raise RuntimeError('Could not find the people in this clip.')
                        cuts += steady.push(np.frombuffer(mask, np.uint8).reshape(height, width))
                    greys.append(cv2.cvtColor(little, cv2.COLOR_RGB2GRAY))
                    if len(greys) % max(1, round(fps)) == 1:
                        lights.append(living.light_of(rgb))
                        levels.append(float(little.mean() / 255))
                    if len(greys) % 10 == 0:
                        on_progress(min(60, len(greys) * 60 // total))
                    while len(asked) > 24:  # Not further ahead than a second.
                        nears += asked.pop(0).result()
                for each in asked:
                    nears += each.result()
                nears += depths.finish()
            cuts += steady.finish()
        finally:
            for process in (read, find):
                if process.poll() is None:
                    process.kill()
                process.wait()
        if not greys:
            raise ValueError('This part of the video could not be read.')
        masks = np.zeros((len(greys), height, width), np.uint8)
        for index in range(0, len(greys), every):
            masks[index] = cv2.GaussianBlur(cuts[index // every], (0, 0), EDGE_SOFTNESS)
            cuts[index // every] = None  # One copy of them is enough.
        between(masks, every)
        little = np.stack([cv2.resize(mask, (small[0] // 4, small[1] // 4), interpolation=cv2.INTER_AREA) for mask in masks])
        figure = followed(little)
        if figure.mean(axis=(1, 2)).max() >= SMALLEST / 2:
            close_up(facts, start, end, masks, boxes(figure, fps), every, [*(finder or [str(helper())])], lambda value: on_progress(60 + value * 22 // 100), should_cancel)
            little = np.stack([cv2.resize(mask, (small[0] // 4, small[1] // 4), interpolation=cv2.INTER_AREA) for mask in masks])
            figure = followed(little)
        near = np.stack([cv2.resize((each * 255).astype(np.uint8), (small[0] // 2, small[1] // 2), interpolation=cv2.INTER_AREA) for each in nears[:len(greys)]])
        who = how_near(figure, near, fps)
        on_progress(84)
        # The camera: each frame's homography from the first, in shares of the width, so it fits any size.
        moved, so_far = [np.eye(3)], np.eye(3)
        for index in range(1, len(greys)):
            if should_cancel():
                raise JobCancelled()
            grown = cv2.dilate(cv2.resize(little[index - 1], small, interpolation=cv2.INTER_LINEAR), np.ones((15, 15), np.uint8))
            so_far = step(greys[index - 1], greys[index], np.where(grown > 60, 0, 255).astype(np.uint8)) @ so_far
            moved.append(so_far / so_far[2, 2])
        unit = np.diag([small[0], small[0], 1.0])
        camera = np.stack([np.linalg.inv(unit) @ each @ unit for each in moved])
        folder.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(folder / 'study.npz', masks=masks, near=near, figure=figure, boxes=boxes(figure, fps), camera=camera, who=who)
        largest = float(figure.mean(axis=(1, 2)).max())
        light = np.median(np.array(lights), axis=0)
        (folder / 'facts.json').write_text(json.dumps({'frames': len(greys), 'fps': fps, 'mask': [width, height], 'near': [near.shape[2], near.shape[1]], 'largest': round(largest, 5),
                                                       'light': [round(float(each), 4) for each in light], 'level': round(float(np.median(levels)), 4)}))
        on_progress(90)
    return folder


# ---- The scene behind them ----------------------------------------------------------------------------------------

def hiding(mask: np.ndarray, others: np.ndarray) -> np.ndarray:
    """Where somebody is painted out: a little more than their outline, soft at its edge, and never over anybody else."""
    import cv2
    reach = max(3, round(max(mask.shape) * 0.014)) | 1
    grown = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach * 2 + 1, reach * 2 + 1)))
    soft = cv2.GaussianBlur(grown, (0, 0), reach * 0.45)
    return np.minimum(np.maximum(soft, mask), 255 - np.where(mask > 60, 0, others))


def people_apart_at(regions: tuple[np.ndarray, int], index: int, shape: tuple[int, int]) -> np.ndarray:
    """A region (people_apart.regions) at this frame: between two looks, some of each."""
    import cv2
    looks, every = regions
    at = min(index / every, len(looks) - 1)
    before, share = int(at), at - int(at)
    here = looks[before] if not share else cv2.addWeighted(looks[before], 1 - share, looks[min(before + 1, len(looks) - 1)], share, 0)
    return cv2.resize(here, shape[::-1], interpolation=cv2.INTER_LINEAR)


def cutouts(kept: dict, index: int) -> tuple[np.ndarray, np.ndarray]:
    """Everyone at this frame, and those the light and the dust are for."""
    import cv2
    everyone = kept['masks'][min(index, len(kept['masks']) - 1)]
    if 'region' in kept:  # Those chosen: between two looks, some of each.
        return everyone, cv2.multiply(everyone, people_apart_at((kept['region'], kept['every']), index, everyone.shape), scale=1 / 255)
    figure = kept['figure'][min(index, len(kept['figure']) - 1)].astype(np.uint8)
    reach = max(3, round(max(figure.shape) * 0.02)) | 1
    region = cv2.resize(cv2.dilate(figure, np.ones((reach, reach), np.uint8)) * 255, everyone.shape[::-1], interpolation=cv2.INTER_LINEAR)
    return everyone, np.where(region > 127, everyone, 0).astype(np.uint8)


def with_held(kept: dict, index: int) -> tuple[np.ndarray, np.ndarray]:
    """The cut-outs with what they hold, while there is something of them to blow away."""
    import cv2
    everyone, them = cutouts(kept, index)
    at = index - kept.get('held_from', 0)
    if 'held' not in kept or not 0 <= at < len(kept['held']) or not kept['held'][at].any():
        return everyone, them
    thing = cv2.resize(kept['held'][at], everyone.shape[::-1], interpolation=cv2.INTER_LINEAR)
    return np.maximum(everyone, thing), np.maximum(them, thing)


def spread_in(values: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """Values known where `weight` is, carried smoothly over where it is not (pulled up a pyramid and pushed down again)."""
    import cv2
    levels = [(values * weight[..., None], weight)]
    while min(levels[-1][1].shape) > 2:
        levels.append(tuple(cv2.pyrDown(each) for each in levels[-1]))
    value, share = levels.pop()
    value = value.reshape(*share.shape, -1)
    out = value / np.maximum(share, 1e-4)[..., None]
    for value, share in reversed(levels):
        up = cv2.pyrUp(out, dstsize=share.shape[::-1]).reshape(*share.shape, -1)
        out = value.reshape(*share.shape, -1) + up * (1 - np.clip(share, 0, 1))[..., None]
    return out


def fitted(now: np.ndarray, laid: np.ndarray, free: np.ndarray) -> np.ndarray:
    """How far from each pixel of `now` its like is in `laid` (both grey), in pixels, as one smooth sheet: found where `free`
    (0..1) and carried over the rest. What is near and what is far moved differently past the camera; no one homography says that."""
    import cv2
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    there = np.where(free > 0.5, now, laid)
    found = flow.calc(there, laid, None)
    back = flow.calc(laid, there, None)
    height, width = now.shape
    across, down = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))
    returned = cv2.remap(back, across + found[..., 0], down + found[..., 1], cv2.INTER_LINEAR)
    sure = (free > 0.5) & (np.abs(found + returned).max(axis=2) < 1.0) & (np.abs(found).max(axis=2) < width * 0.06)
    weight = cv2.resize(sure.astype(np.float32), (GRID, max(2, round(GRID * height / width))), interpolation=cv2.INTER_AREA)
    total = cv2.resize(np.where(sure[..., None], found, 0), weight.shape[::-1], interpolation=cv2.INTER_AREA)
    near, share = cv2.GaussianBlur(total, (0, 0), 2.5), cv2.GaussianBlur(weight, (0, 0), 2.5)
    return spread_in(near / np.maximum(share, 1e-3)[..., None], np.clip(share * 1.5, 0, 1)).astype(np.float32)


def holding(now: np.ndarray, scene: np.ndarray, sure: np.ndarray, them: np.ndarray, everyone: np.ndarray, tall: float) -> np.ndarray:
    """What they hold in a small frame (0..255), which the finder of people leaves out: a stick, a bag, a raised arm. It is where the
    frame differs from the scene behind (`sure`: where that is known), against them, and nobody else's."""
    import cv2
    off = cv2.GaussianBlur(cv2.absdiff(now, scene), (0, 0), 0.8).max(axis=2)
    bright = cv2.GaussianBlur(np.maximum(now, scene).max(axis=2), (0, 0), 0.8).astype(np.float32)  # In the dark a little is a lot.
    others = cv2.dilate(np.where(them > 60, 0, everyone), np.ones((9, 9), np.uint8)) > 60
    body = them > 100
    if not body.any():
        return np.zeros(them.shape, np.uint8)
    reach = cv2.distanceTransform((~body).astype(np.uint8), cv2.DIST_L2, 3) < tall * HOLDS
    clear, faint = (cv2.morphologyEx(((off > HOLDS_OFF * share + bright * 0.25 * share) & sure & ~others & reach).astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0 for share in (1.0, 0.35))
    # What is clearly there and against them, and from there on what is only just there: a black stick before a dark wall.
    gap = max(5, round(tall * 0.07) | 1)  # A dark sleeve before a dark wall leaves a gap between a hand and its arm.
    linked = cv2.dilate((clear | body).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (gap, gap)))
    _, groups = cv2.connectedComponents(linked)
    against = np.unique(groups[body])
    mine = clear & ~body & np.isin(groups, against[against > 0])
    if not mine.any():
        return np.zeros(them.shape, np.uint8)
    many, groups, facts, _ = cv2.connectedComponentsWithStats(cv2.dilate((faint & ~body | mine).astype(np.uint8), np.ones((7, 7), np.uint8)))
    grown = np.bincount(groups[mine], minlength=many) > 0.12 * facts[:, cv2.CC_STAT_AREA]  # Mostly guessed is not found.
    grown[0] = False
    mine |= grown[groups] & faint & ~body
    if mine.sum() > min(1.5 * body.sum(), 0.2 * (reach & sure & ~others & ~body).sum()):  # The scene does not fit here: rather a stick left behind than half the wall gone.
        return np.zeros(them.shape, np.uint8)
    return cv2.dilate(mine.astype(np.uint8) * 255, np.ones((3, 3), np.uint8))


def behind(facts: MediaFacts, start: float, end: float, kept: dict, first: int, last: int, on_progress: Callable[[int], None], should_cancel: Callable[[], bool],
           empty: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The scene without them for the frames `first` to `last`: one picture of it (RGB, seen from a frame between them and
    reaching past its edges), each frame's way into that picture (homographies in the plate's pixels from shares of the width),
    for each frame two small sheets one under the other: how far the picture has to give to fit it, in shares of the width,
    and how much lighter or darker the frame is there; and what they hold in each frame (0..255), which no finder of people sees. `empty`: nobody else is
    in it either, for a world of another moment that has them itself (time_stop.py)."""
    import cv2
    from PIL import Image
    from app.services import local_fill
    count = len(kept['masks'])
    last = min(last, count - 1)
    scale = min(1.0, 1920 / max(facts.width or 1920, facts.height or 1080))
    width, height = (round((side or 2) * scale / 2) * 2 for side in (facts.width, facts.height))
    base = round(first + (last - first) * 0.6)  # More of it shows the later it is.
    # Moments of the whole part, those round the dust closest together.
    looked = sorted({base, *np.linspace(0, count - 1, min(count, LONGEST_LOOK // 2)).round().astype(int).tolist(), *np.linspace(first, last, min(last - first + 1, LONGEST_LOOK // 2)).round().astype(int).tolist()})
    frames: dict[int, np.ndarray] = {}
    littles: dict[int, np.ndarray] = {}
    little = (WORK, max(2, round(height * WORK / width / 2) * 2)) if width >= height else (max(2, round(width * WORK / height / 2) * 2), WORK)
    read = _reader(facts, start, end, (width, height), 'rgb24', hardware=True)
    try:
        for index in range(count):
            if should_cancel():
                raise JobCancelled()
            chunk = read.stdout.read(width * height * 3)
            if len(chunk) < width * height * 3:
                break
            picture = np.frombuffer(chunk, np.uint8).reshape(height, width, 3)
            if index in looked:
                frames[index] = picture
            if first <= index <= last:
                littles[index] = cv2.resize(picture, little, interpolation=cv2.INTER_AREA)
    finally:
        read.kill()
        read.wait()
    base = min(frames, key=lambda each: abs(each - base))
    on_progress(15)
    room_x, room_y = round(width * PLATE_ROOM), round(height * PLATE_ROOM)
    canvas = (width + 2 * room_x, height + 2 * room_y)
    onto = np.array([[1, 0, room_x], [0, 1, room_y], [0, 0, 1]], float) @ np.diag([width, width, 1.0])  # From shares of the width, at the base frame.
    camera = kept['camera']
    way = lambda index: onto @ camera[base] @ np.linalg.inv(camera[min(index, len(camera) - 1)])  # noqa: E731
    pixels = np.diag([1 / width, 1 / width, 1.0])

    def covers(index: int) -> tuple[np.ndarray, np.ndarray]:
        everyone, them = cutouts(kept, index)
        return (hiding(everyone, np.zeros_like(everyone)), everyone) if empty else (hiding(them, everyone), them)
    # Where the scene is wanted: everywhere they stand while they are painted out.
    wanted = theirs = np.zeros(canvas[::-1], np.uint8)
    for index in range(first, last + 1, max(1, (last - first) // 40)):
        hidden, _ = covers(index)
        wanted = np.maximum(wanted, cv2.warpPerspective(hidden, way(index) @ np.diag([1 / hidden.shape[1], 1 / hidden.shape[1], 1.0]), canvas))
        if empty:  # The place they themselves stand in is looked at closely, the others' hardly ever.
            theirs = np.maximum(theirs, cv2.warpPerspective(hiding(cutouts(kept, index)[1], np.zeros_like(hidden)), way(index) @ np.diag([1 / hidden.shape[1], 1 / hidden.shape[1], 1.0]), canvas))
    # What they hold reaches further than they do: the scene has to be known there too, though the base may give it.
    tall = float(np.percentile(kept['boxes'][first:last + 1, 3] - kept['boxes'][first:last + 1, 1], 90)) * height
    small_reach = max(5, round(tall * HOLDS / 4)) | 1
    wide = cv2.resize(cv2.dilate(cv2.resize(wanted, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (small_reach * 2 + 1,) * 2)), canvas, interpolation=cv2.INTER_LINEAR) > 8
    wanted = cv2.dilate(wanted, np.ones((25, 25), np.uint8)) > 8
    quarter = np.diag([little[0] / width, little[0] / width, 1.0])
    half = tuple(max(2, round(side * little[0] / width)) for side in canvas)
    wanted_little = cv2.resize(wanted.astype(np.uint8), half, interpolation=cv2.INTER_AREA) > 0
    whole = {index: cv2.resize(frame, little, interpolation=cv2.INTER_AREA) for index, frame in frames.items()}
    unit = np.diag([1 / little[0], 1 / little[0], 1.0])  # A small frame's pixels to shares of the width.

    def clear_of(index: int) -> np.ndarray:
        """Where a small frame shows the scene: well clear of them, as they are found just before and just after too. Somebody
        else half hidden behind them is not taken from this moment, or they would be put together from two that do not fit."""
        near = [covers(min(max(0, index + by), count - 1))[1] for by in (-2, 0, 2)]
        hidden = cv2.dilate(cv2.resize(np.maximum.reduce(near), little, interpolation=cv2.INTER_LINEAR), np.ones((15, 15), np.uint8))
        others = cv2.resize(cutouts(kept, index)[0], little, interpolation=cv2.INTER_LINEAR)
        many, groups = cv2.connectedComponents(((others > 90) & (hidden < 128)).astype(np.uint8))
        touching = np.unique(groups[cv2.dilate(hidden, np.ones((7, 7), np.uint8)) > 127])
        half_hidden = np.isin(groups, touching[touching > 0]).astype(np.uint8) * 255 if many > 1 else np.zeros_like(hidden)
        return 255 - np.maximum(hidden, cv2.dilate(half_hidden, np.ones((13, 13), np.uint8)))
    clears = {index: clear_of(index) for index in frames}

    def shown(index: int, to: np.ndarray) -> np.ndarray:
        return cv2.erode(cv2.warpPerspective(clears[index], quarter @ to @ unit, half), np.ones((3, 3), np.uint8)) > 250

    def laid(index: int, to: np.ndarray) -> np.ndarray:
        return cv2.warpPerspective(whole[index], quarter @ to @ unit, half)
    def others_at(index: int, to: np.ndarray) -> np.ndarray:
        """Where anybody at all stands in a small frame: they move on, and say nothing of the light on the scene."""
        everyone = cv2.resize(cv2.dilate(cutouts(kept, index)[0], np.ones((9, 9), np.uint8)), little, interpolation=cv2.INTER_LINEAR)
        return cv2.warpPerspective(everyone, quarter @ to @ unit, half) > 60
    base_little, base_clear = laid(base, way(base)), shown(base, way(base))
    base_others = others_at(base, way(base))
    clears_at = cv2.warpPerspective(clears[base], quarter @ way(base) @ unit, half, borderValue=255)
    beside = clears_at < 255  # Whoever the base leaves out is wanted whole.
    wanted_little |= cv2.dilate(beside.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    wanted |= cv2.resize(wanted_little.astype(np.uint8), canvas, interpolation=cv2.INTER_NEAREST) > 0
    wide_little = wanted_little | (cv2.resize(wide.astype(np.uint8), half, interpolation=cv2.INTER_AREA) > 0)
    base_grey = cv2.cvtColor(base_little, cv2.COLOR_RGB2GRAY)
    rows = np.meshgrid(np.arange(half[0], dtype=np.float32), np.arange(half[1], dtype=np.float32))

    def lined_up(index: int) -> tuple:
        """A small frame as it would look from the base, in its light, where it shows the scene, and how it got there."""
        to = way(index)
        if index == base:
            return base_little, base_clear, to, None, None
        # The small errors of following it frame by frame add up: lined up with the base once more, then piece by piece.
        grey = cv2.cvtColor(laid(index, to), cv2.COLOR_RGB2GRAY)
        to = np.linalg.inv(quarter) @ step(grey, base_grey, np.where(shown(index, to) & base_clear, 255, 0).astype(np.uint8)) @ quarter @ to
        here, there = laid(index, to), shown(index, to)
        free = (there & base_clear & ~base_others & ~others_at(index, to)).astype(np.float32)
        shift = fitted(base_grey, cv2.cvtColor(here, cv2.COLOR_RGB2GRAY), free)
        moved = cv2.resize(shift, half, interpolation=cv2.INTER_LINEAR)
        across, down = rows[0] + moved[..., 0], rows[1] + moved[..., 1]
        here, there = cv2.remap(here, across, down, cv2.INTER_LINEAR), cv2.remap(there.astype(np.uint8) * 255, across, down, cv2.INTER_LINEAR) > 250
        small = shift.shape[1::-1]
        weight = cv2.resize(free, small, interpolation=cv2.INTER_AREA)
        tint = spread_in(cv2.resize((base_little.astype(np.float32) - here) * free[..., None], small, interpolation=cv2.INTER_AREA) / np.maximum(weight, 1e-3)[..., None], weight)
        tint = np.clip(cv2.GaussianBlur(tint.astype(np.float32), (0, 0), 3), -40, 40)
        return np.clip(here + cv2.resize(tint, half, interpolation=cv2.INTER_LINEAR), 0, 255).astype(np.uint8), there, to, shift, tint

    # Moments well apart say together what is there, so a leg the finder missed in one of them is voted out.
    apart: list[int] = []
    for each in sorted(frames, key=lambda each: abs(each - base)):
        if all(abs(each - other) >= max(2, count / (end - start) * 0.3) for other in apart):
            apart.append(each)
    with ThreadPoolExecutor(4) as several:
        ready = dict(zip(apart[:24], several.map(lined_up, apart[:24])))
    if should_cancel():
        raise JobCancelled()
    on_progress(35)
    softly = lambda picture: cv2.GaussianBlur(picture, (0, 0), 2.5)  # noqa: E731
    looks = np.stack([np.where(each[1][..., None], softly(each[0]).astype(np.int16), 999)[wide_little] for each in ready.values()])
    votes = (looks[..., 0] < 999).sum(axis=0)
    looks.sort(axis=0)
    agreed = np.zeros((*wanted_little.shape, 3), np.int16)
    agreed[wide_little] = np.take_along_axis(looks, np.repeat(np.maximum(0, (votes - 1) // 2)[None, :, None], 3, axis=2), axis=0)[0]
    voted = np.zeros(wanted_little.shape, bool)
    voted[wide_little] = votes >= 4

    unlike = np.clip(4 + 0.3 * agreed.max(axis=2), 8, 30)  # In the dark a little is a lot.
    tall_little = tall * little[0] / width
    looks = np.stack([np.where(each[1][..., None], each[0].astype(np.int16), 999)[wide_little] for each in ready.values()])
    looks.sort(axis=0)
    usual = np.zeros((*wanted_little.shape, 3), np.uint8)  # The same, not softened: for what is thin.
    usual[wide_little] = np.clip(np.take_along_axis(looks, np.repeat(np.maximum(0, (votes - 1) // 2)[None, :, None], 3, axis=2), axis=0)[0], 0, 255)

    @lru_cache(None)
    def true_of(index: int) -> np.ndarray:
        """Where a moment shows the scene and nothing else: not what the others say is not there, nor what they hold in it."""
        picture, there, to = ready[index][:3]
        odd = (voted & (np.abs(softly(picture).astype(np.int16) - agreed).max(axis=2) > unlike)).astype(np.uint8)
        everyone, them = (cv2.warpPerspective(cv2.resize(each, little, interpolation=cv2.INTER_LINEAR), quarter @ to @ unit, half) for each in (cutouts(kept, index)[0], covers(index)[1]))
        there = there & (cv2.dilate(holding(picture, usual, voted, them, everyone, tall_little), np.ones((7, 7), np.uint8)) == 0)
        return there & (cv2.dilate(cv2.morphologyEx(odd, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)), np.ones((9, 9), np.uint8)) == 0)
    # As few moments as will do, each giving as much as it can: what stands behind them comes whole, not in slivers.
    # A moment is only used if it fits round the hidden place: walking on past things, what was filmed long before no longer does.
    ring = (cv2.dilate(255 - clears_at, np.ones((61, 61), np.uint8)) > 127) & base_clear
    soft_base = softly(base_little).astype(np.int16)

    def misfit(index: int) -> float:
        both = ring & ready[index][1]
        if both.sum() < 0.15 * max(1, ring.sum()):
            return 255.0
        return float(np.sqrt((np.abs(softly(ready[index][0]).astype(np.int16) - soft_base).max(axis=2)[both].astype(np.float32) ** 2).mean()))
    fits = {index: misfit(index) for index in ready if index != base}
    gives = {index: ready[index][1] for index, off in fits.items() if off < FITS}
    logger.debug('Moments for the scene behind: %s', {index: round(off, 1) for index, off in sorted(fits.items())})
    plate, seen = np.zeros((*canvas[::-1], 3), np.uint8), np.zeros(canvas[::-1], np.uint8)
    left, used = wanted_little.copy(), []
    around = cv2.dilate(wanted_little.astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
    enough = max(12, 0.015 * wanted_little.sum())
    full = np.meshgrid(np.arange(canvas[0], dtype=np.float32), np.arange(canvas[1], dtype=np.float32))
    def lay(index: int, there: np.ndarray) -> None:
        """Puts what a moment shows (`there`) into the plate, where nothing is yet."""
        nonlocal plate
        _, _, to, shift, tint = ready[index]
        large = cv2.warpPerspective(frames[index], to @ pixels, canvas)
        if shift is not None:
            moved = cv2.resize(shift, canvas, interpolation=cv2.INTER_CUBIC) * (canvas[0] / half[0])
            large = cv2.remap(large, full[0] + moved[..., 0], full[1] + moved[..., 1], cv2.INTER_CUBIC)
            large = np.clip(large + cv2.resize(tint, canvas, interpolation=cv2.INTER_LINEAR), 0, 255).astype(np.uint8)
        place = cv2.resize(there.astype(np.uint8) * 255, canvas, interpolation=cv2.INTER_LINEAR) > 127
        new = place & (seen == 0)
        soft = cv2.GaussianBlur(new.astype(np.float32), (0, 0), 3.0)[..., None] * place[..., None]  # Over the seam where both know it.
        soft = np.where((seen > 0)[..., None], soft, new[..., None])
        plate = (plate + (large.astype(np.float32) - plate) * soft).astype(np.uint8)
        seen[new] = 1
    while len(used) < 10:
        worth = {index: (left & there).sum() / (1 + (fits[index] / 8) ** 2) for index, there in gives.items() if index not in used}
        index = max(worth, key=worth.get, default=base)
        if index == base or len(used) == 9 or (left & gives[index]).sum() < enough:
            index = base  # Last, for all that is round the hidden place.
        if base in used:
            break
        if should_cancel():
            raise JobCancelled()
        used.append(index)
        there = true_of(index)
        if index != base:
            there &= around
        lay(index, there)
        left &= ~there
        on_progress(35 + 3 * len(used))
    # What the base itself shows them holding was voted out of it, and comes from the moment that fits best.
    for index in sorted(gives, key=fits.get)[:6]:
        left = wide_little & (cv2.resize(seen, half, interpolation=cv2.INTER_AREA) == 0)
        there = left & true_of(index)
        if there.sum() > 12:
            lay(index, cv2.dilate(there.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
    holes = wanted & (seen == 0)
    near_ = wanted if not empty else holes & (cv2.dilate(theirs, np.ones((25, 25), np.uint8)) > 8)
    if holes.any() and near_.any():  # Never seen: filled in from what is round it.
        down, across = np.flatnonzero(near_.any(axis=1)), np.flatnonzero(near_.any(axis=0))
        more = round(max(down[-1] - down[0], across[-1] - across[0]) * 0.35) + 24
        top, bottom, left, right = max(0, down[0] - more), min(canvas[1], down[-1] + more), max(0, across[0] - more), min(canvas[0], across[-1] + more)
        part, missing = plate[top:bottom, left:right], seen[top:bottom, left:right] == 0
        rough = cv2.inpaint(cv2.resize(part, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.resize(missing.astype(np.uint8), None, fx=0.25, fy=0.25, interpolation=cv2.INTER_NEAREST), 5, cv2.INPAINT_TELEA)
        part = np.where(missing[..., None], cv2.resize(rough, part.shape[1::-1], interpolation=cv2.INTER_CUBIC), part)
        if local_fill.available():
            wants = holes[top:bottom, left:right]
            filled = np.asarray(local_fill.fill(Image.fromarray(part), Image.fromarray((cv2.dilate(wants.astype(np.uint8), np.ones((9, 9), np.uint8)) * 255))))
            soft = cv2.GaussianBlur(cv2.dilate(wants.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 2.0)[..., None]
            part = (part + (filled.astype(np.float32) - part) * soft).astype(np.uint8)
        plate[top:bottom, left:right] = part
        if empty:
            seen[top:bottom, left:right] = np.where(holes[top:bottom, left:right], 2, seen[top:bottom, left:right])
    if empty and (seen == 0).any():  # Roughly will do.
        eighth = lambda each: cv2.resize(each, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA)  # noqa: E731
        known_ = eighth((seen > 0).astype(np.float32))
        rough = spread_in(eighth(plate * (seen > 0)[..., None].astype(np.float32)) / np.maximum(known_, 1e-3)[..., None], known_)
        plate = np.where((seen == 0)[..., None], np.clip(cv2.resize(rough, canvas, interpolation=cv2.INTER_LINEAR), 0, 255), plate).astype(np.uint8)
    known = cv2.erode(((seen == 1) & ~holes).astype(np.uint8), np.ones((5, 5), np.uint8)) * 255
    on_progress(70)
    # Each frame fitted to the plate by what is round them, so the ground they stand on is the ground that is laid there.
    plate_grey = cv2.cvtColor(plate, cv2.COLOR_RGB2GRAY)
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    # Whoever else stands in the plate has moved on in most frames: they say nothing of the light on the scene.
    others = cutouts(kept, base)[0]
    others = cv2.warpPerspective(cv2.dilate(others, np.ones((9, 9), np.uint8)), way(base) @ np.diag([1 / others.shape[1], 1 / others.shape[1], 1.0]), canvas)
    lit = np.where(others > 60, 0, known).astype(np.uint8)

    def fit(index: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        now = littles.get(index, littles[max(littles)])
        hidden, (everyone, them) = covers(index)[0], cutouts(kept, index)
        clear = cv2.resize(cv2.dilate(np.maximum(hidden, them), np.ones((15, 15), np.uint8)), little, interpolation=cv2.INTER_LINEAR) < 10
        clear &= cv2.resize(cv2.dilate(everyone, np.ones((9, 9), np.uint8)), little, interpolation=cv2.INTER_LINEAR) < 60
        everyone = cv2.resize(everyone, little, interpolation=cv2.INTER_LINEAR)
        to, grey = way(index) @ unit, cv2.cvtColor(now, cv2.COLOR_RGB2GRAY)
        free = clear & (cv2.warpPerspective(known, to, little, flags=flags) > 250)
        to = to @ step(grey, cv2.warpPerspective(plate_grey, to, little, flags=flags), np.where(free, 255, 0).astype(np.uint8))
        to /= to[2, 2]
        free = (clear & (cv2.warpPerspective(lit, to, little, flags=flags) > 250)).astype(np.float32)
        shift = fitted(grey, cv2.warpPerspective(plate_grey, to, little, flags=flags), free)
        small = shift.shape[1::-1]
        across, down = np.meshgrid(np.arange(little[0], dtype=np.float32), np.arange(little[1], dtype=np.float32))
        moved = cv2.resize(shift, little, interpolation=cv2.INTER_LINEAR)
        laid = cv2.remap(cv2.warpPerspective(plate, to, little, flags=flags), across + moved[..., 0], down + moved[..., 1], cv2.INTER_LINEAR)
        # Only the light just round them counts, or the far side of the picture would colour the place where they stood.
        def light(free: np.ndarray) -> np.ndarray:
            weight = cv2.resize(free, small, interpolation=cv2.INTER_AREA)
            tint = spread_in(cv2.resize((now.astype(np.float32) - laid) * free[..., None], small, interpolation=cv2.INTER_AREA) / np.maximum(weight, 1e-3)[..., None], weight)
            return np.clip(cv2.GaussianBlur(tint.astype(np.float32), (0, 0), 1.6), -50, 50) / 255
        tint, sure, held = light(free), cv2.warpPerspective(known, to, little, flags=flags) > 200, np.zeros(now.shape[:2], np.uint8)
        small_them = cv2.resize(them, little, interpolation=cv2.INTER_LINEAR)
        for _ in range(2):  # What they hold is no shadow on the scene: found, it is left out, and what is left of it found again.
            there = np.clip(laid + cv2.resize(tint, little, interpolation=cv2.INTER_LINEAR) * 255, 0, 255).astype(np.uint8)
            found = holding(now, there, sure, small_them, everyone, tall_little)
            if not found.any():
                break
            held = found
            tint = light(np.where(cv2.dilate(held, np.ones((7, 7), np.uint8)) > 0, 0, free).astype(np.float32))
        there = np.clip(laid + cv2.resize(tint, little, interpolation=cv2.INTER_LINEAR) * 255, 0, 255).astype(np.uint8)
        hint = (cv2.GaussianBlur(cv2.absdiff(now, there), (0, 0), 0.8).max(axis=2) > 4 + 0.05 * now.max(axis=2)) & sure & (cv2.dilate(np.where(small_them > 60, 0, everyone), np.ones((9, 9), np.uint8)) <= 60)
        sheet = np.zeros((2 * shift.shape[0], shift.shape[1], 4), np.float32)
        sheet[:shift.shape[0], :, :2], sheet[shift.shape[0]:, :, :3] = shift / little[0], tint
        return to @ np.linalg.inv(unit), sheet, held, hint
    ways, sheets, held, hints = [], [], [], []
    with ThreadPoolExecutor(4) as several:
        for at in range(first, last + 1, 16):
            if should_cancel():
                raise JobCancelled()
            for to, sheet, hold, hint in several.map(fit, range(at, min(last + 1, at + 16))):
                ways.append(to)
                sheets.append(sheet)
                held.append(hold)
                hints.append(hint)
            on_progress(70 + 28 * (at - first) // max(1, last - first))
    # Eased, so the ground does not tremble: the correction together with the sheet, never the camera's own movement.
    ways_, sheets_ = np.stack(ways), np.stack(sheets)
    if len(ways_) > 4:
        own = np.stack([np.linalg.inv(way(index)) @ each for index, each in zip(range(first, last + 1), ways_)])
        own /= own[:, 2:, 2:]
        smooth = lambda table: cv2.GaussianBlur(table.reshape(len(table), -1), (1, 9), 0, borderType=cv2.BORDER_REPLICATE).reshape(table.shape)  # noqa: E731
        ways_ = np.stack([way(index) @ each for index, each in zip(range(first, last + 1), smooth(own.astype(np.float64)))])
        sheets_ = smooth(sheets_)
    # A thing is there in the frames before and after too; a flicker of the picture is not.
    held_ = np.stack(held)
    grown = lambda by: np.stack([cv2.dilate(each, np.ones((by, by), np.uint8)) for each in held_])  # noqa: E731
    near, close, end_ = grown(max(11, round(tall_little * 0.12) | 1)), grown(5), len(held_) - 1
    sides = [(abs(k - 1), k + 1 if k < end_ else max(0, k - 1)) for k in range(len(held_))] if end_ else [(0, 0)]
    steady = [np.maximum(np.minimum(held_[k], np.maximum(near[a], near[b])), np.minimum(close[a], close[b])) for k, (a, b) in enumerate(sides)]
    for k in range(1, end_):  # Found just before and just after, a black stick on a black wall is there in between too, however faint.
        both = np.minimum(near[max(0, k - 3):k].max(axis=0), near[k + 1:k + 4].max(axis=0))
        steady[k] = np.maximum(steady[k], cv2.dilate(np.where(hints[k], both, 0).astype(np.uint8), np.ones((3, 3), np.uint8)))
    return plate, ways_, sheets_.astype(np.float16), np.stack([cv2.GaussianBlur(each, (0, 0), 0.8) for each in steady])


# ---- Making it ----------------------------------------------------------------------------------------------------

def gone_by(to_dust: str, at: float, seconds: float) -> float:
    """How far they have gone, 0..1, as dust or through the ring."""
    if not to_dust.endswith('ring'):
        return living.dusted(to_dust, at, seconds)
    through = teleport.progress(to_dust.startswith('form'), at, seconds)
    return 1 - through if to_dust.startswith('form') else through


def dusty(to_dust: str, frames: int, fps: float) -> tuple[int, int]:
    """The first and the last frame with something of them gone."""
    gone = [k for k in range(frames) if gone_by(to_dust, k / fps, frames / fps) > 0]
    return (gone[0], gone[-1]) if gone else (0, -1)


def records(kept: dict, facts: dict, size: tuple[int, int], weather: str, amount: float, energy: str, to_dust: str, seed: float,
            plate: tuple[int, np.ndarray] | None = None, rings: np.ndarray | None = None, stops: 'time_stop.Stops | None' = None) -> bytes:
    """Every frame as living_render reads it: a Frame, whose camera stands still, a Film and a Ring. `plate`: its first frame, the
    ways into it; `rings`: teleport.plan."""
    width, height = size
    kind, _, hue = energy.partition('-')
    lights = (living.LIGHTS.index(kind) + 1.0, float(living.HUES.index(hue))) if hue else (0.0, 0.0)
    count, fps, mist = facts['frames'], facts['fps'], living.RAIN_MIST * amount if weather == 'rain' else 0.0
    middle, out = np.array([0.5, 0.5 * height / width, 1.0]), []
    for index in range(count):
        at = kept['camera'][index] @ middle
        pan = (at[:2] / at[2] - middle[:2]) * width
        box = kept['boxes'][index] * np.array([width, height, width, height])
        gone = gone_by(to_dust, index / fps, count / fps)
        out.append(struct.pack(living.FRAME, 0.0, 0.0, 0.0, 1.0, width / 2, height / 2, 0.0, 0.0, (index if stops is None else stops.clock[index]) / fps, 0.0, mist, seed, *facts['light'], 0.0,
                               float(WEATHERS.index(weather)), amount, float(kept['who'][index]), facts['level'], gone if rings is None else 0.0, float(to_dust.endswith('gold')), *box, *lights, 0.0, 0.0 if stops is None else stops.calm[index], *pan))
        painted, rows = 0.0, np.eye(3)
        if plate and (gone > 0 or stops is not None):
            here = min(max(0, index - plate[0]), len(plate[1]) - 1)
            painted = min(1.0, gone / 0.05) if stops is None else 0.0
            rows = plate[1][here] @ np.diag([1 / width, 1 / width, 1.0])
        out.append(struct.pack('<16f', (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, float(not to_dust.startswith('form')), painted, *rows[0], 0.0, *rows[1], 0.0, *rows[2], 0.0))
        out.append((rings[index] if rings is not None else np.zeros(teleport.NUMBERS, np.float32)).astype('<f4').tobytes())
    return b''.join(out)


def taken_up(kept: dict, index: int, size: tuple[int, int]) -> np.ndarray:
    """What those who go fill in this frame, with what they hold, in pixels (left, top, right, bottom)."""
    them = with_held(kept, index)[1] > 100
    if them.sum() < 20:
        return kept['boxes'][index] * np.array([*size, *size])
    down, across = np.flatnonzero(them.any(axis=1)), np.flatnonzero(them.any(axis=0))
    return np.array([across[0] / them.shape[1] * size[0], down[0] / them.shape[0] * size[1], (across[-1] + 1) / them.shape[1] * size[0], (down[-1] + 1) / them.shape[0] * size[1]])


def without_ground(them: np.ndarray, own: np.ndarray, sharp: np.ndarray, near: np.ndarray, level: float, little: tuple[int, int]) -> np.ndarray:
    """Those who go with what they hold (`them`; `own`: without it), less what is only ground. Where the filled scene does not fit,
    a patch of the place beside them passes for something they hold. It is solid, and much farther off than they are (`near`
    against `level`, 0..255); so is an arm at times, but the finder with the fine edge (`sharp`) sees that as somebody's."""
    import cv2
    grain = np.ones((9, 9), np.uint8)
    solid = cv2.dilate(cv2.morphologyEx(cv2.resize(((them > 100) & (own < 100)).astype(np.uint8), little, interpolation=cv2.INTER_NEAREST), cv2.MORPH_OPEN, grain), grain) > 0
    somebody = cv2.dilate(cv2.resize(sharp, little, interpolation=cv2.INTER_AREA), grain) > 100
    ground = solid & ~somebody & (cv2.resize(near, little, interpolation=cv2.INTER_LINEAR) < 0.65 * level)
    return np.where(cv2.resize(ground.astype(np.uint8), them.shape[::-1], interpolation=cv2.INTER_NEAREST) > 0, own, them).astype(np.uint8)


def outlines(facts: MediaFacts, start: float, end: float, kept: dict, known: dict, plate: tuple[int, np.ndarray], scene: np.ndarray, sheets: list[np.ndarray], frames: np.ndarray,
             should_cancel: Callable[[], bool], finder: list[str] | None = None, rim: float | None = None) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """For the frames with the ring: those who go, with what they hold, and everyone, each cut closely. Through the ring another
    place is seen round them, where dust forgives a strip of wall beside a cheek. So only what the finder with the fine edge sees counts,
    and what is truly unlike the scene behind: unlike everything within a few pixels, for the filled scene is never laid to the pixel.
    `rim`: they themselves, not what they hold, are cut back this far at most (a share of the width): a white shirt before a
    white floor is like it all over."""
    import cv2
    width, height = known['mask']
    little = (WORK, max(2, round(height * WORK / width))) if width >= height else (max(2, round(width * WORK / height)), WORK)
    first, ways = plate
    size, wanted, fine = width * height * 3, set(int(each) for each in frames), {}
    earliest, latest = min(wanted), max(wanted)
    to_plate = np.diag([1 / little[0], 1 / little[0], 1.0])
    across, down = np.meshgrid(np.arange(little[0], dtype=np.float32) + 0.5, np.arange(little[1], dtype=np.float32) + 0.5)
    close_by, round_ = np.ones((9, 9), np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))

    def closely(index: int, rgb: np.ndarray, sharp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        everyone, them = with_held(kept, index)
        own = None if rim is None else cutouts(kept, index)[1]
        if own is not None:
            them = without_ground(them, own, sharp, kept['near'][min(index, len(kept['near']) - 1)], 255 * float(kept['who'][min(index, len(kept['who']) - 1)]), little)
        way, sheet = ways[min(max(0, index - first), len(ways) - 1)] @ to_plate, sheets[index].astype(np.float32)
        rows = sheet.shape[0] // 2
        shift, tint = (cv2.resize(part, little, interpolation=cv2.INTER_LINEAR) for part in (sheet[:rows, :, :2] * little[0], sheet[rows:, :, :3] * 255))
        x, y = across + shift[..., 0], down + shift[..., 1]
        deep = way[2, 0] * x + way[2, 1] * y + way[2, 2]
        there = cv2.remap(scene, ((way[0, 0] * x + way[0, 1] * y + way[0, 2]) / deep - 0.5).astype(np.float32), ((way[1, 0] * x + way[1, 1] * y + way[1, 2]) / deep - 0.5).astype(np.float32),
                          cv2.INTER_AREA if scene.shape[1] < little[0] else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) + tint
        now, there = cv2.GaussianBlur(cv2.resize(rgb, little, interpolation=cv2.INTER_AREA).astype(np.float32), (0, 0), 0.8), cv2.GaussianBlur(there, (0, 0), 0.8)
        off = np.maximum(now - cv2.dilate(there, close_by), cv2.erode(there, close_by) - now).max(axis=2)
        unlike = cv2.morphologyEx((off > 5 + 0.10 * now.max(axis=2)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

        def deep_in(on: np.ndarray) -> np.ndarray:
            return cv2.distanceTransform(cv2.copyMakeBorder(on, 0, 1, 0, 0, cv2.BORDER_REPLICATE), cv2.DIST_L2, 3)[:-1]

        def trimmed(whole: np.ndarray, own: np.ndarray | None = None) -> np.ndarray:
            """Cut back from its edge to where it is unlike the scene; never into it, whatever colour somebody wears."""
            on = (cv2.resize(whole, little, interpolation=cv2.INTER_AREA) > 127).astype(np.uint8)
            if not on.any():
                return on
            inner = deep_in(on)
            kept_ = on & (unlike | (inner > 0.7 * inner.max()).astype(np.uint8) | (cv2.resize(sharp, little, interpolation=cv2.INTER_AREA) > 127).astype(np.uint8))
            if own is not None:
                kept_ |= on & (deep_in((cv2.resize(own, little, interpolation=cv2.INTER_AREA) > 127).astype(np.uint8)) > rim * little[0]).astype(np.uint8)
            kept_ = cv2.morphologyEx(cv2.copyMakeBorder(kept_, 20, 20, 20, 20, cv2.BORDER_REPLICATE), cv2.MORPH_CLOSE, round_)[20:-20, 20:-20] & on
            _, holes = cv2.connectedComponents(1 - kept_)
            open_ = np.unique(holes[on == 0])
            kept_ = np.where((holes > 0) & ~np.isin(holes, open_[open_ > 0]), 1, kept_).astype(np.uint8) & on
            # A scrap by itself, away from anybody, is no part of them.
            many, parts, sizes, _ = cv2.connectedComponentsWithStats(kept_)
            if many > 2:
                bodies = np.isin(parts, 1 + np.flatnonzero(sizes[1:, cv2.CC_STAT_AREA] > 0.1 * sizes[1:, cv2.CC_STAT_AREA].max()))
                by = cv2.distanceTransform((~bodies).astype(np.uint8), cv2.DIST_L2, 3)
                for one in range(1, many):
                    here = parts == one
                    if not bodies[here].any() and by[here].min() > 0.02 * sizes[1:, cv2.CC_STAT_HEIGHT].max():
                        kept_[here] = 0
            return kept_
        return trimmed(them, own), trimmed(everyone)

    def settled(index: int, which: int) -> np.ndarray:
        """As it is in most of the frames about this one: a white sleeve before a white wall is unlike it in some, like it in others."""
        whole = with_held(kept, index)[1 - which]
        about = [cuts[k][which] for k in range(index - 4, index + 5) if k in cuts]
        votes = np.sum([cv2.dilate(each, np.ones((3, 3), np.uint8)) for each in about], axis=0) >= 0.34 * len(about)
        kept_ = (cuts[index][which] | votes.astype(np.uint8)) * 255
        return np.minimum(whole, np.maximum(fine[index], cv2.resize(cv2.GaussianBlur(kept_, (0, 0), 0.9), (width, height), interpolation=cv2.INTER_LINEAR)))

    cuts: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    read = _reader(facts, start, end, (width, height), 'rgb24')
    find = subprocess.Popen([*(finder or [str(helper())]), str(width), str(height)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for index in range(latest + 1):
            chunk = read.stdout.read(size)
            if len(chunk) < size:
                break
            if index < earliest:
                continue
            if should_cancel():
                raise JobCancelled()
            find.stdin.write(chunk)
            find.stdin.flush()
            mask = find.stdout.read(width * height)
            if len(mask) < width * height:
                raise RuntimeError('Could not find the people in this clip.')
            fine[index] = cv2.GaussianBlur(np.frombuffer(mask, np.uint8).reshape(height, width), (0, 0), EDGE_SOFTNESS)
            cuts[index] = closely(index, np.frombuffer(chunk, np.uint8).reshape(height, width, 3), fine[index])
    finally:
        for process in (read, find):
            if process.poll() is None:
                process.kill()
            process.wait()
    return {index: (settled(index, 0), settled(index, 1)) for index in cuts}


def before_ring(kept: dict, known: dict, place: Path, who: list[list[float]] | None, start: float, rings: np.ndarray) -> tuple[np.ndarray, int] | None:
    """The part of the picture that belongs to others who stand nearer than the ring, as people_apart.regions gives it. Said once
    for the whole of it: somebody who is now before it and now behind it would flicker."""
    import cv2
    while_ = np.flatnonzero(rings[:, 4] > 0)
    people = json.loads((place / 'people.json').read_text())['people']
    if not len(while_) or not people:
        return None
    figure, chosen, out, every = kept['figure'], kept.get('region'), None, 1
    for each in people:
        region, every = people_apart.regions(place, [[each['at'], each['x'], each['y']]], start, kept['near'], kept['masks'])
        at = min(len(figure) - 1, max(0, round((each['at'] - start) * known['fps'])))
        x, y = min(figure.shape[2] - 1, int(each['x'] * figure.shape[2])), min(figure.shape[1] - 1, int(each['y'] * figure.shape[1]))
        if (chosen is not None and any(abs(a - each['at']) < 0.01 and abs(b - each['x']) < 0.01 and abs(c - each['y']) < 0.01 for a, b, c in who or [])) or (chosen is None and figure[at, y, x]):
            continue  # They go themselves.
        theirs = np.zeros(figure.shape, bool)
        for index in while_:
            here = cv2.resize(region[min(index // every, len(region) - 1)], figure.shape[:0:-1], interpolation=cv2.INTER_AREA) > 127
            theirs[index] = here & ~figure[index] & (cv2.resize(kept['masks'][min(index, len(kept['masks']) - 1)], figure.shape[:0:-1], interpolation=cv2.INTER_AREA) > 127)
        seen = [index for index in while_ if theirs[index].any()]
        if seen and np.median((how_near(theirs, kept['near'], known['fps']) - kept['who'])[seen]) > 0.01:
            out = region if out is None else np.maximum(out, region)
    return None if out is None else (out, every)


def make(facts: MediaFacts, start: float, end: float, weather: str = 'none', amount: float = 0.5, energy: str = 'none', to_dust: str = 'none',
         on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False, finder: list[str] | None = None, model=None,
         who: list[list[float]] | None = None, apart: list[str] | None = None, place: tuple[MediaFacts, float] | None = None, freeze: tuple[float, float] | None = None) -> Path:
    """The part start..end (source seconds) with the effects, with its sound. Made once for each choice. `who`: those the light
    and the dust are for, as places on them (people_apart); none is the largest group. `place`: a photo, or a video and a moment in
    it, seen through the ring of a teleport. `freeze`: when time stands still round them (seconds into the part), and for how long."""
    check(weather, amount, energy, to_dust, end - start, freeze)
    if not SECONDS[0] <= end - start <= SECONDS[1]:
        raise ValueError('Weather, light and dust work on a part from half a second to a minute long. Cut the clip shorter first.')
    who = who if who and for_somebody(energy, to_dust, freeze) else None
    target = target_path(facts.path, start, end, weather, amount, energy, to_dust, who, place, freeze)
    if target.is_file():
        return target
    folder = study(facts, start, end, lambda value: on_progress(value * 55 // 100), should_cancel, finder, model)
    known = json.loads((folder / 'facts.json').read_text())
    with np.load(folder / 'study.npz') as file:
        kept = {name: file[name] for name in file.files}
    if who:
        only(kept, known, people_apart.find(facts, start, end, lambda value: on_progress(50), should_cancel, apart), who, start)
    elif freeze and known['largest'] >= SMALLEST and finder is None:
        all_of_them(kept, known, people_apart.find(facts, start, end, lambda value: on_progress(50), should_cancel, apart))
    if for_somebody(energy, to_dust, freeze) and known['largest'] < SMALLEST:
        raise ValueError(NOT_HERE if who else NOBODY)
    size = tuple((side or 2) - (side or 2) % 2 for side in (facts.width, facts.height))
    plate = scene = sheets = None
    about = time_stop.frame_of(known, freeze[0]) if freeze else 0
    stops = time_stop.Stops(known, about, time_stop.clearest(facts, start, end, kept, known, about), freeze[1]) if freeze else None
    if to_dust != 'none' or freeze:
        first, last = stops.span if stops is not None else dusty(to_dust, known['frames'], known['fps'])
        # Kept with the study: gold or not, ribbons or none, it is the same scene.
        chosen = f'-{hashlib.sha256(json.dumps([people_apart.VERSION, who]).encode()).hexdigest()[:10]}' if who else ''
        filled = folder / f'behind-{BEHIND}{"-empty" if stops is not None else ""}-{first}-{last}{chosen}.npz'
        if filled.is_file():
            with np.load(filled) as file:
                scene, ways, sheets, held = file['scene'], file['ways'], file['sheets'], file['held']
        else:
            scene, ways, sheets, held = behind(facts, start, end, kept, first, last, lambda value: on_progress(50 + value * 20 // 100), should_cancel, stops is not None)
            unfinished = folder / f'unfinished-{threading.get_ident()}.npz'
            np.savez(unfinished, scene=scene, ways=ways, sheets=sheets, held=held)
            unfinished.replace(filled)
        plate, kept['held'], kept['held_from'] = (first, ways), held, first
        # One for every frame, the nearest standing in where there is none.
        sheets = [sheets[min(max(0, index - first), len(sheets) - 1)] for index in range(known['frames'])]
    seed = int(hashlib.sha256(f'{facts.path.name}{start:.2f}'.encode()).hexdigest()[:6], 16) % 97 + 1.0
    rings = there = None
    if stops is not None:
        stops.seen(kept, plate, sheets, size, time_stop.followed(facts, start, end, kept, known, stops.stands, stops.span, should_cancel))
        kept['ringed'], kept['before'] = stops.on, None
        kept['outlines'] = outlines(facts, start, end, kept, known, plate, scene, sheets, stops.looked_at, should_cancel, finder, rim=0.01)  # Round them is the very place: a strip of it more is not seen.
    if to_dust.endswith('ring'):
        there = teleport.other_place(*place) if place else None
        rings = teleport.plan(np.stack([taken_up(kept, index, size) for index in range(known['frames'])]), kept['camera'], known['fps'], size, to_dust.startswith('form'),
                              there is not None, teleport.light_of_place(there) if there is not None else (1.0, 0.86, 0.62))
        kept['ringed'], kept['outlines'] = rings[:, 4] > 0, outlines(facts, start, end, kept, known, plate, scene, sheets, np.flatnonzero(rings[:, 4] > 0), should_cancel, finder)
        kept['before'] = before_ring(kept, known, people_apart.find(facts, start, end, lambda value: None, should_cancel, apart), who, start, rings)
    _draw(facts, start, end, size, kept, known, records(kept, known, size, weather, amount, energy, to_dust, seed, plate, rings, stops), scene, sheets, there, target,
          lambda value: on_progress(70 + value * 29 // 100), should_cancel, stops)
    on_progress(100)
    return target


def _draw(facts: MediaFacts, start: float, end: float, size: tuple[int, int], kept: dict, known: dict, table: bytes, scene: np.ndarray | None, sheets: list[np.ndarray] | None, there: np.ndarray | None, target: Path,
          on_progress: Callable[[int], None], should_cancel: Callable[[], bool], stops: time_stop.Stops | None = None) -> None:
    from app.services.lens_service import hardware_encoder
    tool, ffmpeg = helper(living.RENDERER), shutil.which('ffmpeg')
    width, height = size
    mask_w, mask_h = known['mask']
    near_w, near_h = known['near']
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp.mp4')
    count = known['frames']
    hushed = stops.hushed() if stops is not None and facts.has_audio else None
    with tempfile.TemporaryDirectory() as raw, tempfile.TemporaryFile() as problems:
        place = Path(raw)
        (place / 'records').write_bytes(table)
        for name in ('masks', 'nears'):
            os.mkfifo(place / name)
        extra = []
        if scene is not None:
            np.dstack([scene, np.full(scene.shape[:2], 255, np.uint8)]).tofile(place / 'plate')
            os.mkfifo(place / 'sheets')
            extra = [str(scene.shape[1]), str(scene.shape[0]), str(place / 'plate'), str(sheets[0].shape[1]), str(sheets[0].shape[0]), str(place / 'sheets')]
            if there is not None:
                np.dstack([there, np.full(there.shape[:2], 255, np.uint8)]).tofile(place / 'there')
                extra += [str(there.shape[1]), str(there.shape[0]), str(place / 'there')]
            if stops is not None:
                (place / 'stills').write_bytes(stops.table())
                for name in ('worlds', 'thens'):
                    os.mkfifo(place / name)
                extra += ['still', str(place / 'stills'), str(place / 'worlds'), str(place / 'thens')]
        read = _reader(facts, start, end, size, 'bgra', hardware=True)
        again = _reader(facts, start, end, size, 'bgra', hardware=True, into=place / 'worlds') if stops is not None else None
        draw = subprocess.Popen([str(tool), str(width), str(height), 'video', str(place / 'records'), str(mask_w), str(mask_h), str(place / 'masks'), str(near_w), str(near_h), str(place / 'nears'), *extra],
                                stdin=read.stdout, stdout=subprocess.PIPE, stderr=problems)
        write = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{width}x{height}', '-r', f'{known["fps"]}', '-i', '-',
                                  '-ss', f'{start:.3f}', '-t', f'{end - start:.3f}', '-i', str(facts.path), '-map', '0:v', *(['-filter_complex', f'[1:a:0]{hushed}[sound]', '-map', '[sound]'] if hushed else ['-map', '1:a?']), '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                                  *hardware_encoder(ffmpeg, height), '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
                                  '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(temporary)], stdin=draw.stdout, stderr=problems)
        read.stdout.close()
        draw.stdout.close()

        def pour(name: str, parts) -> threading.Thread:
            def run() -> None:
                try:
                    with open(place / name, 'wb') as pipe:
                        for each in parts:
                            pipe.write(each.tobytes())
                except BrokenPipeError:
                    pass
            beside = threading.Thread(target=run, daemon=True)
            beside.start()
            return beside
        beside = [pour('nears', kept['near']), *([pour('sheets', sheets)] if sheets else []), *([pour('thens', stops.parts())] if stops is not None else [])]
        try:
            try:
                with open(place / 'masks', 'wb') as pipe:
                    blank = np.zeros((mask_h, mask_w), np.uint8)
                    for index in range(count):
                        if should_cancel():
                            raise JobCancelled()
                        everyone, them = with_held(kept, index)
                        if 'ringed' in kept and kept['ringed'][min(index, len(kept['ringed']) - 1)]:  # Only those before the ring hide it.
                            nearer = None if kept['before'] is None else people_apart_at(kept['before'], index, everyone.shape)
                            gone, them, sharp = them, *kept['outlines'].get(index, (them, everyone))
                            everyone = np.maximum(them, np.minimum(sharp, nearer)) if nearer is not None else them
                        else:
                            gone = them
                        pipe.write(everyone.tobytes())
                        pipe.write(them.tobytes())
                        whole = cutouts(kept, index)[0]
                        pipe.write((blank if not sheets else hiding(whole, blank) if stops is not None and stops.on[index] else hiding(gone, whole)).tobytes())
                        on_progress(100 * (index + 1) // count)
            except BrokenPipeError:
                pass  # The helper stopped; what it said is reported below.
            if draw.wait() or write.wait() or not temporary.is_file():
                problems.seek(0)
                logger.error('Could not draw the magic (%s, %s): %s', draw.returncode, write.returncode, problems.read()[-1500:])
                raise RuntimeError('Could not make this video. See the server log for details.')
            temporary.replace(target)
        finally:
            for process in (read, draw, write, *([again] if again else [])):
                if process.poll() is None:
                    process.kill()
                    process.wait()
            for each in beside:
                each.join(timeout=5)
            temporary.unlink(missing_ok=True)
