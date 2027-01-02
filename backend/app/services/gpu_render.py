"""The GPU render engine's Python side (foundation; not yet used by exports).

native/gpu_render.swift draws each frame with Core Image on the GPU and encodes it in hardware. This module decides
whether a timeline is within what the engine can draw yet (`unsupported`), and turns it into the engine's plan: for
every item, its source and, frame by frame, where it sits, how big and how see-through, worked out with the same
maths as the ffmpeg export (timeline_schema.value_at, shared_fit, OPACITY_SPAN), so the two agree.

What it draws today: pictures and videos on video layers, and titles (drawn by the export's own title renderer, karaoke
included), with moves, size and opacity (keyframed or not), fade entrances and exits, and every transition (the moving
ones planned by gpu_transitions.py). Anything else is listed by `unsupported` and that export stays with ffmpeg. Coverage grows effect
by effect, each checked frame by frame against the ffmpeg export (tests/test_gpu_render.py).
"""
from __future__ import annotations

import json
import math
import subprocess
import time
from pathlib import Path
from typing import Callable

from app.services.animation import BEAT_SLACK, OPACITY_SPAN
from app.services.asset_service import see_through_source
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline, clip_frames, value_at

SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'gpu_render.swift'
FADES = {'fade', 'slide-up', 'slide-down', 'slide-left', 'slide-right', 'zoom', 'pop', 'blur', 'bounce', 'ground-rise', 'blast', 'magic-form', 'magic-vanish', 'particle-form', 'fly-through', 'rapid-zoom', 'write-on', 'dust', 'shatter', 'light-write', 'molten-gold', 'lightning', 'marigold', 'roses', 'jasmine', 'paint', 'wood', 'ink'}
DEFAULT_ADJUST = {'rotation': 0, 'flip_horizontal': False, 'flip_vertical': False, 'brightness': 1, 'contrast': 1, 'saturation': 1, 'gamma': 1, 'temperature': 1, 'tint': 1, 'fade': 0}
# Drawn by the engine: the stylised ones in gpu_fx (stylised in gpu_render.swift), the rest in the clip's own path.
DRAWN = ('beat_pulse', 'zoom_blur', 'old_film', 'freeze', 'ramp', 'signal_damage', 'lens_surface', 'colour_splash', 'tone_grade', 'mirror',
         'tilt_shift', 'echo')
EFFECTS = ('old_film', 'signal_damage', 'lens_surface', 'colour_splash', 'beat_pulse', 'tone_grade', 'mirror', 'zoom_blur', 'tilt_shift', 'echo',
           'freeze', 'reverse', 'ramp', 'cutout', 'shape', 'focus_pull')
BLENDS = ('normal', 'screen', 'add', 'multiply', 'overlay', 'darken', 'lighten')  # compositeLayer / blendModeKernel.
TRANSITIONS = {'crossfade', 'cross-blur', 'dip', 'flash', 'light-wipe', 'split', 'split-screen', 'whip', 'cross-zoom',
               # Moving pixels (gpu_transitions.py): pieces laid by movedTransition, or zoom, circles and ripple per pixel.
               'wipe', 'slide', 'zoom', 'circle-open', 'circle-close', 'spin-in', 'spin-out', 'doorway', 'puzzle-left', 'puzzle-right',
               'mosaic', 'ripple', 'cube', 'swap', 'page-curl-left', 'page-curl-right', 'shatter', 'portal', 'dream'}
PREPARED_EFFECTS = ('reverse', 'cutout', 'focus_pull', 'shape')  # Drawn by the engine from prepared copies and masks (_prepared_source).


def unsupported(timeline: Timeline, media: Callable[[int], MediaFacts]) -> list[str]:
    """What in `timeline` the engine cannot draw yet; empty when it can draw all of it."""
    found: set[str] = set()
    for layer in timeline.layers:
        if layer.hidden or layer.kind == 'audio':
            continue
        if layer.kind in ('captions', 'blur'):
            continue  # Captions of any length, and blur boxes (blur_box_plan), are drawn by the engine.
        if layer.kind == 'text':
            from app.services import title3d, gpu_title, zoom_reveal
            for item in layer.items:
                if gpu_title.uses_surface(item) and (not gpu_title.supported(item) or zoom_reveal.needs_frames(item)):
                    found.add('this combination of title material or reveal and title animation')
                # Keep-clear and stay-with titles move by ordinary x, y and size keys (keepClear.ts, stayWith.ts).
                if title3d.is_3d(item):
                    # Depth, tilt, pins, letter and picture tricks and fly-reveals are drawn by the engine (drawTitle,
                    # gpu_title.surface), on letters, designs and graphics alike.
                    continue
                # A flat title's turn is drawn by the engine about the picture's middle, as pose() rotates it (flat_title_rotation).
                for move in (item.enter, item.exit):
                    if move and move.preset not in FADES:
                        found.add(f'{move.preset} animation')
            continue
        if layer.kind == 'adjust':
            continue
        if layer.kind != 'video':
            found.add(f'{layer.kind} layers')
            continue
        if layer.blend not in BLENDS:
            found.add(f'{layer.blend} blend')
        for clip in layer.items:
            if not clip.enabled:
                continue
            data = clip.model_dump()
            # Reversed, steadied and background-blurred clips (focus pulls too) are read from their prepared copies, a
            # cut-out (frozen or not) through its mask, and a shape mask is cut by the engine (shapeCut): PREPARED_EFFECTS.
            found.update(name.replace('_', ' ') for name in EFFECTS if data.get(name) and name not in DRAWN and name not in PREPARED_EFFECTS)
            if clip.transition_in and clip.transition_in.kind not in TRANSITIONS:
                found.add(f'{clip.transition_in.kind} transition')
            # A clip's tilt (tilt_x, tilt_y) is for titles only: the export ignores it on clips, and so does the engine.
            # Every entrance and exit: a clip takes the title-only ones as their fade alone, as the export does (_clip_look).
            # HDR (hdr_plan), a phone's turned video (stood upright by its display matrix, as ffmpeg's autorotate) and any
            # other media type (read as a video, as the export reads it) are all drawn by the engine.
    return sorted(found)


from app.services.colour_wheels import vectors as wheel_vectors  # noqa: E402


def key_constants(chroma) -> dict:
    """A clip's chroma key for the engine: the key colour in BT.709 limited-range chroma (as chroma_yuv and the
    preview shader measure it), its similarity and softness, and which channel the despill pulls (1 green, 2 blue)."""
    from app.services.animation import chroma_yuv
    _, u, v = chroma_yuv(chroma.color)
    red, green, blue = (int(chroma.color[index:index + 2], 16) for index in (1, 3, 5))
    return {'u': round(u / 255, 6), 'v': round(v / 255, 6), 'similarity': chroma.similarity, 'softness': chroma.softness,
            'spill': chroma.spill, 'kind': 2 if blue > green else 1}


def colour_constants(adjust, look: str) -> dict:
    """The reference picture_filters constants, rounded at the same filter boundary."""
    from app.services.animation import LOOKS
    r, g, b, contrast, saturation = LOOKS[look]
    rounded = lambda v: round(v, 5)
    return {'tint': [rounded(r * adjust.brightness * adjust.temperature),
                     rounded(g * adjust.brightness * adjust.tint),
                     rounded(b * adjust.brightness * (2 - adjust.temperature))],
            'power': rounded(1 / adjust.gamma), 'fade': rounded(adjust.fade),
            'contrast': rounded(contrast * adjust.contrast), 'saturation': rounded(saturation * adjust.saturation)}


FILM_GRAIN_SCALE = 4.3


def film_constants(effect) -> dict | None:
    """old_film_filters' faded stock and grain: the channel mix (rr, rg, gg, gb, bb) exactly, and the grain's strength
    in 8-bit levels (ffmpeg's noise, uniform and new every frame; the engine makes its own of the same strength)."""
    if effect is None or effect.intensity <= 0:
        return None
    k = effect.intensity
    return {'mix': [round(1 - .03 * k, 5), round(.035 * k, 5), round(1 - .045 * k, 5), round(.02 * k, 5), round(1 - .13 * k, 5)],
            # Measured on encoded video, not in theory: ffmpeg's noise ends up stronger than its setting, and the encoder
            # smooths the engine's finer grain more, so the engine's grain is scaled until the two look the same
            # (test_film_grain_and_grade_match_ffmpeg checks the frame-to-frame grain of both).
            'grain': round(max(0.1, 26 * effect.grain * k) * FILM_GRAIN_SCALE, 3)}


def glow_constants(effect, fit: float = 1.0) -> dict | None:
    """Match dreamy_glow_filters; the preview uses a different screened bloom. The export softens after the picture is
    fitted into its working canvas (clip_chain), but the engine softens the source picture, so the radius is given in
    source pixels: the canvas radius divided by `fit`, the canvas pixels per source pixel."""
    if effect is None or effect.intensity <= 0:
        return None
    return {'radius': round((3 + round(effect.softness * 8)) / 3 / max(fit, 1e-6), 4),
            'amount': round(.25 + effect.intensity * .9, 4),
            'lift': round(effect.intensity * .035, 4), 'saturation': round(1 + effect.intensity * .04, 4),
            'red': round(effect.warmth * effect.intensity * .045, 4),
            'blue': round(-effect.warmth * effect.intensity * .025, 4)}


def _canvas_fit(clip, enter, exit_, facts, fmt) -> float:
    """Canvas pixels per source pixel where the export applies picture effects: the source fitted inside the working
    canvas (clip_chain), whose size comes from supersample()."""
    from app.services.timeline_service import supersample
    if not facts.width or not facts.height:
        return 1.0
    scale = supersample(clip.transform, enter, exit_, facts, fmt)
    canvas_w, canvas_h = round(fmt.width * scale / 2) * 2, round(fmt.height * scale / 2) * 2
    return min(canvas_w / facts.width, canvas_h / facts.height)


def turn_plan(adjust) -> list | None:
    """A clip's own turn for the engine (`turned` in gpu_render.swift), in adjust_filters' order: quarter turns
    clockwise, then flip across, then flip up and down. None when it is not turned."""
    if not (adjust.rotation or adjust.flip_horizontal or adjust.flip_vertical):
        return None
    return [adjust.rotation % 360, int(adjust.flip_horizontal), int(adjust.flip_vertical)]


def hdr_peak(path) -> float:
    """tonemap's signal peak, as ff_determine_signal_peak finds it after HDR_TO_BT709's zscale: the content light level
    (MaxCLL) or the mastering display's peak, over 100 nits; 10 when the video says neither."""
    import shutil
    try:
        found = subprocess.run([shutil.which('ffprobe') or 'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-read_intervals', '%+#1', '-show_frames',
                                '-show_entries', 'frame=side_data_list', '-of', 'json', str(path)], capture_output=True, text=True, timeout=30)
        frames = json.loads(found.stdout or '{}').get('frames') or [{}]
    except (OSError, ValueError, subprocess.SubprocessError):
        return 10.0
    side = frames[0].get('side_data_list') or []
    for data in side:
        if data.get('max_content'):
            return float(data['max_content']) / 100
    for data in side:
        if data.get('max_luminance'):
            from fractions import Fraction
            return float(Fraction(str(data['max_luminance']))) / 100
    return 10.0


def hdr_plan(facts) -> dict | None:
    """An HDR video's tone map for the engine (hdrKernel), as HDR_TO_BT709 maps it. None for anything else."""
    if facts.media_type != 'video' or not facts.is_hdr:
        return None
    return {'transfer': 'pq' if facts.color_transfer == 'smpte2084' else 'hlg', 'peak': round(hdr_peak(facts.path), 6)}


def flat_title_rotation(item, fps: int) -> list | None:
    """A flat title's turn per frame (degrees), as pose() rotates its picture about the middle; None when it does not
    turn, or when its frames are drawn already in place (3D, zooming through the letters), as the export leaves them."""
    from app.services import title3d, zoom_reveal
    if not (item.transform.rotation or 'rotation' in item.transform.keyframes) or title3d.is_3d(item) or zoom_reveal.needs_frames(item):
        return None
    frames = max(1, round(item.length * fps))
    return [value_at(item.transform, 'rotation', k / fps) for k in range(frames)]


def _frames(transform, enter, exit_, length: float, frames: int, fps: int, lead: int = 0, as_clip: bool = False) -> dict:
    """Per frame of an item: where it sits, how big and how see-through, as the ffmpeg export's pose() works it out.
    `as_clip`: a clip on a video layer, moved only as pose() moves it (`_clip_look`)."""
    from app.services.timeline_service import shared_fit
    first, last = shared_fit(enter, exit_, length)
    from app.services.animation import look_at
    if as_clip:
        look_at = _clip_look
    first_fade = first * OPACITY_SPAN.get(enter.preset, 0) if enter else 0
    last_fade = last * OPACITY_SPAN.get(exit_.preset, 0) if exit_ else 0
    dx, dy, zoom, blur = [], [], [], []
    xs, ys, sizes, seen = [], [], [], []
    for k in range(frames):
        t = (k - lead) / fps  # A transition's extra frames before the clip's own start come first.
        xs.append(round(value_at(transform, 'x', t), 6))
        ys.append(round(value_at(transform, 'y', t), 6))
        sizes.append(round(value_at(transform, 'scale', t), 6))
        alpha = value_at(transform, 'opacity', t)
        if first_fade:
            alpha *= min(1, t / first_fade)
        if last_fade:
            alpha *= min(1, max(0, (length - t) / last_fade))
        seen.append(round(alpha, 5))
        moves = ([look_at(enter.preset, t / first)] if enter else []) + ([look_at(exit_.preset, (length - t) / last)] if exit_ else [])
        dx.append(sum(m['dx'] for m in moves))
        dy.append(sum(m['dy'] for m in moves))
        zoom.append(math.prod(m['scale'] for m in moves))
        # CI's Gaussian radius differs from ffmpeg's one-step recursive sigma; calibrated on animated glyph edges.
        blur.append(.5 * max([m['blur'] for m in moves] + [value_at(transform, 'blur', t)]))
    return {'x': xs, 'y': ys, 'scale': sizes, 'opacity': seen, 'dx': dx, 'dy': dy, 'zoom': zoom, 'blur': blur}


def _clip_look(preset: str, p: float) -> dict:
    """A clip's entrance or exit as the ffmpeg export's pose() draws it: the slide only where offset_expression has one,
    the size only where scale_expression has one, its blur and its fade. The title-only presets (rise behind, push
    through, the picture and letter tricks) leave a clip with their fade alone (OPACITY_SPAN), as the export does."""
    from app.services.animation import look_at, offset_expression, scale_expression
    look = look_at(preset, p)
    return {'dx': look['dx'] if offset_expression(preset, 'dx', 'p') else 0.0, 'dy': look['dy'] if offset_expression(preset, 'dy', 'p') else 0.0,
            'scale': look['scale'] if scale_expression(preset, 'p') else 1.0, 'blur': look['blur']}


def _pin(timeline, media, item):
    """A pinned title's camera follow, as the ffmpeg export makes it (None when not pinned)."""
    if not item.pin:
        return None
    from app.services.timeline_service import pin_for
    return pin_for(timeline, media, timeline.format, item)


def _dividers(timeline) -> dict:
    """Overlay clips revealed by a before / after divider, each with the divider's text item (timeline_service.compare_dividers)."""
    found = {}
    for layer in timeline.layers:
        if layer.kind == 'text' and not layer.hidden:
            for item in layer.items:
                if item.graphic and item.graphic.kind == 'compare-divider' and item.graphic.compare_clip:
                    found.setdefault(item.graphic.compare_clip, item)
    return found


def blur_box_plan(item, fmt) -> dict:
    """A blur box for the engine: its mask's shape (write_blur_mask), posed as add_blur_layer poses it, and the blur
    (gblur's sigma) or the blocks (blur_grid) that show through it."""
    from app.services.timeline_service import BLUR_FEATHER, BLUR_REACH, blur_grid
    fps = fmt.fps
    frames = max(1, round(item.length * fps))
    columns, rows = blur_grid(item.amount, fmt.width, fmt.height)
    found = {'kind': 'image', 'path': '', 'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1,
             'blur_box': {'oval': item.shape == 'oval', 'size': [item.width * fmt.width, item.height * fmt.height], 'feather': BLUR_FEATHER,
                          'pixelate': item.style == 'pixelate', 'sigma': round(item.amount * BLUR_REACH * fmt.height, 3), 'grid': [columns, rows]},
             **_frames(item.transform, None, None, frames / fps, frames, fps)}
    if item.transform.rotation or 'rotation' in item.transform.keyframes:
        found['rotation'] = [value_at(item.transform, 'rotation', k / fps) for k in range(frames)]
    return found


def composite_plan(composite, fmt, wrap: bool) -> dict:
    """Colour match and edge tightening (Builder.composited) and light wrap (Builder.light_wrap, only on a normal
    layer), as the engine applies them to the posed clip over what lies under it (compositedClip)."""
    from app.services.timeline_service import CHOKE_HIGH, CHOKE_LOW, CHOKE_REACH, WRAP_BLUR, WRAP_EDGE, WRAP_GAIN, match_gain
    h = fmt.height
    return {'gain': list(match_gain(composite)) if composite.choke or composite.match else [1.0, 1.0, 1.0],
            'choke': round(max(.3, CHOKE_REACH * composite.choke * h), 3) if composite.choke else 0.0, 'low': CHOKE_LOW * 255, 'high': CHOKE_HIGH * 255,
            'wrap': WRAP_GAIN * composite.wrap if wrap else 0.0, 'wrap_blur': round(WRAP_BLUR * h, 3), 'wrap_edge': round(WRAP_EDGE * h, 3)}


def ass_plan(letters, folder: Path, name: str, cover: bool = False, finish: dict | None = None) -> dict:
    """libass's masks (ass_masks.masks) for the engine: each saved as a grey PNG, with its colour and place. `cover`:
    a caption, laid over black and white and its cover taken from the two (ass_masks.cover), not on a clear frame."""
    from PIL import Image
    masks = []
    for number, (mask, _, _, _) in enumerate(letters):
        path = folder / f'{name}-{number:02d}.png'
        Image.fromarray(mask, 'L').save(path, compress_level=1)
        masks.append(str(path))
    return {'masks': masks, 'colours': [list(colour) for _, colour, _, _ in letters], 'origins': [[x, y] for _, _, x, y in letters], 'cover': cover,
            **(finish or {})}


def _title(item, fmt, folder: Path, name: str, pin_at=None) -> dict:
    """A title as the export draws it: one full-frame picture, or for karaoke one per word sung so far, shown in turn."""
    from app.services.timeline_service import karaoke_states, render_text_image
    from app.services import title3d
    fps = fmt.fps
    frames = max(1, round(item.length * fps))
    image = folder / f'{name}.png'
    if item.graphic and item.graphic.kind == 'visualizer':
        from app.services.visualizer_graphics import gpu_bars
        return {'kind': 'visualizer', 'path': '', 'start': round(item.start*fps), 'frames': frames,
                'source_in': 0, 'speed': 1, 'bars': gpu_bars(item, fmt),
                **_frames(item.transform, None if item.enter and item.enter.preset == 'reveal' else item.enter,
                          item.exit, frames/fps, frames, fps)}
    from app.services import explainer_graphics, gpu_title, zoom_reveal
    if item.graphic and title3d.is_3d(item) and not zoom_reveal.needs_frames(item) and not flat_graphic(item):
        # A graphic in 3D: its finished picture (sprites, or the picture) posed by the engine as any 3D title (drawTitle).
        return _surface_title(item, fmt, folder, name, frames, pin_at)
    if explainer_graphics.on_sprites(item):
        # Each distinct box, arrow, step, line of code, bar, label and word drawn once as a small sprite (on a board, the
        # board and the chalk's grain once too); the engine lays them per frame on the GPU.
        from app.services.explainer_graphics import sprite_sheet
        sheet = sprite_sheet(item, fmt, fps, frames, folder, f'{name}-{item.graphic.kind}')
        return {'kind': 'image', 'path': '', 'sprites': {k: sheet[k] for k in ('paths', 'origins', 'states', 'post')}, 'shown': sheet['shown'],
                'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1,
                **_frames(item.transform, item.enter if item.enter and item.enter.preset != 'reveal' else None, item.exit, frames / fps, frames, fps)}
    from app.services import stroke_graphics
    if stroke_graphics.handles(item):
        # Arrows, circles, boxes, callouts, spotlights, glow outlines and icons: their shapes per state as numbers,
        # drawn by the engine (strokePicture); only a callout's words come as a picture, drawn once.
        strokes, shown = stroke_graphics.plan(item, fmt, fps, frames, folder, f'{name}-strokes')
        return {'kind': 'image', 'path': '', 'strokes': strokes, 'shown': shown, 'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1,
                **_frames(item.transform, item.enter if item.enter and item.enter.preset != 'reveal' else None, item.exit, frames / fps, frames, fps)}
    if item.graphic and (item.graphic.kind == 'compare-divider' or item.enter and item.enter.preset == 'reveal'):
        # A safety net only: every graphic kind is drawn above (sprites, strokes, the visualizer); a new kind that is
        # neither would come as whole pictures per state until it gets `_parts`.
        paths, shown = explainer_graphics.frames(item, fmt, fps, frames, folder, f'{name}-graphic')
        return {'kind': 'image', 'path': str(paths[0]), 'paths': [str(path) for path in paths], 'shown': shown, 'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1,
                **_frames(item.transform, item.enter if item.enter and item.enter.preset != 'reveal' else None, item.exit, frames / fps, frames, fps)}
    if title3d.is_3d(item) and gpu_title.supported(item) and not zoom_reveal.needs_frames(item):
        return _surface_title(item, fmt, folder, name, frames, pin_at)
    karaoke = bool(item.karaoke and item.karaoke.words and not item.design)
    letters = None
    if zoom_reveal.needs_frames(item) or not (title3d.is_3d(item) or karaoke):
        # A plain title: libass's letter masks, coloured and laid by the engine (assPicture), no picture drawn here.
        from app.services.timeline_service import title_masks
        letters = title_masks(item, fmt)
    sung = None
    if karaoke and not (title3d.is_3d(item) or zoom_reveal.needs_frames(item)):
        # A plain karaoke title: libass's masks for each word sung so far (and glow step), laid by the engine in turn.
        from app.services.timeline_service import title_masks
        sung = [title_masks(item, fmt, lit=lit) for _, _, lit in karaoke_states(item)]
        if any(state is None for state in sung):
            sung = None
    design = None
    if item.design:
        # A laid-out title: its words as libass's masks over a backing the engine draws itself (designPicture), with
        # its knockout card or fill made there too.
        from app.services.title_design import gpu_plan
        design = gpu_plan(item, fmt, folder, f'{name}-design')
    if letters is None and sung is None and design is None:
        render_text_image(item, fmt, image)
    if zoom_reveal.needs_frames(item) and design is not None:
        # A design with video inside it: its card (designFinished) posed as zoom_reveal.frames poses it.
        around = [int(item.knockout[i:i + 2], 16) for i in (1, 3, 5)] + [round(255 * (item.knockout_wash or 1))]
        return {'kind': 'image', 'path': '', 'design': design, 'around': around,
                'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1, **_frames(item.transform, item.enter, item.exit, frames / fps, frames, fps)}
    if zoom_reveal.needs_frames(item) and letters is not None:
        # Video inside the words: the card made from the masks (knockoutKernel) and posed by the engine as
        # zoom_reveal.frames poses it, its colour (or wash) filling the frame around it however far it flies.
        from app.services.timeline_service import title_finish
        around = [int(item.knockout[i:i + 2], 16) for i in (1, 3, 5)] + [round(255 * (item.knockout_wash or 1))]
        return {'kind': 'image', 'path': '', 'ass': ass_plan(letters, folder, f'{name}-ass', finish=title_finish(item, letters, fmt)), 'around': around,
                'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1, **_frames(item.transform, item.enter, item.exit, frames / fps, frames, fps)}
    if zoom_reveal.needs_frames(item):
        paths, shown = zoom_reveal.frames(item, image, (fmt.width, fmt.height), fps, frames, folder, name)
        return {'kind': 'image', 'path': paths[0], 'paths': paths, 'shown': shown, 'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1,
                'x': [0.5] * frames, 'y': [0.5] * frames, 'scale': [1.0] * frames, 'opacity': [1.0] * frames}
    found = {'kind': 'image', 'path': str(image), 'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1,
             **_frames(item.transform, item.enter, item.exit, frames / fps, frames, fps)}
    if letters is not None:
        from app.services.timeline_service import title_finish
        found.update(path='', ass=ass_plan(letters, folder, f'{name}-ass', finish=title_finish(item, letters, fmt)))
    if design is not None:
        found.update(path='', design=design)
    if sung is not None:
        states = karaoke_states(item)
        from app.services.timeline_service import title_finish
        found.update(path='', ass_states=[ass_plan(letters, folder, f'{name}-sung{number}', finish=title_finish(item, letters, fmt)) for number, letters in enumerate(sung)])
        found['shown'] = [max(n for n, (start, _, _) in enumerate(states) if start <= k / fps + 1e-6) for k in range(frames)]
    elif karaoke:
        states = karaoke_states(item)
        paths = []
        for number, (_, _, lit) in enumerate(states):
            picture = image if lit is None else folder / f'{name}-lit{number}.png'
            if lit is not None:
                render_text_image(item, fmt, picture, lit=lit)
            paths.append(str(picture))
        # Each frame shows the state its moment falls in, as the concat reader and fps filter pick it.
        found['paths'] = paths
        found['shown'] = [max(n for n, (start, _, _) in enumerate(states) if start <= k / fps + 1e-6) for k in range(frames)]
    from app.services import particle_frames
    if particle_frames.particles(item):
        # The engine draws particle-form, magic and write-on itself (particleKernel / penKernel); each frame gets
        # [mode, progress] as particle_frames.moments decides it, [0, 1] where the title is at rest.
        shown = particle_frames.moments(item, fps, frames)
        found['particles'] = [list(shown.get(k, (0, 1.0))) for k in range(frames)]
        if any(mode == 5 for mode, _ in shown.values()):
            from app.services import shatter
            breaking = [round(1 - shown[k][1], 6) if k in shown and shown[k][0] == 5 and shown[k][1] < 0.999 else None for k in range(frames)]
            found['shatter'] = shatter.plan(shatter.mesh(fmt.width, fmt.height, item.position), breaking, folder)
    from app.services import light_writing
    if light_writing.handles(item):
        light = light_writing.plan(item, fmt, fps, frames, folder, f'{name}-light')  # Drawn by the engine (lightSource).
        if light:
            found['light'] = light
    from app.services import title_magic
    if title_magic.handles(item):
        magic = title_magic.plan(item, fmt, fps, frames, folder, f'{name}-magic')  # Drawn by the engine (magicPicture).
        if magic:
            found['magic'] = magic
    if item.graphic and item.graphic.kind=='source':
        # The source roll rounds its overlay offset. Keep it on those same scanlines rather than
        # interpolating the high-contrast panel between scanlines in Core Image.
        found['y']=[.5+math.floor((value_at(item.transform,'y',k/fps)-.5)*fmt.height+.5)/fmt.height for k in range(frames)]
    return found


def _surface_title(item, fmt, folder: Path, name: str, frames: int, pin_at=None) -> dict:
    """A 3D title the engine draws itself (drawTitle): libass's masks, laid by the engine (per word sung for karaoke),
    are the picture it poses, moves letter by letter, tricks and warps per depth layer (gpu_title.surface)."""
    from app.services import ass_masks, gpu_title
    from app.services.timeline_service import karaoke_states, render_text_image, title_finish, title_masks
    fps = fmt.fps
    found = {'kind': 'image', 'path': '', 'start': round(item.start * fps), 'frames': frames, 'source_in': 0, 'speed': 1,
             'x': [.5] * frames, 'y': [.5] * frames, 'scale': [1.] * frames, 'opacity': [1.] * frames}
    source = _surface_source(item, fmt, folder, name, frames)
    if source is not None:
        # A design or a sprite graphic: drawn by the engine, so its box is measured there too (measure_boxes).
        found.update(source)
        box = measure_boxes([found], fmt, folder)[0]
        found['title_surface'] = gpu_title.surface(item, box, fmt, frames, pin_at, folder, name)
        return found
    karaoke = bool(item.karaoke and item.karaoke.words and not item.design)
    states = karaoke_states(item) if karaoke else []
    letters = title_masks(item, fmt)
    finish = title_finish(item, letters, fmt) if letters is not None else None
    # A knockout card covers the frame: its letters' box is not the masks', so it keeps the picture.
    sung = None
    if letters is not None and not (finish and 'knockout' in finish) and karaoke:
        sung = [title_masks(item, fmt, lit=lit) for _, _, lit in states]
        if any(state is None for state in sung):
            letters = sung = None
    if letters is not None and not (finish and 'knockout' in finish):
        from app.services.title3d_render import alpha_box
        box = alpha_box(ass_masks.compose(letters, (fmt.width, fmt.height))[..., 3])  # Only measured; drawn on the GPU.
        if sung is not None:
            found['ass_states'] = [ass_plan(masks, folder, f'{name}-sung{number}', finish=title_finish(item, masks, fmt)) for number, masks in enumerate(sung)]
            found['shown'] = [max(n for n, (start, _, _) in enumerate(states) if start <= k / fps + 1e-6) for k in range(frames)]
        else:
            found['ass'] = ass_plan(letters, folder, f'{name}-ass', finish=finish)
    else:
        image = folder / f'{name}.png'
        render_text_image(item, fmt, image)
        box = gpu_title.picture_box(image)
        found['path'] = str(image)
        if karaoke:
            paths = []
            for number, (_, _, lit) in enumerate(states):
                picture = image if lit is None else folder / f'{name}-lit{number}.png'
                if lit is not None:
                    render_text_image(item, fmt, picture, lit=lit)
                paths.append(str(picture))
            found['paths'] = paths
            found['shown'] = [max(n for n, (start, _, _) in enumerate(states) if start <= k / fps + 1e-6) for k in range(frames)]
    found['title_surface'] = gpu_title.surface(item, box, fmt, frames, pin_at, folder, name)
    return found


def flat_graphic(item) -> bool:
    """Graphics the export lays flat even when set in 3D: they play through their states (add_text_layer's first branch)."""
    return bool(item.graphic and (item.graphic.kind in ('step-list', 'timeline-bar', 'compare-divider', 'visualizer', 'diagram', 'code', 'doodle', 'birds')
                                  or item.enter and item.enter.preset == 'reveal'))


def _surface_source(item, fmt, folder: Path, name: str, frames: int) -> dict | None:
    """What the engine draws for a 3D design, sprite graphic or stroke (designPicture, laidSprites, strokePicture), or None
    for a picture."""
    from app.services import explainer_graphics
    if item.graphic and explainer_graphics.on_sprites(item):
        sheet = explainer_graphics.sprite_sheet(item, fmt, fmt.fps, frames, folder, f'{name}-{item.graphic.kind}', still=True)
        return {'sprites': {k: sheet[k] for k in ('paths', 'origins', 'states', 'post')}, 'shown': sheet['shown']}
    from app.services import stroke_graphics
    if stroke_graphics.handles(item):
        # A stroke or icon in 3D (still: a revealing one is laid flat, flat_graphic): its shapes drawn by the engine
        # (strokePicture), which drawTitle then poses; no picture is drawn here.
        strokes, shown = stroke_graphics.plan(item, fmt, fmt.fps, frames, folder, f'{name}-strokes')
        return {'strokes': strokes, 'shown': shown}
    if item.design and not item.graphic:
        from app.services.title_design import gpu_plan
        design = gpu_plan(item, fmt, folder, f'{name}-design')
        return None if design is None else {'design': design}
    return None


def measure_boxes(items: list[dict], fmt, folder: Path, tool: Path | None = None) -> list:
    """Each item's picture's box as alpha_box gives it (shares of the frame, padded 4 pixels), found by the engine
    itself (measureAndExit) from what it draws, so no picture is drawn here to measure it. None for an empty picture."""
    if tool is None:
        from app.services.cutout_service import helper
        tool = helper(SOURCE)
    import tempfile
    still = [{**item, 'start': 0, 'frames': 1, 'x': [0.5], 'y': [0.5], 'scale': [1.0], 'opacity': [1.0], 'title_surface': None,
              'shown': item['shown'][-1:] if item.get('shown') else None, 'dx': None, 'dy': None, 'zoom': None, 'blur': None,
              'particles': None, 'around': None} for item in items]
    with tempfile.TemporaryDirectory(prefix='.gpu-measure-', dir=folder) as work:
        plan_file = Path(work) / 'measure.json'
        plan_file.write_text(json.dumps({'measure': True, 'width': fmt.width, 'height': fmt.height, 'fps': fmt.fps, 'frames': 1,
                                         'bitrate': 1_000_000, 'output': str(Path(work) / 'measure.mp4'), 'items': still}), encoding='utf-8')
        done = subprocess.run([str(tool), str(plan_file)], capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise RuntimeError(f'The GPU engine could not measure a title: {done.stderr.strip()[-500:]}')
    boxes = [None] * len(items)
    for line in done.stdout.splitlines():
        if not line.startswith('box '):
            continue
        parts = line.split()
        if parts[2] == 'none':
            continue
        x0, y0, x1, y1 = map(int, parts[2:6])
        pad, width, height = 4, fmt.width, fmt.height
        boxes[int(parts[1])] = (max(0, x0 - pad) / width, max(0, y0 - pad) / height, min(width, x1 + 1 + pad) / width, min(height, y1 + 1 + pad) / height)
    return boxes


def _prepared_source(clip, facts, prepared):
    """The source a clip is read from and its first source second, as Builder.add_video_layer picks them: a steadied,
    reversed or background-blurred (focus-pulled) video comes from its prepared copy; a reversed copy runs from the
    source's end, so in..out maps to the mirrored stretch."""
    if facts.media_type != 'video':
        return facts, clip.in_
    steady = clip.stabilise
    backwards = clip.reverse and clip.freeze is None
    portrait = (clip.cutout_pick, clip.blur_amount, clip.focus_pull) if clip.cutout == 'blur' else None
    if not (steady or backwards or portrait):
        return (see_through_source(facts) if facts.has_alpha else facts), clip.in_
    if prepared is None:
        raise ValueError('A steadied, reversed or background-blurred clip needs its prepared copy.')
    source_in = max(0.0, (facts.duration or clip.out) - clip.out) if backwards else clip.in_
    return prepared(clip.media_id, steady, backwards, portrait), source_in


def shape_plan(mask, fmt) -> dict:
    """A shape mask for the engine (shapeCut): its corners in frame pixels (y down) and its feather as a blur's sigma in
    pixels, as write_shape_mask draws it (filled at four times the size, shrunk, then softened)."""
    return {'points': [[round(x * fmt.width, 4), round(y * fmt.height, 4)] for x, y in mask.points], 'feather': round(mask.feather * fmt.height, 4)}


def _halves(clips, fps: int) -> list[int]:
    """Frames either side of each clip's opening cut, as Builder.transition_frames (and transitionHalf in model.ts)."""
    halves = [0] * len(clips)
    for number, (before, clip) in enumerate(zip(clips, clips[1:]), start=1):
        (first, length), (start, own) = clip_frames(before, fps), clip_frames(clip, fps)
        if clip.transition_in and first + length == start:
            halves[number] = min(round(clip.transition_in.duration * fps / 2), length // 2, own // 2)
    return halves


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _transition(transition, frames: int, height: int, width: int = 1920, folder: Path | None = None) -> dict:
    """How the clip before and this one mix, frame by frame through the transition: weights of the clip before, this
    clip and a fill colour (ffmpeg xfade: fade, and fadeblack/fadewhite or the custom dip of animation.xfade_name),
    and for a cross blur the blur at each frame (Builder.whip_blur)."""
    from app.services.animation import CROSS_BLUR, WHIP_BLUR
    from app.services.moving_transitions import ZOOM_BLUR, ZOOM_REACH
    kind = transition.kind
    colour = (transition.color or ('#ffffff' if kind == 'flash' else '#000000')).lower()
    weights, blur = [], []
    for i in range(frames):
        p = 1 - i / frames  # xfade's progress: 1 shows the clip before, 0 this one.
        if kind in ('dip', 'flash'):
            before, after = _smooth((p - .8) / .2), _smooth((p - .2) / .8)
            weights.append([round(p * before, 6), round((1 - p) * (1 - after), 6), round(p * (1 - before) + (1 - p) * after, 6)])
        else:
            weights.append([round(p, 6), round(1 - p, 6), 0])
        peak = CROSS_BLUR if kind == 'cross-blur' else WHIP_BLUR if kind == 'whip' else 0  # A whip blurs sideways only (Builder.whip_blur).
        blur.append(round(peak * height * math.sin(math.pi * min(1, (i + 0.5) / frames)), 4))
    # Whip: xfade slideleft, the old clip pushed out left by the new one; per frame, xfade's progress (1: the old clip).
    slide = [round(1 - i / frames, 6) for i in range(frames)] if kind == 'whip' else None
    # Cross zoom (moving_transitions.cross_zoom): per frame the old clip's size, the new one's, and the streaks.
    zoom = None
    if kind == 'cross-zoom':
        zoom = []
        for i in range(frames):
            q = i / frames; e = q * q * (3 - 2 * q)
            zoom.append([round(1 + (ZOOM_REACH - 1) * e, 6), round(ZOOM_REACH - (ZOOM_REACH - 1) * e, 6), round(math.sin(math.pi * q) * ZOOM_BLUR, 6)])
    split = None
    if kind == 'split':
        from app.services.split_transition import panels
        split = [panels(k/frames, transition.split_panels, transition.split_direction, width, height, transition.split_style) for k in range(frames)]
    screen = None
    if kind == 'split-screen':
        from app.services.split_screen import parts
        screen = [parts(k / frames, transition.direction, width, height) for k in range(frames)]
    from app.services import gpu_transitions
    moved = gpu_transitions.plan(transition, frames, width, height, folder) if kind in gpu_transitions.KINDS else {}
    return {**moved, 'slide': slide, 'zoom': zoom, 'screen': screen, 'split': split, 'split_shadow': max(2, round(height*.012)) if kind == 'split' and transition.split_style == 'shadow' else 0, 'kind': kind, 'frames': frames, 'weights': weights, 'blur': blur, 'fill': [int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5)]}


def plan(timeline: Timeline, media: Callable[[int], MediaFacts], output: Path, bitrate: int, folder: Path | None = None, masks=None, until: float | None = None, since: float = 0.0, prepared=None) -> dict:
    """The engine's plan for a timeline `unsupported` accepts. Title pictures are drawn into `folder`. `since` and
    `until`: only that stretch (seconds), for a look at one moment; frames before `since` are not drawn."""
    from app.services.timeline_service import playing_timeline
    from app.services import gpu_documentary
    timeline=playing_timeline(timeline)
    fps = timeline.format.fps
    items = []
    from app.services.timeline_service import BRAND_LAYER_IDS
    finish_at = None  # The finish goes over everything drawn before the first caption (finish_service: captions stay clear).
    end = timeline.duration if until is None else min(timeline.duration, until)
    shows = lambda start, length: start < end + 0.5 and start + length > since - 0.5  # Shown in the stretch drawn (with a little room).
    brand_items, brand_from = [], None  # Brand layers draw after the finish, before the captions (Builder.add_brand_layers).
    for position, layer in enumerate(timeline.layers):
        if brand_from is not None:
            brand_items += items[brand_from:]; del items[brand_from:]; brand_from = None
        if layer.hidden or layer.kind not in ('video', 'text','captions','adjust','blur'):
            continue
        if layer.kind == 'blur':
            # Blur boxes hide what is drawn so far under a posed soft oval or box (add_blur_layer): the engine makes the
            # mask and the blur or blocks itself (blurBoxMask, hiddenUnder).
            for item in sorted(layer.items, key=lambda box: box.start):
                if shows(item.start, item.length):
                    items.append(blur_box_plan(item, timeline.format))
            continue
        if layer.kind == 'video' and layer.id in BRAND_LAYER_IDS and layer.items:
            brand_from = len(items)
        if layer.kind == 'captions' and finish_at is None:
            finish_at = len(items)
        if layer.kind == 'adjust':
            # A grade of everything drawn so far, faded as adjust_layer.strength says (the engine's "grade" items).
            # Cinema bars (adjust_layer.bar_height) are laid over it, frame by frame; a span with only bars grades nothing.
            from app.services.adjust_layer import bar_height, grade_filters, strength
            for item in sorted(layer.items, key=lambda entry: entry.start):
                first, count = round(item.start * fps), max(1, round(item.length * fps))
                grades = bool(grade_filters(item))
                items.append({'kind': 'grade', 'path': '', 'start': first, 'frames': count, 'source_in': 0, 'speed': 1, 'x': [], 'y': [], 'scale': [],
                              'opacity': [round(strength(item, (first + k) / fps), 5) if grades else 0 for k in range(count)],
                              'colour': colour_constants(item.adjust, item.look), 'wheels': wheel_vectors(item.wheels),
                              'glow': glow_constants(item.dreamy_glow, 1.0)})
                if item.cinema_bars:
                    items[-1]['cinema_bars'] = [bar_height(item, (first + k) / fps, timeline.format.width, timeline.format.height) for k in range(count)]
            continue
        if layer.kind=='captions':
            for number,item in enumerate(layer.items):
                if not shows(item.start, item.length_): continue
                items.append(gpu_documentary.caption(item,layer,timeline.format,folder or output.parent,f'caption-{position}-{number}'))
            continue
        if layer.kind == 'text':
            for number, item in enumerate(sorted(layer.items, key=lambda text: text.start)):
                if not shows(item.start, item.length):
                    continue  # Outside the stretch being drawn: its picture (and any particle frames) need not be made.
                items.append(_title(item, timeline.format, folder or output.parent, f'title-{position}-{number}', _pin(timeline, media, item)))
                if (turning := flat_title_rotation(item, timeline.format.fps)) is not None:
                    items[-1]['rotation'] = turning
                from app.services.title3d import is_3d
                if timeline.shutter_blur and not is_3d(item) and not item.knockout and not items[-1].get('title_surface') and not items[-1].get('around'):
                    items[-1]['shutter'] = [1] * items[-1]['frames']  # Flat titles and graphics; 3D and knockout ones keep sharp.
            continue
        clips = sorted((clip for clip in layer.items if clip.enabled), key=lambda clip: clip.start)
        halves = _halves(clips, fps)
        dividers = _dividers(timeline)
        for number, clip in enumerate(clips):
            head, tail = halves[number], halves[number + 1] if number + 1 < len(clips) else 0
            first, base = clip_frames(clip, fps)
            facts, source_in = _prepared_source(clip, media(clip.media_id), prepared)
            # A frozen cut-out is read from the video and its mask at the held moment (times below); any other freeze is
            # that frame as a picture.
            held_cut = clip.freeze is not None and clip.cutout == 'remove' and facts.media_type == 'video'
            if not held_cut:
                facts = gpu_documentary.frozen(clip,facts,timeline.format,folder or output.parent,f'clip-{position}-{number}')
            # As the export: a transition is centred on the cut. The clip before plays on for half of it and this one
            # starts half of it early (its first frame held where the source has nothing earlier); their entrances and
            # exits give way to it.
            enter, exit_ = None if head else clip.enter, None if tail else clip.exit
            items.append({'kind': facts.media_type, 'path': str(facts.path), 'start': first - head, 'frames': base + head + tail,
                          'source_in': source_in - head * clip.speed / fps, 'speed': clip.speed, 'colour': colour_constants(clip.adjust, clip.look), 'wheels': wheel_vectors(clip.wheels), 'film': film_constants(clip.old_film), 'glow': glow_constants(clip.dreamy_glow, _canvas_fit(clip, enter, exit_, facts, timeline.format)), 'key': key_constants(clip.chroma) if clip.chroma else None,
                          **_frames(clip.transform, enter, exit_, base / fps, base + head + tail, fps, head, as_clip=True)})
            if clip.ramp and clip.freeze is None and facts.media_type == 'video':
                # As the export retimes the source by the ramp (ramp.py): each frame shows the source second the ramp
                # reaches then. The ramp's first speed carries on into a transition's extra frames before the clip.
                from app.services.ramp import ramp_share
                span = clip.out - clip.in_
                # The export keeps, for each frame, the source frame the ramp moves nearest to it; the engine shows the
                # latest frame at or before a time. Asking half a frame later makes the two the same frame.
                items[-1]['times'] = [round(source_in + ramp_share(clip.ramp, (k - head + 0.5) / fps / clip.length) * span, 6) for k in range(base + head + tail)]
                items[-1]['source_in'] = items[-1]['times'][0]
            if held_cut:
                items[-1]['times'] = [round(clip.freeze, 6)] * (base + head + tail)
                items[-1]['source_in'] = round(clip.freeze, 6)
            if clip.shape_mask:
                items[-1]['shape'] = shape_plan(clip.shape_mask, timeline.format)
            if clip.stretch != 1:
                items[-1]['stretch'] = clip.stretch
            if clip.crop is not None:
                items[-1]['crop'] = [clip.crop.x0, clip.crop.y0, clip.crop.x1, clip.crop.y1]
            from app.services.gpu_masks import resolve
            items[-1]['mask_path'] = resolve(clip, facts, masks)
            items[-1]['blend'] = layer.blend
            if clip.composite and (clip.composite.choke or clip.composite.match or clip.composite.wrap):
                items[-1]['composite'] = composite_plan(clip.composite, timeline.format, layer.blend == 'normal')
            if clip.zoom_blur and clip.zoom_blur.intensity > 0:
                effect = clip.zoom_blur
                items[-1]['zoom_blur'] = {'scales': [round(1 + .22 * effect.intensity * k / 7, 6) for k in range(8)],
                                         'x': effect.center_x, 'y': effect.center_y}
            from app.services import gpu_fx
            fx = gpu_fx.plan(clip, facts, timeline.format, enter, exit_, head, fps, items[-1]['film'])
            if fx:  # Stylised effects: worked on in the clip's fitted working canvas, film grain, zoom blur and glow with them.
                items[-1].update(fx=fx, film=None, glow=None, zoom_blur=None, stretch=None)
            items[-1]['rotation'] = [value_at(clip.transform, 'rotation', (k - head) / fps) for k in range(base + head + tail)]
            items[-1]['turn'] = turn_plan(clip.adjust)
            items[-1]['hdr'] = hdr_plan(facts)
            if clip.beat_pulse:
                pulse = clip.beat_pulse
                for k in range(base + head + tail):
                    t = (k - head) / fps + BEAT_SLACK
                    phase = max(0, t - pulse.offset) % (60 / pulse.bpm)
                    amount = max(0, 1 - phase / .18) if t >= pulse.offset else 0
                    items[-1]['scale'][k] *= 1 + pulse.size * pulse.strength * amount
            if clip.id in dividers:
                # As timeline_service.compare: only what lies right of the divider shows, stepped as the divider is drawn.
                from app.services.compare_graphics import split_at
                divider = dividers[clip.id]
                offset = (round(divider.start * fps) - (first - head)) / fps
                items[-1]['split_left'] = [math.floor(timeline.format.width * split_at(divider.graphic, k / fps - offset, fps) + .5) for k in range(base + head + tail)]
            if timeline.shutter_blur and layer.blend in (None, 'normal') and layer.id not in BRAND_LAYER_IDS and not (clip.composite and clip.composite.wrap):
                # Not while a transition draws the clip (its first and last frames that cross the next or last clip).
                count = base + head + tail
                items[-1]['shutter'] = [0 if k < 2 * head or k >= count - 2 * tail else 1 for k in range(count)]
            if head:
                items[-1]['transition'] = _transition(clip.transition_in, 2 * head, timeline.format.height, timeline.format.width, folder or output.parent)
    if brand_from is not None:
        brand_items += items[brand_from:]; del items[brand_from:]
    finish_at = len(items) if finish_at is None else finish_at
    items[finish_at:finish_at] = brand_items  # Right after the finish.
    return {'width': timeline.format.width, 'height': timeline.format.height, 'fps': fps, 'frames': round(min(timeline.duration, until if until is not None else timeline.duration) * fps),
            'first': round(since * fps), 'bitrate': bitrate, 'output': str(output), 'items': items,
            'project_lut': project_lut_plan(timeline, folder or output.parent),
            'finish': finish_plan(timeline.finish, timeline.format.width, timeline.format.height), 'finish_at': finish_at}


def project_lut_plan(timeline, folder: Path):
    if not timeline.lut or timeline.lut_amount <= 0:
        return None
    from app.services.lut_service import read
    import numpy as np
    size, rgb = read(timeline.lut)
    rgba = np.ones((size ** 3, 4), dtype='<f4')
    rgba[:, :3] = rgb
    path = folder / 'project-lut.rgba'
    rgba.tofile(path)
    return {'path': str(path.resolve()), 'size': size, 'amount': timeline.lut_amount}


def finish_plan(finish, width: int, height: int) -> dict | None:
    """The cinematic finish for the engine, from finish_service's own formulas: the grade as a 33³ colour cube (red
    fastest), the glow as finish_filters makes it (a quarter-size threshold, blurred, screened on), the vignette's
    amount, the grain's strength in 8-bit levels and the bars in pixels."""
    if finish is None:
        return None
    import numpy as np
    from app.services import finish_service as fs
    cube = None
    if finish.grade > 0:
        steps = np.linspace(0, 1, fs.LUT_SIZE)
        blue, green, red = np.meshgrid(steps, steps, steps, indexing='ij')
        graded = fs.tone(np.stack([red, green, blue], axis=-1).reshape(-1, 3), finish.grade)
        cube = [round(float(v), 6) for v in np.concatenate([graded, np.ones((graded.shape[0], 1))], 1).reshape(-1)]
    small = (max(2, width // 4 // 2 * 2), max(2, height // 4 // 2 * 2))
    side, top = fs.bar_shares(width, height, finish.bars_ratio) if finish.letterbox else (0.0, 0.0)
    colour = finish.bars_colour.lstrip('#')
    return {'cube': cube, 'cube_size': fs.LUT_SIZE, 'glow': finish.glow, 'glow_small': list(small), 'glow_sigma': fs.GLOW_RADIUS * small[1],
            'vignette': finish.vignette, 'vignette_from': fs.VIGNETTE_FROM, 'vignette_to': fs.VIGNETTE_TO, 'grain': finish.grain * fs.GRAIN_SPAN * 255 / 2,
            'bars': [round(side * width), round(top * height)], 'bar_colour': [int(colour[k:k + 2], 16) / 255 for k in (0, 2, 4)]}


def render(timeline: Timeline, media: Callable[[int], MediaFacts], output: Path, on_progress: Callable[[int], None] = lambda _: None,
           bitrate: int = 16_000_000, tool: Path | None = None, masks=None, should_cancel=lambda: False, until: float | None = None, since: float = 0.0,
           prepared=None) -> None:
    """A silent video of `timeline` drawn on the GPU. Raises ValueError naming what it cannot draw yet."""
    missing = unsupported(timeline, media)
    if missing:
        raise ValueError('The GPU engine cannot draw these yet: ' + ', '.join(missing))
    if tool is None:
        from app.services.cutout_service import helper
        tool = helper(SOURCE)
    import tempfile
    pictures = tempfile.TemporaryDirectory(prefix='.gpu-titles-', dir=output.parent)
    work = plan(timeline, media, output, bitrate, Path(pictures.name), masks, until, since, prepared)
    plan_file = output.with_suffix('.plan.json')
    plan_file.write_text(json.dumps(work), encoding='utf-8')
    process = None
    errors = tempfile.TemporaryFile(mode='w+')
    try:
        process = subprocess.Popen([str(tool), str(plan_file)], stdout=subprocess.PIPE, stderr=errors, text=True)
        from app.services.job_service import stop_process_when, JobCancelled
        last_frame = [time.monotonic()]
        stalled = [False]
        def stop():
            stalled[0] = time.monotonic() - last_frame[0] > 180
            return should_cancel() or stalled[0]
        stop_process_when(process, stop)
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith('frame '):
                last_frame[0] = time.monotonic()
                on_progress(min(99, int(int(line.split()[1]) / max(1, work['frames']) * 100)))
        errors.seek(0)
        error = errors.read()
        process.stdout.close()
        if process.stderr:
            process.stderr.close()
        code = process.wait()
        if should_cancel():
            raise JobCancelled()
        if stalled[0]:
            raise RuntimeError('GPU renderer stopped reporting frames')
        if code or not output.exists():
            raise RuntimeError(f"The GPU engine failed: {error.strip()[-500:] or (f'it crashed (signal {-code})' if code < 0 else f'it stopped with code {code}')}")
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        errors.close()
        plan_file.unlink(missing_ok=True)
        pictures.cleanup()
