"""Finds the person in a video with Apple's Vision framework, so their background can be removed or blurred.

A small Swift helper does the finding on this Mac's Neural Engine. It is compiled once, with Apple's command line tools.
Each video gets a person mask, made once and kept with its other prepared files. From it come:
  - a see-through preview copy, for Remove (the export applies the mask to the full video itself);
  - a portrait copy with the background already blurred, for Blur, and its proxy.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import threading
from contextlib import contextmanager, nullcontext

import numpy as np
from pathlib import Path
from typing import Callable

from app.core.config import settings
from app.services.asset_service import content_key, folder_for, make_proxy
from app.services.job_service import JobCancelled, get_job, stop_process_when, update_job
from app.services.media_probe import MediaFacts, probe_video
from app.services.render_queue_service import BACKGROUND_PRIORITY, enqueue_render
from app.services.reverse_service import lock_for
from app.services.video_edit_service import BT709_OUTPUT_ARGS, HDR_TO_BT709, SD_COLOR_SPACES, TO_BT709, run_cancellable

logger = logging.getLogger(__name__)
SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'person_mask.swift'
# Version 3 rejects Vision's low-confidence aura more firmly and uses a wider temporal median. Older prepared copies
# remain untouched on disk but are no longer selected, so existing projects rebuild clean cut-outs automatically.
# Version 4 is solid and steady: each pixel is the person or not (only the anti-aliased edge is in between), holes are
# filled, and a pixel stays the person for a moment after Vision loses it. A title behind no longer shows through
# people as a ghost, or pops in front for a frame when Vision blinks.
MASK = 'person-mask-4.mp4'
SEE_THROUGH = 'person-cut-4.webm'
PORTRAIT = 'portrait-4.mp4'
PORTRAIT_PROXY = 'portrait-proxy-4.mp4'
STEADY_RADIUS = 3  # Frames either side: seven-frame median removes short edge flashes without following behind.
FIRM_LOW, FIRM_HIGH = 92, 210  # Reject the broad grey aura; keep only a narrow soft edge around a confident person.
SOLID_AT = 110  # After the median, at or above this (of 255) is the person, fully; below is not.
HOLD_SECONDS = 0.5  # At most this long a Vision blink is bridged; measured blinks on real footage ran to about this.
BLINK_SHARE = 0.75  # Losing more than a quarter of the person from one frame to the next is a blink, not movement.
FILL_PIXELS = 5  # Closes gaps this wide inside a person (between arms, a see-through patch on a shirt), at mask size.
MASK_SIDE = 1280  # The mask's long side. The export scales it to the full frame, softly.
PREVIEW_SIDE = 720
PORTRAIT_BLUR = 0.015  # Of the frame height: a strong portrait-mode look.
BLUR_AMOUNTS = {'subtle': 0.007, 'medium': PORTRAIT_BLUR, 'strong': 0.03}  # Of the frame height.
EDGE_SOFTNESS = 0.8  # A narrow anti-aliased edge. Wider blur reads as a grey silhouette over titles.
GAP_PIXELS = (0, 3, 7, 12, 20, 30)  # At the prepared mask size: none, small, medium, wide, extra, maximum.
# The space around people is steady: grown, rounded, and averaged with the frames either side, so a title letter at
# someone's edge doesn't flicker as the outline wobbles. Averaging both ways means it never lags behind someone walking,
# and the person themselves is always kept, so the title can't show through them. On a real clip this cut flickering
# pixels in the title area from 92 to 6 a frame, with none of a person uncovered.
SPACE_SECONDS = 0.3
SPACE_LEVEL = 90  # Of 255: where the averaged, rounded shape counts as space.
NEAR_LEVEL = 8  # Of 255: how far past where they are now the steadied space may reach (a few pixels, never a trail).
SPACE_VERSION = 2  # 2: the space follows them, no trailing band when they move.
INSTALL_TOOLS = 'xcode-select --install'
_build = threading.Lock()
_active: dict[str, str] = {}


def helper(source: Path = SOURCE) -> Path:
    """The compiled helper, rebuilt when its source changes."""
    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    # A full test run (tools/test_parallel.py) gives all its processes one folder, so each helper is built once.
    shared = os.environ.get('KANAA_HELPERS_DIR')
    target = (Path(shared) if shared else settings.data_dir / 'bin') / f'{source.stem}-{digest}'
    with _build, _alone(target) if shared else nullcontext():
        if not target.is_file():
            _compile(source, target)
    return target


@contextmanager
def _alone(target: Path):
    """Held by one process at a time: the others wait for its build, then use it."""
    import fcntl
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target.with_suffix('.lock'), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # Closing the file lets go.
        yield


def _compile(source: Path, target: Path) -> None:
    swiftc = shutil.which('swiftc')
    if not swiftc:
        raise RuntimeError(f"Finding people needs Apple's command line tools. Run {INSTALL_TOOLS} in Terminal, then try again.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    result = subprocess.run([swiftc, '-O', str(source), '-o', str(temporary)], capture_output=True, text=True, timeout=600)
    if result.returncode:
        logger.error('Could not build the person finder: %s', result.stderr[-1500:])
        raise RuntimeError('Could not set up person finding on this Mac. See the server log for details.')
    temporary.replace(target)


def colour(facts: MediaFacts) -> str:
    return HDR_TO_BT709 if facts.is_hdr else TO_BT709 if facts.color_space in SD_COLOR_SPACES else 'format=yuv420p'


def mask_size(facts: MediaFacts) -> tuple[int, int]:
    width, height = facts.width or 1920, facts.height or 1080
    shrink = min(1, MASK_SIDE / max(width, height))
    return max(2, round(width * shrink / 2) * 2), max(2, round(height * shrink / 2) * 2)


def files(source: Path) -> dict[str, Path]:
    folder = folder_for(content_key(source))
    return {name: folder / name for name in (MASK, SEE_THROUGH, PORTRAIT, PORTRAIT_PROXY)}


class Steadier:
    """Vision's mask wobbles on real footage: a patch goes see-through or an arm drops out for a frame, and a title
    behind the person shows through for that frame. Each mask frame becomes the middle value of its neighbours, which
    removes one- and two-frame dropouts without lagging, and the inside is firmed up so it can't half-vanish."""

    def __init__(self, radius: int = STEADY_RADIUS, fps: float = 30):
        self.radius = radius
        self.window: list[np.ndarray] = []
        self.sent = 0
        self.seen = 0
        self.hold = max(1, round(HOLD_SECONDS * fps))  # Frames.
        self.held: np.ndarray | None = None  # The last frame Vision really saw, kept through a short blink.
        self.blink = 0

    def solid(self, mask: np.ndarray, index: int) -> np.ndarray:
        """Each pixel fully the person or not: no half see-through people, and holes are closed. When Vision blinks
        (the person suddenly shrinks or vanishes) the last good shape is kept for up to `hold` frames, so a title
        behind can't pop through for a frame. Ordinary movement is not held, so nothing trails behind someone walking."""
        import cv2
        on = mask >= SOLID_AT
        if on.any() and FILL_PIXELS:
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (FILL_PIXELS * 2 + 1, FILL_PIXELS * 2 + 1))
            on = cv2.morphologyEx(on.astype(np.uint8), cv2.MORPH_CLOSE, kernel).astype(bool)
        held = self.held
        if held is not None and held.shape == on.shape and self.blink < self.hold and np.count_nonzero(on) < BLINK_SHARE * np.count_nonzero(held):
            self.blink += 1
            on = on | held
        else:
            self.blink = 0
            self.held = on
        return np.where(on, 255, 0).astype(np.uint8)

    def firm(self, mask: np.ndarray) -> np.ndarray:
        return np.clip((mask.astype(np.int32) - FIRM_LOW) * 255 // (FIRM_HIGH - FIRM_LOW), 0, 255).astype(np.uint8)

    def middle(self, index: int) -> np.ndarray:
        # The window holds frames from `self.seen - len(window)`; ends repeat the nearest frame.
        first = self.seen - len(self.window)
        picks = [self.window[min(max(index + offset, first), self.seen - 1) - first] for offset in range(-self.radius, self.radius + 1)]
        if all(pick is picks[0] for pick in picks):
            return self.solid(self.firm(picks[0]), index)  # The same frame throughout, such as an empty one: no middle to find.
        return self.solid(self.firm(np.median(np.stack(picks), axis=0).astype(np.uint8)), index)

    def push(self, mask: np.ndarray) -> list[np.ndarray]:
        self.window.append(mask)
        self.seen += 1
        out = []
        while self.sent + self.radius < self.seen:
            out.append(self.middle(self.sent))
            self.sent += 1
        while len(self.window) > 2 * self.radius + 1:
            self.window.pop(0)
        return out

    def finish(self) -> list[np.ndarray]:
        out = []
        while self.sent < self.seen:
            out.append(self.middle(self.sent))
            self.sent += 1
        return out


def make_mask(facts: MediaFacts, on_progress: Callable[[int], None], should_cancel: Callable[[], bool], finder: list[str] | None = None) -> None:
    """Every frame, in order, through the finder, at the video's own frame rate so the mask lines up frame for frame."""
    target = files(facts.path)[MASK]
    target.parent.mkdir(parents=True, exist_ok=True)
    width, height = mask_size(facts)
    fps = facts.fps or 30
    total = max(1, round((facts.duration or 1) * fps))
    ffmpeg = shutil.which('ffmpeg')
    temporary = target.with_suffix('.tmp.mp4')
    decode = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-i', str(facts.path), '-an', '-vf', f'{colour(facts)},scale={width}:{height}', '-fps_mode', 'passthrough',
                               '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    find = subprocess.Popen([*(finder or [str(helper())]), str(width), str(height)], stdin=decode.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    decode.stdout.close()  # The finder owns it now, so the decoder stops if the finder does.
    encode = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', f'{width}x{height}', '-r', f'{fps}', '-i', '-',
                               '-vf', f'gblur=sigma={EDGE_SOFTNESS}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', str(temporary)],
                              stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    processes = (decode, find, encode)
    for process in processes:
        stop_process_when(process, should_cancel)
    try:
        frame, done = width * height, 0
        steady = Steadier(fps=fps)
        while chunk := find.stdout.read(frame):
            if len(chunk) < frame:
                break
            for ready in steady.push(np.frombuffer(chunk, np.uint8).reshape(height, width)):
                encode.stdin.write(ready.tobytes())
            done += 1
            if done % 10 == 0:
                on_progress(min(95, done * 95 // total))
        for ready in steady.finish():
            encode.stdin.write(ready.tobytes())
        encode.stdin.close()
        codes = [process.wait() for process in processes]
        if should_cancel():
            raise JobCancelled()
        if any(codes) or done == 0:
            logger.error('Person finding failed for %s: %s %s', facts.path, find.stderr.read()[-800:], encode.stderr.read()[-800:])
            raise RuntimeError('Could not find the person in this clip.')
        temporary.replace(target)
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()
        temporary.unlink(missing_ok=True)


def gap_cut_path(source: Path, gap: int) -> Path:
    return files(source)[SEE_THROUGH] if not gap else files(source)[SEE_THROUGH].with_name(f'person-cut-space{gap}-4.{SPACE_VERSION}.webm')


def space_mask_path(mask: Path, gap: int) -> Path:
    return mask.with_name(f'{mask.stem}-space{gap}-{SPACE_VERSION}.mp4')


class SteadySpace:
    """Turns person masks, one frame at a time, into the steady space around them (see SPACE_SECONDS)."""

    def __init__(self, gap: int, fps: float):
        import cv2
        self.cv2 = cv2
        pixels = GAP_PIXELS[max(0, min(5, gap))]
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pixels + 1, 2 * pixels + 1))
        self.sigma = pixels / 2 + 1
        self.reach = max(1, round(SPACE_SECONDS * fps / 2))  # Frames either side.
        offsets = np.arange(-self.reach, self.reach + 1)
        weights = np.exp(-0.5 * (offsets / (self.reach / 2)) ** 2)
        self.weights = (weights / weights.sum()).astype(np.float32)
        self.people: list[np.ndarray] = []
        self.rounded: list[np.ndarray] = []
        self.first = 0  # Index of people[0].
        self.sent = 0

    def _out(self, index: int, last: int) -> np.ndarray:
        picks = [self.rounded[min(max(index + offset, 0), last) - self.first] for offset in range(-self.reach, self.reach + 1)]
        average = np.tensordot(self.weights, np.stack(picks), axes=1)
        # Steady, but only within the space around where they are now: averaged over time it would also keep the space
        # where they were, a trailing band that hid a title too early when they walk sideways.
        near = self.rounded[index - self.first] >= NEAR_LEVEL  # A little past the space's edge: room for its steadying.
        return np.where((average >= SPACE_LEVEL) & near | (self.people[index - self.first] >= 128), 255, 0).astype(np.uint8)

    def _trim(self) -> None:
        keep = self.sent - self.reach  # The earliest frame still needed.
        drop = max(0, keep - self.first)
        if drop:
            del self.people[:drop], self.rounded[:drop]
            self.first += drop

    def push(self, mask: np.ndarray) -> list[np.ndarray]:
        self.people.append(mask)
        self.rounded.append(self.cv2.GaussianBlur(self.cv2.dilate(mask, self.kernel).astype(np.float32), (0, 0), self.sigma))
        seen = self.first + len(self.people)
        out = []
        while self.sent + self.reach < seen:
            out.append(self._out(self.sent, seen - 1)); self.sent += 1
        self._trim()
        return out

    def finish(self) -> list[np.ndarray]:
        seen = self.first + len(self.people)
        out = []
        while self.sent < seen:
            out.append(self._out(self.sent, seen - 1)); self.sent += 1
        return out


def make_space_mask(mask: Path, gap: int, should_cancel: Callable[[], bool] = lambda: False) -> Path:
    """The steady space around the people in `mask`, as a mask of the same size, frame rate and length. Made once."""
    target = space_mask_path(mask, gap)
    if target.is_file():
        return target
    facts = probe_video(mask)
    width, height, fps = facts.width, facts.height, facts.fps or 30
    rate = subprocess.run([shutil.which('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=avg_frame_rate', '-of', 'csv=p=0', str(mask)], capture_output=True, text=True).stdout.strip() or str(fps)
    temporary = target.with_suffix('.tmp.mp4')
    read = subprocess.Popen([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-i', str(mask), '-vf', 'format=gray', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    write = subprocess.Popen([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', f'{width}x{height}', '-r', rate, '-i', '-',
                              '-vf', f'gblur=sigma={EDGE_SOFTNESS}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', str(temporary)], stdin=subprocess.PIPE)
    steady = SteadySpace(gap, fps)
    try:
        assert read.stdout is not None and write.stdin is not None
        frame = width * height
        while chunk := read.stdout.read(frame):
            if should_cancel():
                raise JobCancelled()
            if len(chunk) < frame:
                break
            for out in steady.push(np.frombuffer(chunk, np.uint8).reshape(height, width)):
                write.stdin.write(out.tobytes())
        for out in steady.finish():
            write.stdin.write(out.tobytes())
        write.stdin.close()
        if write.wait() or read.wait():
            raise RuntimeError('Could not make the space around people.')
        temporary.replace(target)
    finally:
        for process in (read, write):
            if process.poll() is None:
                process.kill()
        temporary.unlink(missing_ok=True)
    return target


def make_see_through(facts: MediaFacts, should_cancel: Callable[[], bool], mask: Path | None = None, target: Path | None = None, gap: int = 0) -> None:
    """The preview copy for Remove: VP9 keeps the mask as transparency, which the preview can play directly."""
    paths = files(facts.path)
    mask, target = mask or paths[MASK], target or paths[SEE_THROUGH]
    if gap:
        mask = make_space_mask(mask, gap, should_cancel)
    temporary = target.with_suffix('.tmp.webm')
    graph = f"[0:v]{colour(facts)},scale=-2:{PREVIEW_SIDE},fps=30,format=yuva420p[video];[1:v]format=gray[shape];[shape][video]scale2ref[mask][scaled];[scaled][mask]alphamerge"
    result = run_cancellable([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-y', '-i', str(facts.path), '-i', str(mask), '-filter_complex', graph, '-an',
                              '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-deadline', 'good', '-cpu-used', '4', '-row-mt', '1', '-crf', '20', '-b:v', '0', '-auto-alt-ref', '0', str(temporary)], should_cancel)
    if result.returncode:
        temporary.unlink(missing_ok=True)
        logger.error('See-through copy failed for %s: %s', facts.path, result.stderr[-800:])
        raise RuntimeError('Could not prepare the cut-out preview.')
    temporary.replace(target)


def make_portrait(facts: MediaFacts, should_cancel: Callable[[], bool], mask: Path | None = None, target: Path | None = None, proxy: Path | None = None, amount: str = 'medium') -> None:
    """The person sharp over their own background, blurred. Made at full size, so export and preview share it."""
    paths = files(facts.path)
    mask, target, proxy = mask or paths[MASK], target or paths[PORTRAIT], proxy or paths[PORTRAIT_PROXY]
    temporary = target.with_suffix('.tmp.mp4')
    sigma = BLUR_AMOUNTS[amount] * (facts.height or 1080)
    graph = (f"[0:v]{colour(facts)},format=gbrp,split=2[back][front];[back]gblur=sigma={sigma:.2f}:steps=3[soft];[1:v]format=gray[shape];[shape][front]scale2ref=flags=bicubic[mask][sharp];"
             f"[sharp][mask]alphamerge[person];[soft][person]overlay=format=gbrp,format=yuv420p")
    result = run_cancellable([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-y', '-i', str(facts.path), '-i', str(mask), '-filter_complex', graph, '-an',
                              '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-fps_mode', 'passthrough', *BT709_OUTPUT_ARGS, str(temporary)], should_cancel)
    if result.returncode:
        temporary.unlink(missing_ok=True)
        logger.error('Portrait copy failed for %s: %s', facts.path, result.stderr[-800:])
        raise RuntimeError('Could not blur the background of this clip.')
    portrait = probe_video(temporary)
    if portrait is None:
        raise RuntimeError('Could not blur the background of this clip.')
    make_proxy(portrait, proxy, should_cancel)
    temporary.replace(target)


def is_ready(source: Path, mode: str) -> bool:
    paths = files(source)
    need = [MASK, SEE_THROUGH] if mode == 'remove' else [MASK, PORTRAIT, PORTRAIT_PROXY]
    return all(paths[name].is_file() for name in need)


def _living_mask(facts: MediaFacts, target: Path, on_progress: Callable[[int], None], should_cancel: Callable[[], bool]) -> bool:
    """A living picture's people come from its own layers. Any trouble there leaves it to the person finder."""
    if not facts.path.name.startswith('living-'):
        return False
    from app.services import living_picture_service
    try:
        return living_picture_service.person_mask(facts.path, facts.duration or 0, facts.fps or 30, target, on_progress, should_cancel)
    except JobCancelled:
        raise
    except Exception:  # noqa: BLE001
        logger.exception('Could not take the people from the living picture %s.', facts.path.name)
        return False


def prepare(facts: MediaFacts, mode: str, on_progress: Callable[[int], None], should_cancel: Callable[[], bool], finder: list[str] | None = None) -> None:
    paths = files(facts.path)
    with lock_for(content_key(facts.path)):
        if not paths[MASK].is_file() and not (finder is None and _living_mask(facts, paths[MASK], on_progress, should_cancel)):
            make_mask(facts, on_progress, should_cancel, finder)
        if mode == 'remove' and not paths[SEE_THROUGH].is_file():
            make_see_through(facts, should_cancel)
        if mode == 'blur' and not (paths[PORTRAIT].is_file() and paths[PORTRAIT_PROXY].is_file()):
            make_portrait(facts, should_cancel)


def ensure_mask(facts: MediaFacts, should_cancel: Callable[[], bool] = lambda: False) -> Path:
    """For Remove: the mask the export applies to the full video."""
    prepare(facts, 'remove', lambda _: None, should_cancel)
    return files(facts.path)[MASK]


def request_cutout(facts: MediaFacts, mode: str, label: str) -> dict:
    """Ready, or being made in the background."""
    key = f'{content_key(facts.path)}:{mode}'
    if is_ready(facts.path, mode):
        return {'status': 'ready'}
    active = _active.get(key)
    job = get_job(active) if active else None
    if job and not job.get('done'):
        return {'status': 'preparing', 'job_id': active, 'progress': job.get('progress', 0)}

    def run(should_cancel: Callable[[], bool]) -> dict:
        try:
            prepare(facts, mode, lambda value: update_job(_active.get(key, ''), progress=value), should_cancel)
        finally:
            _active.pop(key, None)
        return {'progress': 100}

    job_id = enqueue_render('cutout', f'Finding the person in {label}', run, priority=BACKGROUND_PRIORITY, total=100, reserve=lambda identifier: _active.__setitem__(key, identifier))
    return {'status': 'preparing', 'job_id': job_id, 'progress': 0}


def request_gap(facts: MediaFacts, gap: int, label: str) -> dict:
    """Makes a reusable all-people preview with extra title clearance."""
    target = gap_cut_path(facts.path, gap)
    if target.is_file():
        return {'status': 'ready'}
    key = f'{content_key(facts.path)}:remove-gap{gap}'
    active = _active.get(key)
    job = get_job(active) if active else None
    if job and not job.get('done'):
        return {'status': 'preparing', 'job_id': active, 'progress': job.get('progress', 0)}

    def run(should_cancel: Callable[[], bool]) -> dict:
        try:
            prepare(facts, 'remove', lambda value: update_job(_active.get(key, ''), progress=value), should_cancel)
            make_see_through(facts, should_cancel, target=target, gap=gap)
        finally:
            _active.pop(key, None)
        return {'progress': 100}
    job_id = enqueue_render('cutout', f'Adding title space around people in {label}', run, priority=BACKGROUND_PRIORITY, total=100, reserve=lambda identifier: _active.__setitem__(key, identifier))
    return {'status': 'preparing', 'job_id': job_id, 'progress': 0}
