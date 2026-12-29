"""Titles straight from libass, inside Kanaa: the letters libass lays out and draws (shadow, outline, fill) as grey masks
with a colour each, in drawing order, as ffmpeg's `ass` filter gets them. `compose` lays them as that filter does
(ff_blend_mask into a clear RGBA frame, alpha=1), so the picture is the one an ffmpeg run gave; the GPU engine gets the
masks themselves and lays them with the same maths (gpu_render.swift, assKernel).

libass is set up as vf_subtitles sets it up (fonts folder, complex shaping, autodetected system fonts): the library
once per fonts folder, a renderer per title (as each ffmpeg run), under a lock."""
from __future__ import annotations

import ctypes
import ctypes.util
import re
import threading
from pathlib import Path

import numpy as np

_LIBRARY_PATHS = ('/opt/homebrew/lib/libass.dylib', '/usr/local/lib/libass.dylib', ctypes.util.find_library('ass'))
SHAPING_COMPLEX = 1
FONT_PROVIDER_AUTODETECT = 1
LINE_SPACING = 'Line spacing:'  # A comment in a title's script: pixels added between its lines, which ASS itself cannot say.


class _Image(ctypes.Structure):
    pass


_Image._fields_ = [('w', ctypes.c_int), ('h', ctypes.c_int), ('stride', ctypes.c_int), ('bitmap', ctypes.POINTER(ctypes.c_ubyte)),
                   ('color', ctypes.c_uint32), ('dst_x', ctypes.c_int), ('dst_y', ctypes.c_int), ('next', ctypes.POINTER(_Image)),
                   ('type', ctypes.c_int)]

_MESSAGES = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p)
_lock = threading.Lock()
_setup = threading.Lock()
_state: dict = {}


def _lib():
    """libass, set up once however many titles ask first together: a second setup would free the message callback the
    library already holds, and its next message would crash Kanaa."""
    with _setup:
        if 'lib' in _state:
            return _state['lib']
        path = next((p for p in _LIBRARY_PATHS if p and Path(p).exists()), None)
        if not path:
            raise RuntimeError('libass is not installed')
        lib = ctypes.CDLL(path)
        lib.ass_library_init.restype = ctypes.c_void_p
        lib.ass_renderer_init.restype = ctypes.c_void_p
        lib.ass_renderer_init.argtypes = [ctypes.c_void_p]
        lib.ass_set_fonts_dir.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.ass_set_extract_fonts.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.ass_set_frame_size.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.ass_set_line_spacing.argtypes = [ctypes.c_void_p, ctypes.c_double]
        lib.ass_set_shaper.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.ass_set_fonts.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        lib.ass_read_memory.restype = ctypes.c_void_p
        lib.ass_read_memory.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
        lib.ass_render_frame.restype = ctypes.POINTER(_Image)
        lib.ass_render_frame.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_longlong, ctypes.POINTER(ctypes.c_int)]
        lib.ass_free_track.argtypes = [ctypes.c_void_p]
        lib.ass_renderer_done.argtypes = [ctypes.c_void_p]
        lib.ass_set_message_cb.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        _state['quiet'] = _MESSAGES(lambda level, text, args, data: None)  # Kept alive: libass calls it.
        _state['lib'] = lib
        return lib


def available() -> bool:
    try:
        _lib()
        return True
    except (OSError, RuntimeError):
        return False


def _library(fonts: Path):
    """One libass library per fonts folder (its fonts are read once); each title gets its own renderer, as each ffmpeg
    run does, so a fallback font found for one title (a symbol the title fonts lack) never decides the next one's."""
    lib = _lib()
    key = str(fonts)
    if _state.get('fonts') != key:
        library = lib.ass_library_init()
        lib.ass_set_message_cb(library, ctypes.cast(_state['quiet'], ctypes.c_void_p), None)
        lib.ass_set_fonts_dir(library, key.encode())
        lib.ass_set_extract_fonts(library, 1)
        _state.update(fonts=key, library=library)
    return _state['library']


class Found(list):
    """masks()'s images, with `kinds`: libass's type for each (0 the letters, 1 their outline, 2 the shadow)."""
    kinds: list[int]


def masks(script: str, fonts: Path, size: tuple[int, int], at_ms: int = 0) -> list[tuple[np.ndarray, tuple[int, int, int, int], int, int]]:
    """Each image libass draws for the script at `at_ms`, in order: (mask h×w uint8, (r, g, b, a), x, y), the colour as
    ffmpeg reads it (a = 255 - libass's transparency)."""
    lib = _lib()
    data = script.encode('utf-8')
    with _lock:
        library = _library(Path(fonts))
        renderer = lib.ass_renderer_init(library)
        lib.ass_set_frame_size(renderer, size[0], size[1])
        lib.ass_set_shaper(renderer, SHAPING_COMPLEX)
        lib.ass_set_fonts(renderer, None, None, FONT_PROVIDER_AUTODETECT, None, 1)
        apart = re.search(rf'^; {LINE_SPACING} (-?[\d.]+)$', script, re.M)
        lib.ass_set_line_spacing(renderer, float(apart[1]) if apart else 0.0)
        track = lib.ass_read_memory(library, data, len(data), None)
        if not track:
            lib.ass_renderer_done(renderer)
            raise RuntimeError('libass could not read the title')
        try:
            found = Found()
            found.kinds = []
            change = ctypes.c_int(0)
            image = lib.ass_render_frame(renderer, track, at_ms, ctypes.byref(change))
            while image:
                part = image.contents
                if part.w > 0 and part.h > 0:
                    rows = np.ctypeslib.as_array(part.bitmap, shape=(part.h * part.stride,)).reshape(part.h, part.stride)[:, :part.w].copy()
                    c = part.color
                    found.append((rows, (c >> 24, (c >> 16) & 255, (c >> 8) & 255, (255 - c) & 255), part.dst_x, part.dst_y))
                    found.kinds.append(part.type)
                image = part.next
            return found
        finally:
            lib.ass_free_track(track)
            lib.ass_renderer_done(renderer)


def letters_box(found) -> tuple[int, int, int, int] | None:
    """The letters' own box (left, top, right, bottom, pixels inclusive): where the letters' masks are more than half
    on, as text_fill finds the white body (more than half white) in the composed picture."""
    boxes = []
    for (mask, _, x, y), kind in zip(found, getattr(found, 'kinds', [0] * len(found))):
        if kind != 0:
            continue
        rows, cols = np.nonzero(mask > 147)
        if rows.size:
            boxes.append((x + cols.min(), y + rows.min(), x + cols.max(), y + rows.max()))
    if not boxes:
        return None
    return int(min(b[0] for b in boxes)), int(min(b[1] for b in boxes)), int(max(b[2] for b in boxes)), int(max(b[3] for b in boxes))


def compose(found, size: tuple[int, int], ground: np.ndarray | None = None) -> np.ndarray:
    """The picture ffmpeg's `ass` filter (alpha=1) gives on a clear frame: each mask laid by ff_blend_mask's integer maths
    on every channel, alpha included (a lerp towards the colour's alpha). With `ground` (h×w×c uint8), laid over that
    frame instead: an RGB ground is ffmpeg's rgb24 frame, every channel moved the same way."""
    width, height = size
    frame = np.zeros((height, width, 4), np.uint32) if ground is None else ground.astype(np.uint32)
    for mask, colour, x, y in found:
        x0, y0, x1, y1 = max(0, x), max(0, y), min(width, x + mask.shape[1]), min(height, y + mask.shape[0])
        if x0 >= x1 or y0 >= y1:
            continue
        m = mask[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.uint32)
        alpha = m * np.uint32((0x10307 * colour[3] + 3) >> 8)
        area = frame[y0:y1, x0:x1]
        source = np.array(colour[:frame.shape[2]], np.uint32)
        with np.errstate(over='ignore'):
            area[:] = (((np.uint32(0x1010101) - alpha)[..., None] * area + alpha[..., None] * source) >> np.uint32(24)) & np.uint32(255)
    return frame.astype(np.uint8)


def cover(found, size: tuple[int, int]) -> np.ndarray:
    """A caption as the export lays it over a picture: drawn on black and on white (rgb24, as the ass filter draws over
    video), the difference gives each pixel's exact cover and the black one its colour. RGBA, straight. The GPU engine
    does the same from the masks (gpu_render.swift, assCover)."""
    width, height = size
    on_black = compose(found, size, np.zeros((height, width, 3), np.uint8)).astype(np.float32)
    on_white = compose(found, size, np.full((height, width, 3), 255, np.uint8)).astype(np.float32)
    alpha = np.clip(255 - (on_white - on_black).mean(axis=2), 0, 255)
    colour = np.clip(on_black * 255 / np.maximum(alpha, 1)[..., None], 0, 255)
    return np.dstack([colour, alpha]).round().astype(np.uint8)
