"""The stylised clip effects for the GPU engine (gpu_render.swift's `stylised`): echo, mirror, zoom blur, tilt-shift,
old film's stock, scratches, dust and weave, signal damage, lens surface, colour splash, dreamy glow and tone grade.

clip_chain (timeline_service.py) runs them in this order on the picture fitted into its working canvas, mirror, zoom blur
and tilt-shift before the canvas is padded and the rest after. The engine does the same: it fits the picture into the
same canvas size, pads it, and works in the canvas's own whole pixels, so every constant here is ffmpeg's own.
"""
from __future__ import annotations

import math

from app.services.timeline_service import LUMA_BLUE, LUMA_GREEN, LUMA_RED, TILT_SIGMA, ZOOM_TAPS, supersample

# Measured on encoded video as FILM_GRAIN_SCALE was: ffmpeg's noise=allf=t+u ends up stronger than its setting.
NOISE_SCALE = 4.3


def _hex(colour: str) -> list[float]:
    return [int(colour[at:at + 2], 16) / 255 for at in (1, 3, 5)]


def _rescale(a: int, b: int, c: int) -> int:
    """av_rescale: a·b/c rounded to nearest, halves away from zero."""
    return (a * b + c // 2) // c


def fitted(facts, canvas: tuple[int, int], stretch: float) -> tuple[int, int]:
    """The picture's size after clip_chain's square pixels, stretch and scale=W:H:force_original_aspect_ratio=decrease."""
    width, height = facts.width, facts.height
    sar = getattr(facts, 'sar', None) or 1
    width = int(width * sar / 2) * 2
    if stretch != 1:
        width = max(2, round(width * stretch / 2) * 2)
    W, H = canvas
    return min(_rescale(H, width, height), W), min(_rescale(W, height, width), H)


def has_any(clip) -> bool:
    return bool(clip.echo or clip.mirror or (clip.tilt_shift and (clip.tilt_shift.blur > 0 or clip.tilt_shift.saturation > 0))
                or (clip.tone_grade and clip.tone_grade.intensity > 0) or (clip.colour_splash and clip.colour_splash.intensity > 0)
                or (clip.signal_damage and clip.signal_damage.intensity > 0) or (clip.lens_surface and clip.lens_surface.intensity > 0)
                or (clip.old_film and clip.old_film.intensity > 0 and (clip.old_film.scratches or clip.old_film.dust or clip.old_film.weave)))


def plan(clip, facts, fmt, enter, exit_, head: int, fps: int, film: dict | None) -> dict | None:
    """The engine's `fx` for a clip, or None when it uses none of these (the engine's plain path then)."""
    if not has_any(clip) or not facts.width or not facts.height:
        return None
    from app.services.gpu_render import glow_constants
    scale = supersample(clip.transform, enter, exit_, facts, fmt)
    cw, ch = round(fmt.width * scale / 2) * 2, round(fmt.height * scale / 2) * 2
    ow, oh = fitted(facts, (cw, ch), clip.stretch)
    # As the export reads the source from `wanted`: its frames start at t = 0 once the source has them; the first is held.
    from app.services.ramp import segments as ramp_segments
    rate = clip.speed * (ramp_segments(clip.ramp)[0].r0 if clip.ramp else 1)
    wanted = clip.in_ - head * rate / fps
    held = max(0, math.ceil(-wanted * fps / rate)) if facts.media_type != 'image' else 0
    fx: dict = {'canvas': [cw, ch], 'fit': [ow, oh], 'pad': [(cw - ow) // 2, (ch - oh) // 2], 'held': held, 'film': film}
    if clip.echo:
        e = clip.echo
        if e.mode == 'smear':
            fx['echo'] = {'smear': True, 'decay': round(e.decay, 3), 'weights': []}
        else:
            weights = [round(e.decay ** i, 4) for i in range(e.trails)]  # Newest first.
            fx['echo'] = {'smear': False, 'decay': 0, 'weights': weights}
    if clip.mirror:
        m = clip.mirror
        fx['mirror'] = {'mode': ['left', 'top', 'quad', 'kaleido'].index(m.mode), 'wedge': 2 * math.pi / m.segments, 'turn': math.radians(m.angle)}
    if clip.zoom_blur and clip.zoom_blur.intensity > 0:
        z = clip.zoom_blur
        fx['zoom'] = {'scales': [round(1 + .22 * z.intensity * i / (ZOOM_TAPS - 1), 6) for i in range(ZOOM_TAPS)], 'x': z.center_x, 'y': z.center_y}
    if clip.tilt_shift and (clip.tilt_shift.blur > 0 or clip.tilt_shift.saturation > 0):
        t = clip.tilt_shift
        fx['tilt'] = {'sigma': max(.5, TILT_SIGMA * t.blur * min(cw, ch)) if t.blur > 0 else 0, 'focus': t.focus_y, 'edge': .5 * t.band,
                      'saturation': 1 + .6 * t.saturation if t.saturation > 0 else 1}
    old = clip.old_film
    if old and old.intensity > 0 and (old.scratches or old.dust or old.weave):
        k = old.intensity
        marks = {'scratch': round(.10 + .35 * old.scratches * k, 3) if old.scratches > 0 else 0,
                 'dust': round(.18 + .42 * old.dust * k, 3) if old.dust > 0 else 0, 'weave': [0, 0]}
        if old.weave > 0:
            marks['weave'] = [max(2, round(cw * .008 * old.weave * k)), max(2, round(ch * .004 * old.weave * k))]
        fx['marks'] = marks
    s = clip.signal_damage
    if s and s.intensity > 0:
        a = s.intensity
        fx['signal'] = {'shift': max(1, round(cw * .012 * s.rgb_split * a)) if s.rgb_split > 0 else 0,
                        'jitter': max(2, round(cw * .025 * s.jitter * a)) if s.jitter > 0 else 0, 'rate': 29 if s.mode == 'glitch' else 13,
                        'lines': round(s.scanlines * a * (.20 if s.mode == 'vhs' else .11), 3) if s.scanlines > 0 else 0,
                        'spacing': 3 if s.mode == 'vhs' else 5,
                        'noise': round(30 * s.noise * a * (1.25 if s.mode == 'vhs' else .75), 3) * NOISE_SCALE if s.noise > 0 else 0,
                        'vhs': s.mode == 'vhs', 'saturation': round(max(.75, 1 - .18 * a), 3)}
    lens = clip.lens_surface
    if lens and lens.intensity > 0:
        cell = max(48, round(min(cw, ch) / (3.5 + lens.amount * 5)))
        radius = cell * (.13 + lens.amount * .07)
        fx['lens'] = {'dirt': lens.mode == 'dirt', 'cell': cell, 'across': round(cell * .31, 3), 'down': round(cell * .27, 3),
                      'middle': round(cell / 2, 3), 'radius': round(radius, 3),
                      'shade': round(max(.55, 1 - lens.intensity * .34), 4), 'shift': round(11 * lens.refraction * lens.intensity, 3),
                      'inner': round(radius * (1 - .18 * (1 + lens.softness)), 3), 'lift': round(.16 * lens.intensity, 4)}
    splash = clip.colour_splash
    if splash and splash.intensity > 0:
        red, green, blue = _hex(splash.color)
        luma = LUMA_RED * red + LUMA_GREEN * green + LUMA_BLUE * blue
        fx['splash'] = {'cb': round((blue - luma) / 1.8556, 6), 'cr': round((red - luma) / 1.5748, 6), 'intensity': splash.intensity,
                        'tolerance': splash.tolerance, 'softness': splash.softness}
    fx['glow'] = glow_constants(clip.dreamy_glow, 1.0)
    tone = clip.tone_grade
    if tone and tone.intensity > 0:
        fx['tone'] = {'duotone': tone.mode == 'duotone', 'shadow': _hex(tone.shadow), 'highlight': _hex(tone.highlight),
                      'balance': round(.5 - tone.balance, 5), 'intensity': round(tone.intensity, 5)}
    return fx
