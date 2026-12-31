"""Compiles a timeline into one ffmpeg graph, and upgrades older project recipes."""
from __future__ import annotations

import functools
import logging
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

from app.api.schemas import VideoEditRequest
from app.services.finish_service import finish_filters
from app.services.cutout_service import make_space_mask
from app.services.ramp import ramp_time_expression, segments as ramp_segments
from app.services.animation import BEAT_SLACK, chroma_yuv, CROSS_BLUR, LOOKS, OPACITY_SPAN, WHIP_BLUR, look_at, xfade_name, offset_expression, scale_expression
from app.services import particle_frames, title3d
from app.services.title3d_render import render_title_frames
from app.services.font_service import fonts_dir
from app.services import zoom_reveal
from app.services.moving_transitions import MOVING_KINDS, Moves
from app.services.job_service import JobCancelled, stop_process_when
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import clip_frames, value_at, Adjust, Animation, ShapeMask, BlurBox, BlurLayer, Caption, CaptionLayer, Chroma, Clip, Format, Sound, Text, Timeline, Transform, VideoLayer
from app.services.video_edit_service import (
    BT709_OUTPUT_ARGS, DEFAULT_LYRIC_FONT, HDR_TO_BT709, LYRIC_FONTS_DIR, ass_timestamp, lyric_font_for, NO_OUTPUT_GRACE_SECONDS, SD_COLOR_SPACES, STALLED_AFTER_SECONDS, TAG_BT709, TO_BT709, run_cancellable, write_lyrics,
)

logger = logging.getLogger(__name__)
AUDIO_FORMAT = 'aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo'
# Watermark layers, mirrored with frontend/src/timeline/brand.ts. They draw after the cinematic finish, before captions.
BRAND_LAYER_IDS = ('brand', 'brand-clips')


@functools.lru_cache(maxsize=1)
def _hardware_h264(ffmpeg: str) -> bool:
    """True when this ffmpeg has a hardware H.264 encoder (Apple Silicon VideoToolbox, Quick Sync, NVENC)."""
    try:
        out = subprocess.run([ffmpeg, '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(name in out for name in ('h264_videotoolbox', 'h264_qsv', 'h264_nvenc'))
# Matched by editor/audio.ts. A gentle ratio dips music by about 8 to 14 dB under normal speech.
DUCK_THRESHOLD = 0.02
DUCK_RATIO = 2
DUCK_FILTER = f'sidechaincompress=threshold={DUCK_THRESHOLD}:ratio={DUCK_RATIO}:attack=20:release=400:level_sc=1'
LUMA_RED, LUMA_GREEN, LUMA_BLUE = 0.2126, 0.7152, 0.0722
MAX_SUPERSAMPLE = 4
MIN_WORK_SCALE = 0.1
LOUDNORM = 'loudnorm=I=-14:TP=-1:LRA=11'  # -14 LUFS is what the main social platforms aim for.
MAX_ATEMPO_STEP = 2.0
# A source's prepared copy: (media id, steadied, reversed, background blurred) to the copy's facts.
Prepared = Callable[[int, bool, bool, Any], MediaFacts]  # The last: None, or (who stays sharp, blur amount, focus pull) for a blurred background.
RAMP_MARGIN = 2.0  # Seconds.
BLUR_REACH = 0.04  # A blur box's strength at 1, as a share of the frame height. Matches timeline/blur.ts.
BLUR_FEATHER = 0.12
BLOCK_REACH = 0.06
MIN_ATEMPO_STEP = 0.5


@dataclass
class Compiled:
    args: list[str]
    graph: str
    duration: float
    audio_args: list[str]
    audio_graph: str
    normalize_audio: bool = False

    @property
    def has_audio(self) -> bool:
        return bool(self.audio_graph)


def ease_expression(name: str, p: str) -> str:
    return {'linear': p, 'easeOut': f'(1-pow(1-{p},3))',
            'easeInOut': f'if(lt({p},0.5),4*pow({p},3),1-pow(-2*{p}+2,3)/2)',
            'bounce': f'(1+2.70158*pow({p}-1,3)+1.70158*pow({p}-1,2))',
            'snap': f'if(gte({p},1),1,1-pow(2,-10*{p}))'}[name]


def property_expression(transform: Transform, prop: str, clock: str = 't') -> str:
    """The curve from timeline_schema.value_at as an ffmpeg expression of `clock`.

    The pieces are picked by a balanced tree of if(lt(...)), not a chain: ffmpeg's expression parser gives up past about
    a hundred nested levels, and followed or kept-clear titles carry hundreds of keys. A tree of n keys is only about
    log2(n) deep, and each frame evaluates only one path through it. The values are exactly value_at's.
    """
    keys = transform.keyframes.get(prop)
    if not keys:
        return f'{getattr(transform, prop)}'
    # Each piece holds from its start time until the next piece's start: the first key's value before it, each segment
    # between two keys, then the last key's value. At a key's own time a segment gives that key's value, as value_at does.
    pieces: list[tuple[float | None, str]] = [(None, f'{keys[0].v}')]
    for a, b in zip(keys, keys[1:]):
        if b.t <= a.t:
            continue  # Never reached by value_at.
        p = f'(({clock}-({a.t}))/{b.t - a.t})'  # A slice's move under way has its first key before zero.
        pieces.append((a.t, f'{a.v}+({b.v - a.v})*{ease_expression(a.ease, p)}'))
    pieces.append((keys[-1].t, f'{keys[-1].v}'))

    def pick(low: int, high: int) -> str:
        if low == high:
            return pieces[low][1]
        middle = (low + high + 1) // 2
        return f'if(lt({clock},{pieces[middle][0]}),{pick(low, middle - 1)},{pick(middle, high)})'
    return pick(0, len(pieces) - 1)


def adjust_filters(adjust: Adjust) -> list[str]:
    filters = []
    if adjust.rotation == 90:
        filters.append('transpose=clock')
    elif adjust.rotation == 180:
        filters += ['hflip', 'vflip']
    elif adjust.rotation == 270:
        filters.append('transpose=cclock')
    if adjust.flip_horizontal:
        filters.append('hflip')
    if adjust.flip_vertical:
        filters.append('vflip')
    return filters


# Light wrap, mirrored in the preview shader (playback.ts): the edge band and the background blur, as shares of the frame
# height, and how strongly the band takes the blurred background.
WRAP_EDGE, WRAP_BLUR, WRAP_GAIN = .003, .012, 1.4
# Edge tightening: the alpha blurred (sigma CHOKE_REACH x choke x height), then kept from CHOKE_LOW to CHOKE_HIGH, which pulls the
# edge in by about the blur's width and keeps it soft; times the clip's own alpha so it never grows. Also in playback.ts.
CHOKE_REACH, CHOKE_LOW, CHOKE_HIGH = .01, .84, .977


def match_gain(composite) -> tuple[float, float, float]:
    """The colour gains actually applied: measured gains scaled by how much of the match is wanted."""
    if not composite or not composite.match_gain or not composite.match:
        return (1.0, 1.0, 1.0)
    return tuple(1 + (gain - 1) * composite.match for gain in composite.match_gain)


def chroma_filters(chroma: Chroma, image: bool) -> list[str]:
    """Keyed in BT.709 YUV, the same space the preview shader measures distance in."""
    y, u, v = chroma_yuv(chroma.color)
    red, green, blue = (int(chroma.color[index:index + 2], 16) for index in (1, 3, 5))
    steps = ['scale=out_color_matrix=bt709:out_range=tv'] if image else []
    steps += ['format=yuva444p', f'chromakey=color=0x{y:02x}{u:02x}{v:02x}:similarity={chroma.similarity}:blend={chroma.softness}:yuv=1', 'format=gbrap']
    if chroma.spill:
        kind = 'blue' if blue > green else 'green'
        steps.append(f'despill=type={kind}:mix=0.5:expand=0:red=0:green={-chroma.spill if kind == "green" else 0}:blue={-chroma.spill if kind == "blue" else 0}:brightness=0:alpha=0')
    return steps


def blur_grid(amount: float, width: int, height: int) -> tuple[int, int]:
    """Columns and rows of blocks when pixelating. Shares of the frame, so every export size gets the same blocks."""
    rows = max(2, round(1 / (max(0.05, amount) * BLOCK_REACH)))
    return max(2, round(rows * width / height)), rows


def blur_filters(item: BlurBox, fmt: Format) -> str:
    """The whole frame blurred or in blocks. The mask then keeps only the box. Matches hidden() in the preview shader."""
    if item.style == 'pixelate':
        columns, rows = blur_grid(item.amount, fmt.width, fmt.height)
        return f'scale={columns}:{rows}:flags=area,scale={fmt.width}:{fmt.height}:flags=neighbor'
    return f'gblur=sigma={item.amount * BLUR_REACH * fmt.height:.3f}:steps=3'


SHAPE_SUPERSAMPLE = 4  # Drawn larger, then shrunk, so a hard edge is smooth even with no feather.


def write_shape_mask(mask: ShapeMask, width: int, height: int, target: Path) -> None:
    """White inside the shape, clear outside, with a soft edge. The preview uses this same picture."""
    from PIL import ImageDraw, ImageFilter
    big = Image.new('L', (width * SHAPE_SUPERSAMPLE, height * SHAPE_SUPERSAMPLE), 0)
    ImageDraw.Draw(big).polygon([(x * width * SHAPE_SUPERSAMPLE, y * height * SHAPE_SUPERSAMPLE) for x, y in mask.points], fill=255)
    alpha = big.resize((width, height), Image.LANCZOS)
    if mask.feather:
        alpha = alpha.filter(ImageFilter.GaussianBlur(mask.feather * height))
    picture = Image.new('RGBA', (width, height), (255, 255, 255, 0))
    picture.putalpha(alpha)
    picture.save(target)


def write_blur_mask(item: BlurBox, fmt: Format, target: Path) -> None:
    """A full frame, clear except a soft oval or box in the middle, sized for a scale of 1."""
    W, H = fmt.width, fmt.height
    box_w, box_h = item.width * W, item.height * H
    columns = (np.arange(W) + 0.5 - (W - box_w) / 2) / box_w * 2 - 1
    rows = (np.arange(H) + 0.5 - (H - box_h) / 2) / box_h * 2 - 1
    x, y = np.meshgrid(columns, rows)
    distance = np.hypot(x, y) if item.shape == 'oval' else np.maximum(np.abs(x), np.abs(y))
    alpha = np.clip((1 - distance) / BLUR_FEATHER, 0, 1)
    picture = np.full((H, W, 4), 255, np.uint8)
    picture[..., 3] = np.round(alpha * 255).astype(np.uint8)
    Image.fromarray(picture, 'RGBA').save(target)


from app.services.colour_wheels import wheel_filters  # noqa: E402


def picture_filters(adjust: Adjust, look: str) -> list[str]:
    """The preview shader's steps in its order, on RGB values, so the two can't disagree."""
    red, green, blue, contrast, saturation = LOOKS[look]
    contrast *= adjust.contrast
    saturation *= adjust.saturation
    b = adjust.brightness
    warm = adjust.temperature
    filters = []
    if (red, green, blue, b, warm, adjust.tint) != (1, 1, 1, 1, 1, 1):
        # The same tint vector the shader builds: warmth splits between red and blue, tint moves green.
        filters.append(f'colorchannelmixer=rr={red * b * warm:.5f}:gg={green * b * adjust.tint:.5f}:bb={blue * b * (2 - warm):.5f}')
    if adjust.gamma != 1:
        inv = 1 / adjust.gamma
        power = f"pow(val/255,{inv:.5f})*255"
        filters.append(f"lutrgb=r='{power}':g='{power}':b='{power}'")
    if adjust.fade > 0:
        fade = f"val*(1-{adjust.fade:.5f})+255*{adjust.fade:.5f}"
        filters.append(f"lutrgb=r='{fade}':g='{fade}':b='{fade}'")
    if contrast != 1:
        curve = f'clip((val-127.5)*{contrast:.5f}+127.5,0,255)'
        filters.append(f"lutrgb=r='{curve}':g='{curve}':b='{curve}'")
    if saturation != 1:
        keep = 1 - saturation
        r, g, l = LUMA_RED * keep, LUMA_GREEN * keep, LUMA_BLUE * keep
        filters.append(f'colorchannelmixer=rr={r + saturation:.5f}:rg={g:.5f}:rb={l:.5f}:gr={r:.5f}:gg={g + saturation:.5f}:gb={l:.5f}:br={r:.5f}:bg={g:.5f}:bb={l + saturation:.5f}')
    return ['format=rgba', *filters] if filters else []


def old_film_filters(effect, canvas: tuple[int, int]) -> list[str]:
    """Animated distressed-stock filters. Keep this after fps/scale so frame texture has stable output pixels."""
    if effect is None or effect.intensity <= 0:
        return []
    W, H = canvas
    strength = effect.intensity
    grain = max(0.1, 26 * effect.grain * strength)
    filters = [
        # Gently faded warm stock, with temporal luma/chroma grain. c3 keeps source transparency intact.
        f'colorchannelmixer=rr={1 - .03 * strength:.5f}:rg={.035 * strength:.5f}:gg={1 - .045 * strength:.5f}:gb={.02 * strength:.5f}:bb={1 - .13 * strength:.5f}',
        f'noise=c0s={grain:.3f}:c1s={grain:.3f}:c2s={grain:.3f}:c3s=0:allf=t+u',
    ]
    if effect.scratches > 0:
        alpha = .10 + .35 * effect.scratches * strength
        for offset, speed in ((.17, 83), (.53, 47), (.81, 109)):
            filters.append(f"drawbox=x='mod(t*{speed}+iw*{offset},iw)':y=0:w=1:h=ih:color=white@{alpha:.3f}:t=fill")
    if effect.dust > 0:
        alpha = .18 + .42 * effect.dust * strength
        for ox, oy, speed in ((.23, .31, 61), (.67, .72, 89), (.42, .13, 127)):
            filters.append(f"drawbox=x='mod(t*{speed}+iw*{ox},iw)':y='mod(t*{speed * .37:.3f}+ih*{oy},ih)':w=3:h=3:color=black@{alpha:.3f}:t=fill")
    if effect.weave > 0:
        edge_x = max(2, round(W * .008 * effect.weave * strength))
        edge_y = max(2, round(H * .004 * effect.weave * strength))
        filters.extend([
            f"crop={W - edge_x * 2}:{H - edge_y * 2}:x='{edge_x}+sin(t*19)*{edge_x}':y='{edge_y}+sin(t*13)*{edge_y}'",
            f'scale={W}:{H}:flags=bicubic', 'setsar=1',  # Scaling a crop back up would leave non-square pixels, which concat refuses.
        ])
    return filters


def signal_damage_filters(effect, canvas: tuple[int, int]) -> list[str]:
    """Digital glitch or analogue VHS damage, applied to the clip pixels rather than as an overlay."""
    if effect is None or effect.intensity <= 0:
        return []
    W, H = canvas
    amount = effect.intensity
    filters = []
    if effect.rgb_split > 0:
        shift = max(1, round(W * .012 * effect.rgb_split * amount))
        filters.append(f'rgbashift=rh={shift}:bh=-{shift}:edge=smear')
    if effect.jitter > 0:
        edge = max(2, round(W * .025 * effect.jitter * amount))
        rate = 29 if effect.mode == 'glitch' else 13
        filters.extend([f"crop={W - edge * 2}:{H}:x='{edge}+sin(t*{rate})*{edge}':y=0", f'scale={W}:{H}:flags=bicubic', 'setsar=1'])
    if effect.scanlines > 0:
        alpha = effect.scanlines * amount * (.20 if effect.mode == 'vhs' else .11)
        spacing = 3 if effect.mode == 'vhs' else 5
        filters.append(f'drawgrid=w=iw:h={spacing}:t=1:color=black@{alpha:.3f}')
    if effect.noise > 0:
        strength = 30 * effect.noise * amount * (1.25 if effect.mode == 'vhs' else .75)
        filters.append(f'noise=c0s={strength:.3f}:c1s={strength:.3f}:c2s={strength:.3f}:c3s=0:allf=t+u')
    if effect.mode == 'vhs':
        filters.extend(['gblur=sigma=0.35:steps=1', f'eq=saturation={max(.75, 1 - .18 * amount):.3f}'])
    return filters


def lens_surface_filters(effect, canvas: tuple[int, int]) -> list[str]:
    """Procedural soft lens spots; raindrops additionally refract pixels inside each drop."""
    if effect is None or effect.intensity <= 0:
        return []
    W, H = canvas
    cell = max(48, round(min(W, H) / (3.5 + effect.amount * 5)))
    radius = cell * (.13 + effect.amount * .07)
    dx = f'(mod(X+sin(floor(Y/{cell})*12.37)*{cell * .31:.3f},{cell})-{cell / 2:.3f})'
    dy = f'(mod(Y+sin(floor(X/{cell})*7.91)*{cell * .27:.3f},{cell})-{cell / 2:.3f})'
    distance = f'hypot({dx},{dy})'
    inside = f'lt({distance},{radius:.3f})'
    if effect.mode == 'dirt':
        shade = max(.55, 1 - effect.intensity * .34)
        factor = f'if({inside},{shade:.4f},1)'
        return [f"geq=r='r(X,Y)*{factor}':g='g(X,Y)*{factor}':b='b(X,Y)*{factor}':a='alpha(X,Y)'"]
    shift = 11 * effect.refraction * effect.intensity
    sx = f'X+{dx}/max({distance},1)*{shift:.3f}*{inside}'
    sy = f'Y+{dy}/max({distance},1)*{shift:.3f}*{inside}'
    edge = f'between({distance},{radius * (1 - .18 * (1 + effect.softness)):.3f},{radius:.3f})'
    lift = .16 * effect.intensity
    return [f"geq=r='clip(r({sx},{sy})+255*{lift:.4f}*{edge},0,255)':g='clip(g({sx},{sy})+255*{lift:.4f}*{edge},0,255)':b='clip(b({sx},{sy})+255*{lift * 1.2:.4f}*{edge},0,255)':a='alpha(X,Y)'"]


def colour_splash_filters(effect) -> list[str]:
    """Keep pixels near one chroma in colour and desaturate everything else."""
    if effect is None or effect.intensity <= 0:
        return []
    red, green, blue = (int(effect.color[at:at + 2], 16) / 255 for at in (1, 3, 5))
    target_luma = LUMA_RED * red + LUMA_GREEN * green + LUMA_BLUE * blue
    target_cb, target_cr = (blue - target_luma) / 1.8556, (red - target_luma) / 1.5748
    r, g, b = 'r(X,Y)', 'g(X,Y)', 'b(X,Y)'
    luma = f'({LUMA_RED}*{r}+{LUMA_GREEN}*{g}+{LUMA_BLUE}*{b})'
    cb, cr = f'(({b}-{luma})/1.8556/255)', f'(({r}-{luma})/1.5748/255)'
    distance = f'hypot({cb}-{target_cb:.6f},{cr}-{target_cr:.6f})'
    fade = f'({effect.intensity:.6f}*clip(({distance}-{effect.tolerance:.6f})/{effect.softness:.6f},0,1))'
    channel = lambda source: f'({source}*(1-{fade})+{luma}*{fade})'
    return [f"geq=r='{channel(r)}':g='{channel(g)}':b='{channel(b)}':a='alpha(X,Y)'"]


def dreamy_glow_filters(effect) -> list[str]:
    """Gently soften detail and lift warm highlights without washing out the whole shot."""
    if effect is None or effect.intensity <= 0:
        return []
    radius = 3 + round(effect.softness * 8)
    soften = -.25 - effect.intensity * .9
    lift = 1 + effect.intensity * .035
    red = effect.warmth * effect.intensity * .045
    blue = -effect.warmth * effect.intensity * .025
    return [f'unsharp=luma_msize_x={radius | 1}:luma_msize_y={radius | 1}:luma_amount={soften:.4f}',
            f'eq=brightness={lift - 1:.4f}:saturation={1 + effect.intensity * .04:.4f}',
            # Without pl=1: ffmpeg's preserve-lightness turned clipped warm colours (orange, gold) flat grey.
            f'colorbalance=rs={red:.4f}:bs={blue:.4f}']


# Mirror, zoom blur and tilt-shift move or average pixels of the picture itself, so they run before it is padded to the
# frame, where the preview also works: in the clip's own 0..1 coordinates. Branches are tagged with the clip's label so
# several clips can use them in one graph. Kept to fast native filters; only the kaleidoscope works pixel by pixel.
ZOOM_TAPS = 8  # Mirrored in playback.ts.
TILT_SIGMA = .012  # Of the frame's short side, at full blur. Mirrored in playback.ts.


def _hex(colour: str) -> tuple[float, float, float]:
    return tuple(int(colour[at:at + 2], 16) / 255 for at in (1, 3, 5))


def _saturate(amount: float) -> str:
    """Saturation as a colour matrix, which keeps the alpha plane (eq would drop it)."""
    rows = []
    for own, name in enumerate('rgb'):
        rows += [f'{name}{other}={(LUMA_RED, LUMA_GREEN, LUMA_BLUE)[index] * (1 - amount) + (amount if index == own else 0):.6f}' for index, other in enumerate('rgb')]
    return 'colorchannelmixer=' + ':'.join(rows)


def _once(expression: str, frames: int, pix: str = 'gray16') -> str:
    """A still picture worked out on the first frame only, then held for the clip: for masks and maps that never change.
    Holding it for a set number of frames lets the merge that reads it finish with the clip."""
    return f"trim=end_frame=1,format={pix},geq=lum='{expression}',loop=loop={frames}:size=1,setpts=N/FRAME_RATE/TB"


def mirror_filters(effect, tag: str, frames: int) -> list[str]:
    """Left or top halves reflected, all four quarters, or a kaleidoscope of `segments` mirrored wedges."""
    if effect is None:
        return []
    m = f'{tag}_mi'
    if effect.mode != 'kaleido':
        # The left (or top) half, flipped over onto the other half: u becomes .5 - |u - .5|, as in the preview.
        steps = []
        if effect.mode in ('left', 'quad'):
            steps.append(f'split=2[{m}a][{m}b];[{m}b]crop=w=iw/2:h=ih:x=0:y=0,hflip[{m}h];[{m}a][{m}h]overlay=x=W-w:y=0')
        if effect.mode in ('top', 'quad'):
            steps.append(f'split=2[{m}c][{m}d];[{m}d]crop=w=iw:h=ih/2:x=0:y=0,vflip[{m}v];[{m}c][{m}v]overlay=x=0:y=H-h')
        return steps
    wedge = 2 * math.pi / effect.segments
    turn = math.radians(effect.angle)
    dx, dy = '(((X+.5)/W-.5)*W/H)', '((Y+.5)/H-.5)'
    # Angle into the first wedge, folded back on itself so neighbouring wedges are mirror images.
    folded = f'(mod(atan2({dy},{dx})+{turn:.6f}+{8 * math.pi:.6f},{wedge:.6f}))'
    angle = f'(min({folded},{wedge:.6f}-{folded})-{turn:.6f})'
    radius = f'hypot({dx},{dy})'
    x = f'clip((.5+{radius}*cos({angle})*H/W)*W-.5,0,W-1)'
    y = f'clip((.5+{radius}*sin({angle}))*H-.5,0,H-1)'
    return [f'split=3[{m}p][{m}x][{m}y];[{m}x]{_once(x, frames)}[{m}xm];[{m}y]{_once(y, frames)}[{m}ym];[{m}p][{m}xm][{m}ym]remap=fill=black@0']


def zoom_blur_filters(effect, tag: str) -> list[str]:
    """The picture averaged with ZOOM_TAPS copies of itself scaled towards a centre, evenly, like a fast push in."""
    if effect is None or effect.intensity <= 0:
        return []
    cx, cy, reach = effect.center_x, effect.center_y, .22 * effect.intensity
    t = f'{tag}_zb'
    parts = [f"split={ZOOM_TAPS + 1}[{t}r0][{t}f0]" + ''.join(f'[{t}{i}]' for i in range(1, ZOOM_TAPS))]
    for i in range(1, ZOOM_TAPS):
        k = 1 + reach * i / (ZOOM_TAPS - 1)
        # Scaled up about the centre, cut back to the picture's size, and locked to it exactly by scale2ref.
        parts.append(f"[{t}{i}]scale=w='iw*{k:.6f}':h='ih*{k:.6f}':flags=bicubic,crop=w='iw/{k:.6f}':h='ih/{k:.6f}':x='(iw-ow)*{cx:.6f}':y='(ih-oh)*{cy:.6f}'[{t}s{i}]")
        parts.append(f'[{t}s{i}][{t}r{i - 1}]scale2ref=w=iw:h=ih:flags=bicubic[{t}f{i}][{t}r{i}]')
    parts.append(f'[{t}r{ZOOM_TAPS - 1}]nullsink')
    parts.append(''.join(f'[{t}f{i}]' for i in range(ZOOM_TAPS)) + f'mix=inputs={ZOOM_TAPS}')
    return [';'.join(parts)]


def tilt_mask(effect) -> str:
    """0 inside the sharp band, rising smoothly to 1 well outside it: a smoothstep of the distance from focus_y."""
    edge = .5 * effect.band
    t = f'clip((abs((Y+.5)/H-{effect.focus_y})-{edge:.6f})/{.18 + edge:.6f},0,1)'
    return f'({t}*{t}*(3-2*{t}))'


def tilt_shift_filters(effect, canvas: tuple[int, int], tag: str, frames: int) -> list[str]:
    """Sharp across a band, blurred above and below, with brighter colour: a toy-town miniature."""
    if effect is None or (effect.blur <= 0 and effect.saturation <= 0):
        return []
    filters = []
    if effect.blur > 0:
        t = f'{tag}_ts'
        sigma = max(.5, TILT_SIGMA * effect.blur * min(canvas))
        mask = f'255*{tilt_mask(effect)}'
        filters.append(f'split=3[{t}a][{t}b][{t}m];[{t}b]gblur=sigma={sigma:.3f}[{t}blur];'
                       f"[{t}m]{_once(mask, frames, 'gray')},format=gbrap[{t}mask];[{t}a][{t}blur][{t}mask]maskedmerge")
    if effect.saturation > 0:
        filters.append(_saturate(1 + .6 * effect.saturation))
    return filters


def tone_grade_filters(effect, tag: str) -> list[str]:
    """Duotone or split-tone from the picture's brightness, as a brightness copy looked up per channel. Mirrored in playback.ts."""
    if effect is None or effect.intensity <= 0:
        return []
    shadow, highlight = _hex(effect.shadow), _hex(effect.highlight)
    k = effect.intensity
    t = f'clip(val/255+{.5 - effect.balance:.5f},0,1)'
    luma = 'colorchannelmixer=' + ':'.join(f'{row}{col}={weight}' for row in 'rgb' for col, weight in zip('rgb', (LUMA_RED, LUMA_GREEN, LUMA_BLUE)))
    if effect.mode == 'duotone':
        # out = own*(1-k) + k*colour(brightness); the lookup holds the second part.
        table = {c: f'255*{k:.5f}*({s:.5f}+{h - s:.5f}*{t})' for c, s, h in zip('rgb', shadow, highlight)}
        combine = f"A*{1 - k:.5f}+B"
    else:
        # out = own + k*tint(brightness), stored around 128 so it can darken as well as lighten.
        table = {c: f'128+255*{k:.5f}*({(s - .5) * .55:.5f}*(1-{t})*(1-{t})+{(h - .5) * .55:.5f}*{t}*{t})' for c, s, h in zip('rgb', shadow, highlight)}
        combine = 'clip(A+B-128,0,255)'  # blend's expression wraps past 255 rather than clipping, as the preview clips.
    g = f'{tag}_tg'
    lut = 'lutrgb=' + ':'.join(f"{c}='{table[c]}'" for c in 'rgb')
    # gbrap's planes are g, b, r, a: the first three are colour, the fourth is left alone.
    return [f"split=2[{g}o][{g}l];[{g}l]{luma},{lut}[{g}t];[{g}o][{g}t]blend=c0_expr='{combine}':c1_expr='{combine}':c2_expr='{combine}':c3_expr='A'"]


def echo_filter(effect) -> str | None:
    """Frame blending for an echo, at the timeline's rate. The preview's prepared copy uses exactly this filter."""
    if effect is None:
        return None
    if effect.mode == 'smear':
        return f'lagfun=decay={effect.decay:.3f}'
    weights = ' '.join(f'{effect.decay ** i:.4f}' for i in reversed(range(effect.trails)))  # Oldest first, newest strongest.
    # tmix drops the frames' colour tags, which then turned BT.709 video into BT.601 colours (too saturated): put them back.
    return f"tmix=frames={effect.trails}:weights='{weights}',{TAG_BT709}"


def color_filter(facts: MediaFacts) -> str:
    if facts.media_type == 'image':
        return 'format=gbrap'  # Pictures are already RGB, and a logo's transparency must survive.
    if facts.color_space in SD_COLOR_SPACES:
        # scale leaves the old label on the frame, and later steps would convert it a second time.
        return f'{TO_BT709},{TAG_BT709}'
    return HDR_TO_BT709 if facts.is_hdr else TAG_BT709


def source_steps(facts: MediaFacts) -> list[str]:
    """Standard colour and square pixels. A person mask is applied right after these, at the source's own size."""
    return [color_filter(facts), 'scale=trunc(iw*sar/2)*2:ih', 'setsar=1']


def crop_filters(crop) -> list[str]:
    """A clip's crop: outside the kept part of the fitted picture is see-through, in whole pixels as the GPU engine
    (cropKernel) and the preview (pick in playback.ts) draw it."""
    if crop is None or (crop.x0, crop.y0, crop.x1, crop.y1) == (0, 0, 1, 1):
        return []
    inside = f"gte(X,floor(W*{crop.x0}+0.5))*lt(X,floor(W*{crop.x1}+0.5))*gte(Y,floor(H*{crop.y0}+0.5))*lt(Y,floor(H*{crop.y1}+0.5))"
    return [f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*{inside}'"]


def clip_chain(clip: Clip, facts: MediaFacts, canvas: tuple[int, int], fps: int, frames: int, held_head: int = 0, timing: str | None = None, sourced: bool = False, tag: str = 'clip') -> str:
    """Bring any source to one size, rate and color, and exactly `frames` long. held_head repeats the first frame. `sourced` skips source_steps, already done."""
    W, H = canvas
    steps = [*([] if sourced else source_steps(facts)), *(chroma_filters(clip.chroma, facts.media_type == 'image') if clip.chroma else []), *adjust_filters(clip.adjust), *picture_filters(clip.adjust, clip.look), *wheel_filters(clip.wheels)]
    if timing:
        steps.append(f"setpts='{timing}'")
    elif clip.speed != 1:
        steps.append(f'setpts=PTS/{clip.speed}')
    echo = echo_filter(clip.echo)
    steps += [f'fps={fps}', *([echo] if echo else []), *([f'scale=w=max(2\\,round(iw*{clip.stretch:.6f}/2)*2):h=ih:flags=bicubic'] if clip.stretch != 1 else []), f'scale={W}:{H}:force_original_aspect_ratio=decrease:flags=bicubic', 'format=gbrap', *crop_filters(clip.crop),
              *mirror_filters(clip.mirror, tag, frames + 2), *zoom_blur_filters(clip.zoom_blur, tag), *tilt_shift_filters(clip.tilt_shift, canvas, tag, frames + 2),
              f'pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black@0', 'setsar=1', *old_film_filters(clip.old_film, canvas), *signal_damage_filters(clip.signal_damage, canvas), *lens_surface_filters(clip.lens_surface, canvas), *colour_splash_filters(clip.colour_splash), *dreamy_glow_filters(clip.dreamy_glow), *tone_grade_filters(clip.tone_grade, tag)]
    if held_head:
        steps.append(f'tpad=start={held_head}:start_mode=clone')
    # Short or variable sources are held on their last frame, so later layers never slip.
    steps += ['tpad=stop=-1:stop_mode=clone', f'trim=end_frame={frames}', 'setpts=PTS-STARTPTS', 'settb=AVTB']
    return ','.join(steps)


def shared_fit(enter: Animation | None, exit_: Animation | None, length: float) -> tuple[float, float]:
    """Overlong animations share the item's length, like fades."""
    first, last = enter.duration if enter else 0, exit_.duration if exit_ else 0
    excess = max(1, (first + last) / length)
    return first / excess, last / excess


def supersample(transform: Transform, enter: Animation | None, exit_: Animation | None, facts: MediaFacts | None, fmt: Format) -> float:
    """Work at the largest size the item reaches, within its source: sharp when zoomed in, cheap when small."""
    if facts is None or not facts.width or not facts.height:
        return 1
    keys = transform.keyframes.get('scale', [])
    largest = max([transform.scale, *(key.v for key in keys)])
    if any(item and item.preset == 'pop' for item in (enter, exit_)):
        largest *= 1.11  # The overshoot.
    if largest < 1:
        return max(largest, MIN_WORK_SCALE)  # A small overlay needs no full-size frames to turn and scale.
    detail = max(facts.width, facts.height) / min(fmt.width, fmt.height)
    return max(1, min(largest, detail, MAX_SUPERSAMPLE))


def atempo_chain(speed: float) -> list[str]:
    steps = []
    while speed > MAX_ATEMPO_STEP:
        steps.append(f'atempo={MAX_ATEMPO_STEP}')
        speed /= MAX_ATEMPO_STEP
    while speed < MIN_ATEMPO_STEP:
        steps.append(f'atempo={MIN_ATEMPO_STEP}')
        speed /= MIN_ATEMPO_STEP
    return [*steps, f'atempo={speed}'] if speed != 1 else steps


DIP_GAIN, DIP_RAMP = 0.5, 0.08  # Lower music here: half level (-6 dB), eased over 80 ms each way. As audio.ts.


def sound_steps(item: Clip | Sound, layer_volume: float = 1) -> list[str]:
    """Fades are in timeline seconds, so they follow the speed change. Overlong fades share the item's length."""
    length = item.length
    excess = max(1, (item.fade_in + item.fade_out) / length)
    fade_in, fade_out = item.fade_in / excess, item.fade_out / excess
    steps = [AUDIO_FORMAT, *atempo_chain(item.speed), f'volume={item.volume * layer_volume:.4f}']
    from app.services.audio_presets import preset_filters
    if isinstance(item, Sound) and item.music_dips:
        # Same source-time regions, depth and ramps as passageGain in audio.ts. Applied before atempo, so t is the
        # source trim's own time; fades, presets and ducking still compose. Each dip eases down and back up over
        # DIP_RAMP, so the level never jumps (a step clicks and sounds like a cut).
        bands = [f'clip(min((t-{dip.start - item.in_:.6f})/{DIP_RAMP},({dip.end - item.in_:.6f}-t)/{DIP_RAMP}),0,1)'
                 for dip in item.music_dips if dip.start < item.out and dip.end > item.in_]
        if bands:
            deepest = bands[0]
            for band in bands[1:]:
                deepest = f'max({deepest},{band})'
            steps.insert(1, f"volume='1-{1 - DIP_GAIN}*{deepest}':eval=frame")
    steps += preset_filters(item.audio_presets)  # One-click EQ and evening out, after the level, as the preview.
    if fade_in:
        steps.append(f'afade=t=in:st=0:d={fade_in}')
    if fade_out:
        steps.append(f'afade=t=out:st={length - fade_out}:d={fade_out}')
    # The sound of a trimmed video file loses its times after adelay, and apad then puts it at the start of the film unless
    # something else is heard earlier: counting its samples gives the times back.
    return [*steps, f'adelay={round(item.start * 1000)}:all=1', 'asetpts=N/SR/TB']


TAMIL_FONT = 'Noto Sans Tamil'
SUBTITLE_SHARE = 0.55  # A subtitle's size when none is set, as a share of the title's.


def ass_colour(hex_colour: str, alpha: int = 0) -> str:
    red, green, blue = (hex_colour.lstrip('#')[index:index + 2] for index in (0, 2, 4))
    return f'&H{alpha:02X}{blue}{green}{red}'


def ass_text(text: str) -> str:
    """Typed text stays text, never an ASS override."""
    return text.replace('\\', '＼').replace('{', '｛').replace('}', '｝').replace('\r', '').replace('\n', r'\N')


def script_runs(text: str) -> list[str]:
    """The text cut where it changes between Tamil and anything else, so each part gets its own font. Spaces stay with the part before."""
    runs: list[str] = []
    kind = None
    for char in text:
        tamil = 0x0B80 <= ord(char) <= 0x0BFF
        if char.isspace() or (runs and tamil == kind):
            if runs:
                runs[-1] += char
            else:
                runs.append(char)
            continue
        runs.append(char)
        kind = tamil
    return runs or [text]


def letter_clusters(text: str) -> list[str]:
    """The text as letters a reader sees: a Tamil consonant with its vowel sign or pulli stays one letter (கொ, ங்),
    as do marks and joiners with what they follow. Spaces are their own pieces."""
    import unicodedata
    out: list[str] = []
    for char in text:
        joins = out and not out[-1].isspace() and (unicodedata.category(char).startswith('M') or char in '\u200c\u200d' or out[-1][-1] in '\u200c\u200d')
        if joins:
            out[-1] += char
        else:
            out.append(char)
    return out


def write_title(path: Path, item: Text, fmt: Format, plain: bool = False, letter_ids: list[int] | None = None, letter_group: Callable[[int], int] = lambda number: number,
                lit: int | None = None, narrower: int = 0) -> None:
    """A template title: title and subtitle in one block, each line in its script's font, aligned and boxed as chosen.
    Uses write_lyrics' sizes and borders, so a template's title line matches a plain title of the same size.
    Plain: the letters alone, no outline, shadow or box, for a design that draws its own bar behind them.
    letter_ids: drawn plain with each letter in its own colour, red = 3 × its number (title_letters.py); filled with the
    number given to each letter in reading order; letter_group turns that into the number drawn (neighbours share one
    when a title has more letters than can move apart). narrower: pixels taken off each side, to wrap where another drawing does."""
    width, height = fmt.width, fmt.height
    unit = width / 720
    smallest = 8  # Credit lines can be small; the editor's own size slider still starts at 20.
    title_size = max(smallest, item.size) * unit
    sub_size = (item.subtitle_size or round(max(smallest, item.size) * SUBTITLE_SHARE)) * unit
    border_style, outline, shadow, outline_colour, back_colour = {
        'outline': (1, 2 * unit, 1 * unit, '&H00101010', '&H80000000'),
        'shadow': (1, 3 * unit, 2 * unit, '&H00000000', '&H40000000'),
        'band': (3, 12 * unit, 0, '&H70000000', '&H70000000'),
        'plain': (1, 0, 0, '&H00000000', '&H00000000'),
    }[item.style]
    if item.style == 'band' and item.band_color:
        outline_colour = back_colour = ass_colour(item.band_color, 0x20)
    blur = rf'\blur{3 * unit}' if item.style == 'shadow' and not plain else ''
    if item.layout in FILM_LAYOUTS and item.style == 'shadow':
        # Thin letters: a wide soft darkness behind them, not a dark edge round each.
        outline, shadow, outline_colour, blur = 3.2 * unit, 0, '&H30000000', rf'\blur{5 * unit}'
    if plain:
        border_style, outline, shadow = 1, 0, 0
    row = {'top': 7, 'center': 4, 'bottom': 1}[item.position]
    alignment = row + {'left': 0, 'center': 1, 'right': 2}[item.align]
    margin, side = round(height * 0.08), max(0, round(width * 0.055) + narrower)

    bar, inset = '', 0  # A corner credit's bar, and where its words start.
    chosen: dict[str, str | None] = {'family': None}  # A credit line's own family (credits layout).

    def font_for(run: str) -> tuple[str, float]:
        # The chosen fonts replace the bundled one for their script; other scripts keep theirs.
        family, scale = lyric_font_for(run)
        if item.layout in FILM_LAYOUTS and family == DEFAULT_LYRIC_FONT[0]:
            scale *= FILM_LATIN
        if chosen['family']:
            return chosen['family'], scale
        if family == TAMIL_FONT:
            return item.tamil_font or family, scale
        if family == DEFAULT_LYRIC_FONT[0] and item.font:
            return item.font, scale
        return family, scale

    if letter_ids is not None:
        plain, blur = True, ''
        border_style, outline, shadow = 1, 0, 0

    def line(text: str, size: float, colour: str, spacing: int = 0, lit_words: int | None = None) -> str:
        # Every line sets its own spacing and colour: override tags carry on past a line break.
        head = rf'{{\1c{ass_colour(colour)}\fsp{spacing * unit}{blur}}}'
        if lit_words is not None and letter_ids is None:
            # Karaoke: the words sung so far (up to and including `lit_words`) in the highlight colour.
            # Each word keeps the spaces after it, as script_runs does without karaoke: a lone space would take the
            # other script's font and size, widen the line and wrap it differently from the title without karaoke.
            leading = re.match(r'\s*', text).group()
            body, number = (line(leading, size, colour, spacing)[len(head):] if leading else ''), -1
            lit_words, glow = glow_picture(item, lit_words)
            for part in re.findall(r'\S+\s*', text):
                number += 1
                body += rf'{{\1c{ass_colour(item.karaoke.color if number <= lit_words else colour)}}}'
                if glow >= 0 and number == lit_words and item.style != 'band':
                    # The sung word glows in its own colour, wider and softer as the song gets louder.
                    body += rf'{{\3c{ass_colour(item.karaoke.color)}\3a&H{0x50 - 0x20 * glow:02X}&\bord{(3 + 3 * glow) * unit}\blur{(4 + 4 * glow) * unit}}}'
                    body += line(part, size, colour, spacing)[len(head):]
                    body += rf'{{\3c&H{outline_colour[-6:]}&\3a&H{outline_colour[2:4]}&\bord{outline}{blur or chr(92) + "blur0"}}}'  # Back to the title's own edge.
                    continue
                body += line(part, size, colour, spacing)[len(head):]
            return head + body
        pieces = []
        for run in script_runs(text):
            family, scale = font_for(run)
            if letter_ids is None:
                # Letter spacing pulls Tamil vowel signs off their letters, so Tamil keeps its natural spacing.
                tamil = any('\u0b80' <= character <= '\u0bff' for character in run)
                gap = rf'\fsp{0 if tamil else spacing * unit}' if spacing else ''
                pieces.append(rf'{{\fn{family}\fs{size * scale}{gap}}}{ass_text(run)}')
                continue
            body = ''
            for cluster in letter_clusters(run):
                if not cluster.isspace():
                    letter_ids.append(len(letter_ids) + 1)
                    body += rf'{{\1c&H0000{3 * letter_group(len(letter_ids)):02X}&}}'  # Spaced out: edge blending can't reach a neighbour's number.
                body += ass_text(cluster)
            pieces.append(rf'{{\fn{family}\fs{size * scale}}}{body}')
        return head + ''.join(pieces)

    if item.layout == 'credits' and letter_ids is None:
        lines = credit_lines(item, title_size, line, chosen)
    elif item.layout in FILM_LAYOUTS and letter_ids is None:
        lines = film_lines(item, title_size, line, chosen)
        if item.layout == 'corner' and item.align == 'left':
            # A thin bar in the name's colour stands beside the block, exactly as tall: libass makes each line as tall
            # as its largest font size.
            tall = 0.0
            for part, words in film_parts(item.text, 'corner'):
                share = FILM_LAYOUTS['corner'][part][0]
                tall += max(title_size * share * font_for(run)[1] for run in script_runs(words or '\u00a0'))
            top = {'top': margin, 'center': (height - tall) / 2, 'bottom': height - margin - tall}[item.position]
            wide = max(2, 1.2 * unit)
            bar = (rf'Dialogue: 0,{ass_timestamp(0)},{ass_timestamp(1)},Title,,0,0,0,,{{\an7\pos({side},{top:.1f})\bord0\shad0\blur0\1c{ass_colour(item.color)}\p1}}'
                   rf'm 0 0 l {wide:.1f} 0 {wide:.1f} {tall:.1f} 0 {tall:.1f}' + '\n')
            inset = round(side + 9 * unit)
    else:
        lines = [line(item.text, title_size, item.color, item.spacing, lit if item.karaoke else None)]
    if item.subtitle and not item.layout:
        sub = line(item.subtitle, sub_size, item.subtitle_color or item.color, item.subtitle_spacing)
        lines = [sub, *lines] if item.subtitle_above else [*lines, sub]
    family = DEFAULT_LYRIC_FONT[0]
    from app.services import ass_masks
    path.write_text(f"""[Script Info]
; {ass_masks.LINE_SPACING} {item.line_spacing / 100 * title_size:.2f}
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,{family},{title_size},{ass_colour(item.color)},{ass_colour(item.color)},{outline_colour},{back_colour},-1,0,0,0,100,100,0,0,{border_style},{outline},{shadow},{alignment},{side},{side},{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,{ass_timestamp(0)},{ass_timestamp(1)},Title,,{inset},0,0,,{r'\N'.join(lines)}
{bar}""", encoding='utf-8')


GLOW_LEVELS, GLOW_RATE = 3, 10  # Sung-word glow: how many strengths, and how often the song's loudness picks one. As karaoke.ts.


def karaoke_states(item: Text) -> list[tuple[float, float, int | None]]:
    """(start, end, picture) through a karaoke title, in its own seconds: none lit before the first word.
    The picture is the last word lit; with a glow it is word × GLOW_LEVELS + the glow's strength then (glow_picture).
    Matches karaokeLit in karaoke.ts."""
    times = [min(max(0.0, at), item.length) for at in item.karaoke.words]
    edges = [0.0, *times, item.length]
    states = [(edges[0], edges[1], None)] + [(edges[n + 1], edges[n + 2], n) for n in range(len(times))]
    states = [state for state in states if state[1] - state[0] > 1e-6]
    if not item.karaoke.glow:
        return states
    levels = item.karaoke.levels
    out: list[tuple[float, float, int | None]] = []
    for start, end, lit in states:
        if lit is None:
            out.append((start, end, None))
            continue
        cuts = sorted({start, end, *(k / GLOW_RATE for k in range(math.ceil(start * GLOW_RATE), math.ceil(end * GLOW_RATE)) if start < k / GLOW_RATE < end)})
        for a, b in zip(cuts, cuts[1:]):
            level = levels[min(len(levels) - 1, int(a * GLOW_RATE + 1e-9))] if levels else GLOW_LEVELS - 1
            picture = lit * GLOW_LEVELS + level
            if out and out[-1][2] == picture and abs(out[-1][1] - a) < 1e-9:
                out[-1] = (out[-1][0], b, picture)
            else:
                out.append((a, b, picture))
    return out


def glow_picture(item: Text, picture: int | None) -> tuple[int | None, int]:
    """A karaoke picture number as (last word lit, glow strength)."""
    if picture is None or not (item.karaoke and item.karaoke.glow):
        return picture, -1
    return picture // GLOW_LEVELS, picture % GLOW_LEVELS


# A credit block in one title (layout 'credits'): each line's part is read from the line itself, so a person only types
# the credits in order. (share of the title's size, family, softness: 0 solid .. 255 clear)
CREDIT_PARTS = {'title': (1.0, None, 0x00), 'english': (0.3, 'Catamaran', 0x50), 'label': (0.25, 'Pavanam', 0x60), 'name': (0.46, 'Catamaran', 0x00),
                'small': (0.24, 'Pavanam', 0x50), 'gap': (0.22, None, 0xFF)}


def credit_part(row: str, number: int, before: str) -> str:
    text = row.strip()
    if number == 0:
        return 'title'
    if not text:
        return 'gap'
    if text.startswith('℗'):
        return 'small'
    if '·' in text:
        return 'label'
    if text.isascii() and before in ('title', 'name'):
        return 'english'  # A song's or a person's English name, under the Tamil.
    return 'name'


def credit_lines(item: Text, title_size: float, line, chosen: dict) -> list[str]:
    lines, before = [], 'title'
    colour = item.subtitle_color or item.color
    for number, row in enumerate(item.text.split('\n')):
        part = credit_part(row, number, before)
        share, family, soft = CREDIT_PARTS[part]
        chosen['family'] = family
        text = row.strip() or '\u00a0'
        drawn = line(text, title_size * share, item.color if part == 'title' else colour, item.spacing if part == 'title' else 0)
        chosen['family'] = None
        lines.append(rf'{{\1a&H{soft:02X}&}}' + drawn)
        before = part if part != 'gap' else before
    return lines


# Credits as films and music videos set them (layouts 'film' and 'corner'). One light family for both scripts, with
# English letters drawn a little smaller so they stand as tall as the Tamil beside them; only the film's own name is in
# another face and colour. The first line on its own is that name; after it, credits are set apart by blank lines: the
# role, then the names. 'corner' is the small block of a music video: the song, then its people, no roles.
# (share of the title's size, softness 0 solid .. 255 clear, letter spacing at size 720 wide)
FILM_FAMILY, FILM_LATIN = 'Pavanam', 0.8
FILM_LAYOUTS = {
    'film': {'title': (1.0, 0x00, 0), 'label': (0.42, 0x00, 7), 'name': (0.62, 0x00, 0), 'small': (0.33, 0x20, 1), 'gap': (0.62, 0xFF, 0), 'air': (0.12, 0xFF, 0)},
    'corner': {'title': (1.0, 0x00, 0), 'name': (0.66, 0x10, 0), 'small': (0.5, 0x40, 1), 'gap': (0.3, 0xFF, 0), 'air': (0.16, 0xFF, 0)},
}


def film_parts(text: str, layout: str) -> list[tuple[str, str]]:
    """(part, words) for every line of a film credit block, with the air between them."""
    blocks = [[row.strip() for row in block.split('\n') if row.strip()] for block in re.split(r'\n[ \t]*\n', text.strip())]
    out: list[tuple[str, str]] = []
    for number, block in enumerate(block for block in blocks if block):
        if number:
            out.append(('gap', ''))
        for at, row in enumerate(block):
            if row[0] in '℗©@':
                part = 'small'
            elif number == 0 and at == 0 and (layout == 'corner' or len(block) == 1):
                part = 'title'
            else:
                part = 'label' if layout == 'film' and at == 0 and len(block) > 1 else 'name'
            if at:
                out.append(('air', ''))
            out.append((part, row))
    return out


BOTH_SPACING = 4  # Letter spacing of a label's English beside its Tamil: seven, as English alone has, would dwarf the Tamil.


def film_lines(item: Text, title_size: float, line, chosen: dict) -> list[str]:
    def spaced(words: str, size: float, colour: str, spacing: float) -> str:
        # The last letter takes no space after it, or a spaced-out line sits off the middle.
        return line(words[:-1], size, colour, spacing) + line(words[-1], size, colour) if spacing and words.isascii() else line(words, size, colour, spacing)

    lines = []
    for part, words in film_parts(item.text, item.layout):
        share, soft, spacing = FILM_LAYOUTS[item.layout][part]
        chosen['family'] = None if part == 'title' else FILM_FAMILY
        colour = item.color if part == 'title' else item.subtitle_color or item.color
        words, size = words.upper() if part == 'label' else words or '\u00a0', title_size * share
        both = [half.strip() for half in words.split('|')]
        if len(both) == 2 and all(both):
            # One thing said in two languages ("பாடல் | Lyrics"): a faint bar with the same room on both its sides,
            # however the spaces round it were typed.
            apart = item.spacing if part == 'title' else BOTH_SPACING if spacing else 0
            room = line('\u00a0', size, colour, BOTH_SPACING)
            drawn = (spaced(both[0], size, colour, apart) + room + r'{\1a&H78&}' + line('|', size, colour) + rf'{{\1a&H{soft:02X}&}}' + room
                     + spaced(both[1], size, colour, apart))
        else:
            drawn = spaced(words, size, colour, spacing)
        lines.append(rf'{{\1a&H{soft:02X}&}}' + drawn)
        chosen['family'] = None
    return lines


def caption_states(item: Caption, highlight: bool) -> list[tuple[float, float, int | None]]:
    """Each moment a caption looks different: (start, end, lit word), in its own seconds. Matches captionStates in model.ts."""
    if not highlight:
        return [(0.0, item.length, None)]
    times = [0.0, *(word.s for word in item.words[1:]), item.length]
    return [(times[number], times[number + 1], number) for number in range(len(item.words)) if times[number + 1] > times[number]]


def caption_edit(layer: CaptionLayer, cues: list[dict]) -> VideoEditRequest:
    # A caption can hold 30 words, past the 500 characters a typed lyric line may have: the lines are checked with a
    # stand-in text and then given their own (already checked as caption words).
    edit = VideoEditRequest(canvas='original', lyric_style=layer.style, lyric_size=layer.size, lyric_position=layer.position, lyric_color=layer.color,
                            lyrics=[{**cue, 'text': cue['text'][:500]} for cue in cues])
    return edit.model_copy(update={'lyrics': [line.model_copy(update={'text': cue['text']}) for line, cue in zip(edit.lyrics, cues)]})


GOLD = [(0, (122, 86, 18)), (0.38, (247, 224, 138)), (0.5, (201, 149, 43)), (0.62, (255, 238, 170)), (1, (140, 98, 22))]


def _ramp(stops, shares: np.ndarray) -> np.ndarray:
    return np.stack([np.interp(shares, [at for at, _ in stops], [colour[c] for _, colour in stops]) for c in range(3)], axis=-1)


def text_fill(fill, body: np.ndarray) -> np.ndarray:
    """The fill's colours over the frame, stretched across the letters' own box (`body`: how much each pixel is letter)."""
    height, width = body.shape
    rows, cols = np.nonzero(body > 0.5)
    top, bottom = (rows.min(), rows.max()) if rows.size else (0, height - 1)
    left, right = (cols.min(), cols.max()) if cols.size else (0, width - 1)
    ys = np.clip((np.arange(height) - top) / max(1, bottom - top), 0, 1)[:, None] * np.ones((1, width))
    if fill.kind == 'gold':
        return _ramp(GOLD, ys)
    if fill.kind == 'gradient':
        first, second = (fill.colours + ['#ffffff', '#ffffff'])[:2]
        a, b = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], np.float32) for c in (first, second))
        xs = np.clip((np.arange(width) - left) / max(1, right - left), 0, 1)[None, :] * np.ones((height, 1))
        share = np.clip(0.65 * ys + 0.35 * xs, 0, 1)[..., None]  # Mostly top to bottom, leaning to the right.
        return a * (1 - share) + b * share
    from PIL import Image, ImageOps
    from app.services.media_service import get_media
    try:
        row = get_media(fill.media_id) if fill.media_id is not None else None
    except Exception:
        row = None
    if row is None or row['media_type'] != 'image':
        return np.full((height, width, 3), 255, np.float32)
    box = (max(1, right - left + 1), max(1, bottom - top + 1))
    with Image.open(row['absolute_path']) as picture:
        fitted = np.asarray(ImageOps.fit(ImageOps.exif_transpose(picture).convert('RGB'), box, Image.LANCZOS), np.float32)
    canvas = np.full((height, width, 3), 255, np.float32)
    canvas[top:top + box[1], left:left + box[0]] = fitted
    return canvas


def render_text_image(item: Text, fmt: Format, target: Path, layer: CaptionLayer | None = None, lit: int | None = None, graphic_progress: float = 1) -> None:
    """`lit`: for a caption, its highlighted word; for a karaoke title, the last word sung so far."""
    """Text goes through libass once, so preview and export share the same letters. With `layer`, `item` is a caption in that layer's look."""
    if layer is None and not item.graphic and item.knockout:
        # Video inside the words: a card in the knockout colour with the letters cut out, so whatever is under the
        # title shows through them. One picture, so the preview, the GPU and FFmpeg all show the same holes.
        render_text_image(item.model_copy(update={'knockout': None}), fmt, target, lit=lit, graphic_progress=graphic_progress)
        from PIL import Image
        with Image.open(target) as letters:
            hole = np.asarray(letters.convert('RGBA'))[..., 3]
        card = np.empty((*hole.shape, 4), np.uint8)
        card[..., :3] = [int(item.knockout[i:i + 2], 16) for i in (1, 3, 5)]
        card[..., 3] = 255 - hole
        if item.knockout_wash:
            # Soft: the clip shows around the letters through a wash of the colour, and a thin border rings each letter.
            import cv2
            width = max(2, round(min(fmt.width, fmt.height) / 300))
            ring = np.clip(cv2.dilate(hole, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * width + 1, 2 * width + 1))).astype(np.int32) - hole, 0, 255)
            card[..., 3] = np.maximum(((255 - hole) * item.knockout_wash).astype(np.uint8), ring.astype(np.uint8))
        Image.fromarray(card, 'RGBA').save(target)
        return
    if layer is None and not item.graphic and item.fill and not item.karaoke:
        # The letters drawn white, then their white body (not the outline or shadow) refilled with the fill.
        render_text_image(item.model_copy(update={'fill': None, 'color': '#ffffff', 'subtitle_color': '#ffffff' if item.subtitle_color else None}), fmt, target, graphic_progress=graphic_progress)
        from PIL import Image
        with Image.open(target) as drawn:
            pixels = np.asarray(drawn.convert('RGBA')).astype(np.float32)
        body = np.clip((pixels[..., :3].min(axis=2) - 40) / 215, 0, 1) * (pixels[..., 3] > 0)  # Dark outline and shadow stay as they are.
        pixels[..., :3] += body[..., None] * (text_fill(item.fill, body) - 255)
        Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8), 'RGBA').save(target)
        return
    if layer is not None and layer.shared_images:
        from app.services.shared_captions import render_image
        render_image(item,fmt,target,layer,lit)
        return
    if layer is None and item.graphic:
        from app.services.explainer_graphics import render
        render(item, fmt, target, graphic_progress)
        return
    if layer is not None:
        edit, marks = caption_edit(layer, [{'start': 0, 'end': 1, 'text': item.text}]), [lit]
    else:
        edit, marks = VideoEditRequest(canvas='original', lyric_style='shadow' if item.style == 'plain' else item.style, lyric_size=max(20, item.size), lyric_position=item.position,
                                       lyric_color=item.color, lyrics=[{'start': 0, 'end': 1, 'text': item.text}]), None
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        if layer is None and item.design:
            from app.services.title_design import render_design
            render_design(item, fmt, target)
            return
        if layer is None and item.designed:
            write_title(folder / 'lyrics.ass', item, fmt, lit=lit)
        else:
            write_lyrics(folder / 'lyrics.ass', edit, Path('/dev/null'), size=(fmt.width, fmt.height), marks=marks, mark_color=layer.highlight if layer else None)
        (folder / 'fonts').symlink_to(fonts_dir())
        if layer is not None:
            # A caption band is half-clear, and libass's alpha=1 output blends a half-clear box wrongly. Drawn on black
            # and on white as the export draws it over a picture, the difference gives each pixel's exact cover.
            from app.services import ass_masks
            if ass_masks.available():
                from PIL import Image
                found = ass_masks.masks((folder / 'lyrics.ass').read_text(), fonts_dir(), (fmt.width, fmt.height))
                Image.fromarray(ass_masks.cover(found, (fmt.width, fmt.height)), 'RGBA').save(target)
                return
            drawn = []
            for ground in ('black', 'white'):
                done = subprocess.run([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', f'color=c={ground}:s={fmt.width}x{fmt.height}:r=30:d=0.5,format=rgb24',
                                       '-vf', 'ass=filename=lyrics.ass:shaping=complex:fontsdir=fonts', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                      cwd=folder, capture_output=True)
                if done.returncode:
                    logger.error('Caption render failed: %s', done.stderr[-800:].decode(errors='replace'))
                    raise RuntimeError('Could not render the captions on this timeline.')
                drawn.append(np.frombuffer(done.stdout, np.uint8).reshape(fmt.height, fmt.width, 3).astype(np.float32))
            on_black, on_white = drawn
            alpha = np.clip(255 - (on_white - on_black).mean(axis=2), 0, 255)
            colour = np.clip(on_black * 255 / np.maximum(alpha, 1)[..., None], 0, 255)
            from PIL import Image
            Image.fromarray(np.dstack([colour, alpha]).round().astype(np.uint8), 'RGBA').save(target)
            return
        from app.services import ass_masks
        if ass_masks.available():
            # libass inside Kanaa, laid exactly as ffmpeg's ass filter lays it (ass_masks.compose): the same picture.
            from PIL import Image
            found = ass_masks.masks((folder / 'lyrics.ass').read_text(), fonts_dir(), (fmt.width, fmt.height))
            Image.fromarray(ass_masks.compose(found, (fmt.width, fmt.height)), 'RGBA').save(target)
            return
        result = subprocess.run([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=black@0:s={fmt.width}x{fmt.height}:r=30:d=0.5,format=rgba',
                                 '-vf', 'ass=filename=lyrics.ass:shaping=complex:fontsdir=fonts:alpha=1', '-frames:v', '1', '-update', '1', str(target)],
                                cwd=folder, capture_output=True, text=True)
    if result.returncode:
        logger.error('Text render failed: %s', result.stderr[-800:])
        raise RuntimeError('Could not render the text on this timeline.')


def title_masks(item: Text, fmt: Format, lit: int | None = None):
    """A title's letters as libass draws them (ass_masks.masks), for the GPU engine to colour and lay, with
    title_finish saying how a knockout card or a fill is made from them; None for titles drawn another way (graphics,
    designs) or without libass here."""
    from app.services import ass_masks
    if item.graphic or item.design or not ass_masks.available():
        return None
    if item.knockout:
        # The card is cut by the letters' cover alone (title_finish), as render_text_image cuts it.
        return title_masks(item.model_copy(update={'knockout': None, 'fill': None}), fmt, lit)
    if item.fill and not item.karaoke:
        # White letters; the engine refills their body (title_finish), as render_text_image does.
        return title_masks(item.model_copy(update={'fill': None, 'color': '#ffffff', 'subtitle_color': '#ffffff' if item.subtitle_color else None}), fmt, lit)
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'lyrics.ass'
        if item.designed:
            write_title(script, item, fmt, lit=lit)
        else:
            edit = VideoEditRequest(canvas='original', lyric_style='shadow' if item.style == 'plain' else item.style, lyric_size=max(20, item.size),
                                    lyric_position=item.position, lyric_color=item.color, lyrics=[{'start': 0, 'end': 1, 'text': item.text}])
            write_lyrics(script, edit, Path('/dev/null'), size=(fmt.width, fmt.height), marks=None, mark_color=None)
        return ass_masks.masks(script.read_text(), fonts_dir(), (fmt.width, fmt.height))


def title_finish(item: Text, letters, fmt: Format) -> dict | None:
    """What the GPU engine does to a title's laid masks (title_masks) as render_text_image does to its picture: a
    knockout card in its colour with the letters cut out (a wash and thin ring when soft), or the letters' white body
    refilled with gold, a gradient or a picture across the letters' box."""
    if item.graphic or item.design:
        return None
    if item.knockout:
        return {'knockout': {'colour': [int(item.knockout[i:i + 2], 16) for i in (1, 3, 5)], 'wash': item.knockout_wash or 0,
                             'ring': max(2, round(min(fmt.width, fmt.height) / 300))}}
    if not (item.fill and not item.karaoke):
        return None
    from app.services import ass_masks
    box = ass_masks.letters_box(letters) or (0, 0, fmt.width - 1, fmt.height - 1)
    fill = {'kind': item.fill.kind, 'box': list(box), 'colours': [], 'picture': ''}
    if item.fill.kind == 'gradient':
        fill['colours'] = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (item.fill.colours + ['#ffffff', '#ffffff'])[:2]]
    elif item.fill.kind == 'picture':
        from app.services.media_service import get_media
        try:
            row = get_media(item.fill.media_id) if item.fill.media_id is not None else None
        except Exception:
            row = None
        if row is None or row['media_type'] != 'image':
            return None  # text_fill leaves the letters white.
        fill['picture'] = str(row['absolute_path'])
    return {'fill': fill}


def caption_masks(item: Text, fmt: Format, layer: CaptionLayer, lit: int | None = None):
    """A caption's letters and band as libass draws them in its layer's look (`lit`: the highlighted word), for the GPU
    engine to lay over black and white as render_text_image does (ass_masks.cover); None for captions drawn another way
    (shared pictures) or without libass here."""
    from app.services import ass_masks
    if layer.shared_images or not ass_masks.available():
        return None
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'lyrics.ass'
        write_lyrics(script, caption_edit(layer, [{'start': 0, 'end': 1, 'text': item.text}]), Path('/dev/null'), size=(fmt.width, fmt.height), marks=[lit], mark_color=layer.highlight)
        return ass_masks.masks(script.read_text(), fonts_dir(), (fmt.width, fmt.height))


def scene_track_source(facts: MediaFacts) -> Path:
    """What the scene tracker reads: the clip's proxy (upright, standard colour, quick), or the original. The preview's
    request uses the same, so both find the same track file."""
    from app.services.asset_service import content_key, folder_for, manifest_for
    key = content_key(facts.path)
    return folder_for(key) / 'proxy.mp4' if manifest_for(key) else facts.path


def pin_for(timeline: Timeline, media: Callable[[int], MediaFacts], fmt, text):
    """For a title locked to the scene: timeline seconds to the matrix taking the pin moment's frame to that one.
    The scene track is made here if the preview has not made it already (the same file either way). Both exports
    (ffmpeg and the GPU engine) follow the camera with it."""
    if not text.pin:
        return None
    found = title3d.pinned(timeline, text)
    if found is None:
        return None
    clip, start, end, at = found
    facts = media(clip.media_id)
    if facts.media_type != 'video':
        return None
    from app.services import cutout_service, scene_track_service
    person_mask = cutout_service.files(facts.path)[cutout_service.MASK]
    track = scene_track_service.ensure(scene_track_source(facts), (facts.width or 1920, facts.height or 1080), start, end, at,
                                       person_mask=person_mask if person_mask.is_file() else None, **title3d.pin_track_options(timeline, text))
    return lambda seconds: title3d.scene_matrix(track, clip, facts, fmt, seconds, text.pin.at)


class Builder:
    def __init__(self, timeline: Timeline, media: Callable[[int], MediaFacts], audio_asset: Callable[[str], Path], folder: Path, prepared: Prepared | None = None, masks: Callable[[MediaFacts, Any], Path] | None = None, voices: Callable[[Path], Path] | None = None):
        timeline = playing_timeline(timeline)
        self.timeline, self.media, self.audio_asset, self.folder, self.prepared, self.masks, self.voices = timeline, media, audio_asset, folder, prepared, masks, voices
        self.fmt = timeline.format
        self.args: list[str] = []
        self.graph: list[str] = []
        self.audio: list[str] = []
        self.ducked: dict[tuple | None, list[str]] = {}  # Ducked sounds by how they dip: auto-duck settings, or None (the gentle dip).
        self.audio_args: list[str] = []
        self.audio_graph: list[str] = []
        self.audio_inputs = 0
        self.inputs = 0
        self.duration = timeline.duration
        self.total_frames = max(1, round(self.duration * self.fmt.fps))

    def add_input(self, *args: str) -> int:
        self.args += args
        self.inputs += 1
        return self.inputs - 1

    def add_audio_track(self, path: Path, source_start: float, seconds: float, steps: list[str], duck: tuple | bool | None = None) -> None:
        self.audio_args += ['-ss', f'{source_start:.6f}', '-t', f'{seconds:.6f}', '-i', str(path)]
        label = f'a{self.audio_inputs}'
        self.audio_graph.append(f"[{self.audio_inputs}:a]{','.join(steps)}[{label}]")
        (self.audio if duck is None or duck is False else self.ducked.setdefault(None if duck is True else duck, [])).append(label)
        self.audio_inputs += 1

    def frames(self, seconds: float) -> int:
        return max(1, round(seconds * self.fmt.fps))

    def concat(self, parts: int) -> str:
        """Joins pieces made at the export's rate, one after another. A one-frame piece has no length of its own to
        concat, so the next piece's first frame got its time and one of the two was dropped (every later frame a frame
        early); numbering the frames again gives each its own time."""
        return f'concat=n={parts}:v=1:a=0,setpts=N/({self.fmt.fps}*TB)'

    def transparent_gap(self, label: str, frames: int) -> None:
        self.graph.append(f'color=c=black@0:s={self.fmt.width}x{self.fmt.height}:r={self.fmt.fps}:d={frames / self.fmt.fps:.6f},format=gbrap,settb=AVTB,trim=end_frame={frames},setsar=1[{label}]')

    def clip_input(self, clip: Clip, facts: MediaFacts, source_start: float, seconds: float) -> int:
        if facts.media_type == 'image':
            return self.add_input('-loop', '1', '-framerate', str(self.fmt.fps), '-t', f'{seconds:.6f}', '-i', str(facts.path))
        return self.add_input('-ss', f'{source_start:.6f}', '-t', f'{seconds:.6f}', '-i', str(facts.path))

    def add_clip_audio(self, clip: Clip, facts: MediaFacts, layer_muted: bool) -> None:
        # A frozen or reversed clip is silent, in the preview too.
        if clip.muted or layer_muted or not facts.has_audio or clip.volume == 0 or clip.freeze is not None or clip.reverse or clip.ramp:
            return
        self.add_audio_track(self.voice(facts.path) if clip.clean_voice else facts.path, clip.in_, clip.out - clip.in_, sound_steps(clip))

    def voice(self, path: Path) -> Path:
        """The cleaned copy of a sound, which lines up with the original sample for sample."""
        if self.voices is None:
            raise ValueError('A clip with Clean voice needs its cleaned copy.')
        return self.voices(path)

    def transition_frames(self, clips: list[Clip]) -> list[int]:
        """For each clip, the frames either side of its opening cut. Matches transitionHalf in model.ts."""
        fps = self.fmt.fps
        halves = [0] * len(clips)
        for number, (before, clip) in enumerate(zip(clips, clips[1:]), start=1):
            (first, length), (start, own) = clip_frames(before, fps), clip_frames(clip, fps)
            if clip.transition_in and first + length == start:
                halves[number] = min(round(clip.transition_in.duration * fps / 2), length // 2, own // 2)
        return halves

    def pose(self, label: str, transform: Transform, enter: Animation | None, exit_: Animation | None, length: float, frames: int, canvas_scale: float, lead: float, name: str, beat_pulse=None, pixel_snap=False) -> str:
        """Place one item on a transparent full frame. `lead` is how many seconds of the stream come before the item's own start."""
        if transform.is_default and not enter and not exit_ and canvas_scale == 1 and not beat_pulse:
            return label
        W, H = self.fmt.width, self.fmt.height
        first, last = shared_fit(enter, exit_, length)
        clock = f'(t-{lead:.6f})' if lead else 't'
        filters: list[str] = []
        if 'opacity' in transform.keyframes:
            filters.append(self.opacity_commands(transform, frames, lead, name))
        elif transform.opacity != 1:
            filters.append(f'colorchannelmixer=aa={transform.opacity}')
        moves = []
        if enter:
            moves.append((enter.preset, f'min(1,max(0,{clock}/{first:.6f}))'))
            if span := OPACITY_SPAN.get(enter.preset):
                filters.append(f'fade=t=in:st={lead:.6f}:d={first * span:.6f}:alpha=1')
        if exit_:
            moves.append((exit_.preset, f'min(1,max(0,({length:.6f}-{clock})/{last:.6f}))'))
            if span := OPACITY_SPAN.get(exit_.preset):
                filters.append(f'fade=t=out:st={lead + length - last * span:.6f}:d={last * span:.6f}:alpha=1')
        # Particles are drawn into a title's own frames (particle_frames.py), as the preview does; a picture's magic
        # entrance or exit is its zoom, blur and fade only, as in the preview.
        if blur := self.blur_commands(enter, exit_, first, last, length, frames, lead, name, transform):
            filters.append(blur)
        x, y, scale = property_expression(transform, 'x', clock), property_expression(transform, 'y', clock), property_expression(transform, 'scale', clock)
        if beat_pulse:
            interval = 60 / beat_pulse.bpm
            # A fast ease-out zoom at each beat. The phase is stored in clip-local seconds.
            beat_clock = f'({clock}+{BEAT_SLACK})'
            phase = f'mod(max(0,{beat_clock}-{beat_pulse.offset:.6f}),{interval:.9f})'
            pulse = f'if(gte({beat_clock},{beat_pulse.offset:.6f}),max(0,1-{phase}/0.180000),0)'
            scale = f'({scale})*(1+{beat_pulse.size * beat_pulse.strength:.6f}*{pulse})'
        sized, back, posed = f'{name}_sized', f'{name}_back', f'{name}_posed'
        spread = 1.0
        if transform.rotation or 'rotation' in transform.keyframes:
            # Turned first, while the size is fixed. The square output holds every angle, and the scale below allows for it.
            canvas_w, canvas_h = round(W * canvas_scale), round(H * canvas_scale)
            side = math.ceil(math.hypot(canvas_w, canvas_h) / 2) * 2
            spread = side / canvas_w
            filters.append(f"rotate=a='({property_expression(transform, 'rotation', clock)})*PI/180':c=black@0:ow={side}:oh={side}:bilinear=1")
        wide, tall = (W * spread, W * spread) if spread != 1 else (W, H)
        self.graph.append(f"[{label}]{''.join(step + ',' for step in filters)}scale=w='max(2,{wide}*({scale}))':h='max(2,{tall}*({scale}))':eval=frame:flags=bicubic[{sized}]")
        self.transparent_gap(back, frames)
        px,py=f'{W}*({x})-overlay_w/2',f'{H}*({y})-overlay_h/2'
        if pixel_snap:px,py=f'floor(({px})+0.5)',f'floor(({py})+0.5)'
        self.graph.append(f"[{back}][{sized}]overlay=x='{px}':y='{py}':eval=frame:format=gbrp[{posed}]")
        # The item is now cropped to the frame. Moves carry that whole frame, so a zoomed-in clip still slides in from outside.
        shift_x = [extra for preset, p in moves if (extra := offset_expression(preset, 'dx', p))]
        shift_y = [extra for preset, p in moves if (extra := offset_expression(preset, 'dy', p))]
        zoom = [extra for preset, p in moves if (extra := scale_expression(preset, p))]
        if not (shift_x or shift_y or zoom):
            return posed
        size = '*'.join(zoom) or '1'
        moved_sized, moved_back, moved = f'{name}_msized', f'{name}_mback', f'{name}_moved'
        self.graph.append(f"[{posed}]scale=w='max(2,{W}*({size}))':h='max(2,{H}*({size}))':eval=frame:flags=bicubic[{moved_sized}]")
        self.transparent_gap(moved_back, frames)
        self.graph.append(f"[{moved_back}][{moved_sized}]overlay=x='{W}*(0.5+{'+'.join(shift_x) or '0'})-overlay_w/2':y='{H}*(0.5+{'+'.join(shift_y) or '0'})-overlay_h/2':eval=frame:format=gbrp[{moved}]")
        return moved

    def opacity_commands(self, transform: Transform, frames: int, lead: float, name: str) -> str:
        """Eased opacity has no linear filter, so each frame gets its exact value."""
        fps = self.fmt.fps
        lines = [f'{frame / fps:.6f} colorchannelmixer@{name}o aa {value_at(transform, "opacity", max(0, frame / fps - lead)):.5f};' for frame in range(frames)]
        (self.folder / f'{name}-o.cmd').write_text('\n'.join(lines), encoding='utf-8')
        return f"sendcmd=f={name}-o.cmd,colorchannelmixer@{name}o=aa={value_at(transform, 'opacity', 0):.5f}"

    def blur_commands(self, enter: Animation | None, exit_: Animation | None, first: float, last: float, length: float, frames: int, lead: float, name: str, transform: Transform | None = None) -> str | None:
        """Each frame's blur: an entrance's or exit's, or the item's own soft focus (a camera's depth blur), the larger."""
        soft = transform is not None and (transform.blur > 0 or 'blur' in transform.keyframes)
        if not soft and not any(item and look_at(item.preset, 0)['blur'] > 0 for item in (enter, exit_)):
            return None
        fps = self.fmt.fps
        lines = []
        for frame in range(frames):
            local = frame / fps - lead
            amount = value_at(transform, 'blur', local) if soft else 0.0
            if enter:
                amount = max(amount, look_at(enter.preset, local / first)['blur'])
            if exit_:
                amount = max(amount, look_at(exit_.preset, (length - local) / last)['blur'])
            lines.append(f'{frame / fps:.6f} gblur@{name} sigma {amount * self.fmt.height:.3f};')
        (self.folder / f'{name}.cmd').write_text('\n'.join(lines), encoding='utf-8')
        return f'sendcmd=f={name}.cmd,gblur@{name}=sigma=0'

    def add_video_layer(self, layer: VideoLayer, position: int, base: str) -> str:
        clips = sorted((clip for clip in layer.items if clip.enabled), key=lambda clip: clip.start)
        if not clips:
            return base
        fps = self.fmt.fps
        halves = self.transition_frames(clips)
        segments: list[str] = []
        lengths: list[int] = []  # Frames in each segment, so the last one can be cut short.
        cursor = 0  # In frames, so rounding can't accumulate down a long timeline.
        joined_label, joined_frames = None, 0
        wraps: list[tuple[int, int, float]] = []  # Frames (from, to) and strength of each light-wrapped clip.
        for number, clip in enumerate(clips):
            facts = sound_facts = self.media(clip.media_id)
            source_in = clip.in_
            frozen = clip.freeze is not None and facts.media_type == 'video'
            steady = clip.stabilise and facts.media_type == 'video'
            backwards = clip.reverse and facts.media_type == 'video' and not frozen
            portrait = (clip.cutout_pick, clip.blur_amount, clip.focus_pull) if clip.cutout == 'blur' and facts.media_type == 'video' else None
            cut = clip.cutout == 'remove' and facts.media_type == 'video'
            if steady or backwards or portrait:
                if self.prepared is None:
                    raise ValueError('A steadied, reversed or background-blurred clip needs its prepared copy.')
                if backwards:
                    # The reversed copy runs from the source's end, so in..out maps to the mirrored stretch.
                    source_in = max(0.0, (facts.duration or clip.out) - clip.out)
                facts = self.prepared(clip.media_id, steady, backwards, portrait)
            if cut and self.masks is None:
                raise ValueError('A clip with its background removed needs its person mask.')
            head, tail = halves[number], halves[number + 1] if number + 1 < len(clips) else 0
            if not head:
                if joined_label:
                    segments.append(f'[{joined_label}]')
                    lengths.append(joined_frames)
                    joined_label = None
                start = clip_frames(clip, fps)[0]
                if start > cursor:
                    label = f'gap{position}_{number}'
                    self.transparent_gap(label, start - cursor)
                    segments.append(f'[{label}]')
                    lengths.append(start - cursor)
                    cursor = start
                elif start < cursor and segments:
                    # Rounding put this clip's start a frame or two before the last one's end: it starts at its own time
                    # and the last one is cut short (as the preview and the GPU engine draw it), so no drift builds up.
                    over = min(cursor - start, lengths[-1] - 1)
                    label = f'cut{position}_{number}'
                    self.graph.append(f'{segments[-1]}trim=end_frame={lengths[-1] - over},setpts=PTS-STARTPTS[{label}]')
                    segments[-1], lengths[-1] = f'[{label}]', lengths[-1] - over
                    cursor -= over
            base_frames = clip_frames(clip, fps)[1]
            frames = base_frames + head + tail
            # The extra frames come from the source when it has them. Otherwise the first or last frame is held.
            # A ramp's first speed carries on into a transition's extra frames, as in the preview.
            lead_rate = clip.speed * (ramp_segments(clip.ramp)[0].r0 if clip.ramp else 1)
            wanted = source_in - head * lead_rate / fps
            held = max(0, math.ceil(-wanted * fps / lead_rate)) if facts.media_type != 'image' else 0
            if frozen:
                # One frame in, held for every frame out, transitions included.
                held = head
                reading = ('-ss', f'{max(0, clip.freeze - 0.25 / fps):.6f}', '-t', f'{1 / fps:.6f}')  # A quarter frame early, so rounding can't pick the next one.
                index = self.add_input(*reading, '-i', str(facts.path))
            else:
                # A ramp can play faster than average at the end, so it reads a little more than it needs.
                reading = ('-ss', f'{max(0, wanted):.6f}', '-t', f'{(frames - held) * clip.speed / fps + (RAMP_MARGIN if clip.ramp else 0):.6f}')
                index = self.clip_input(clip, facts, max(0, wanted), (frames - held) * clip.speed / fps + (RAMP_MARGIN if clip.ramp else 0))
            enter, exit_ = None if head else clip.enter, None if tail else clip.exit
            scale = supersample(clip.transform, enter, exit_, facts, self.fmt)
            canvas = (round(self.fmt.width * scale / 2) * 2, round(self.fmt.height * scale / 2) * 2)
            label = f'c{position}_{number}'
            timing = None
            if clip.ramp and not frozen and facts.media_type == 'video':
                # Each source frame moves to the moment the ramp shows it, then fps= keeps the nearest frame for each output frame.
                share = f'((T+{max(0, wanted) - source_in:.6f})/{clip.out - clip.in_:.6f})'
                timing = f'({ramp_time_expression(clip.ramp, share)}*{clip.length:.6f}+{(head - held) / fps:.6f})/TB'
            if cut:
                # The mask is read over the same stretch as the video, frame for frame, and applied at the source's size.
                # With space around them, the same steady space as the preview copy: made once from the mask, frame for frame.
                shape = self.masks(facts, clip.cutout_pick)
                if clip.depth_gap:
                    shape = make_space_mask(shape, clip.depth_gap)
                mask = self.add_input(*reading, '-i', str(shape))
                self.graph += [f"[{index}:v]{','.join(source_steps(facts))}[{label}_full]", f'[{mask}:v]format=gray[{label}_shape]',
                               f'[{label}_shape][{label}_full]scale2ref=flags=bicubic[{label}_mask][{label}_sized]',
                               # A frozen cut-out is one frame: fps= after alphamerge would drop it (the merge ends the
                               # stream at that frame's own time), so it is doubled first and the clip held as any freeze.
                               f"[{label}_sized][{label}_mask]alphamerge{',tpad=stop=1:stop_mode=clone' if frozen else ''}[{label}_cut]",
                               f'[{label}_cut]{clip_chain(clip, facts, canvas, fps, frames, held, timing, sourced=True, tag=label)}[{label}]']
            else:
                self.graph.append(f'[{index}:v]{clip_chain(clip, facts, canvas, fps, frames, held, timing, tag=label)}[{label}]')
            shown = self.pose(label, clip.transform, enter, exit_, clip.length, frames, scale, head / fps, label, clip.beat_pulse)
            if clip.shape_mask:
                shown = self.shape(shown, clip.shape_mask, frames, label)
            if clip.composite and (clip.composite.choke or clip.composite.match):
                shown = self.composited(shown, clip.composite, label)
            if clip.composite and clip.composite.wrap:
                begin = clip_frames(clip, fps)[0]
                wraps.append((begin, begin + clip_frames(clip, fps)[1], clip.composite.wrap))
            divider = self.compare_dividers().get(clip.id)
            if divider:
                # Its first frame is `head` frames before its own start; the divider's time is counted from its own start.
                offset = (round(divider.start * fps) - (clip_frames(clip, fps)[0] - head)) / fps
                shown = self.compare(shown, divider.graphic, offset, frames, label)
            if head:
                merged = f'x{position}_{number}'
                if clip.transition_in.kind in MOVING_KINDS or clip.transition_in.kind in ('split', 'split-screen'):
                    self.moving_transition(clip.transition_in.kind, joined_label, joined_frames, shown, frames, 2 * head, merged, clip.transition_in)
                else:
                    # The offset a hair early (far less than a frame): written to six places, it can land just after
                    # the frame it means, and xfade then starts a frame late, with everything after it.
                    self.graph.append(f'[{joined_label}][{shown}]xfade=transition={xfade_name(clip.transition_in)}:duration={2 * head / fps:.6f}:offset={(joined_frames - 2 * head) / fps - 1e-4:.6f}[{merged}]')
                if clip.transition_in.kind == 'whip':
                    merged = self.whip_blur(merged, joined_frames - 2 * head, 2 * head, joined_frames + frames - 2 * head)
                elif clip.transition_in.kind == 'cross-blur':
                    merged = self.whip_blur(merged, joined_frames - 2 * head, 2 * head, joined_frames + frames - 2 * head, peak=CROSS_BLUR, sideways=False)
                joined_label, joined_frames = merged, joined_frames + frames - 2 * head
            elif tail:
                joined_label, joined_frames = shown, frames
            else:
                segments.append(f'[{shown}]')
                lengths.append(frames)
            cursor += base_frames
            self.add_clip_audio(clip, sound_facts, layer.muted)
        if joined_label:
            segments.append(f'[{joined_label}]')
            lengths.append(joined_frames)
        if cursor < self.total_frames:
            label = f'gap{position}_end'
            self.transparent_gap(label, self.total_frames - cursor)
            segments.append(f'[{label}]')
            lengths.append(self.total_frames - cursor)
        joined = f'layer{position}'
        self.graph.append(f"{''.join(segments)}{self.concat(len(segments))}[{joined}]")
        if layer.blend != 'normal':
            return self.blended(base, joined, position, layer.blend)
        if wraps:
            base, joined = self.light_wrap(base, joined, wraps, f'w{position}')
        return self.overlay(base, joined, position, '0', '0')

    def composited(self, label: str, composite, name: str) -> str:
        """Colour match (channel gains), then edge tightening (the matte pulled in), as the preview shader applies them."""
        red, green, blue = match_gain(composite)
        if (red, green, blue) != (1.0, 1.0, 1.0):
            self.graph.append(f'[{label}]colorchannelmixer=rr={red:.5f}:gg={green:.5f}:bb={blue:.5f}[{name}_matched]')
            label = f'{name}_matched'
        if composite.choke:
            sigma = max(.3, CHOKE_REACH * composite.choke * self.fmt.height); low, high = CHOKE_LOW * 255, CHOKE_HIGH * 255
            self.graph += [f'[{label}]split=2[{name}_body][{name}_own]', f'[{name}_own]alphaextract,split=2[{name}_a][{name}_a2]',
                           f"[{name}_a2]gblur=sigma={sigma:.3f},lut=c0='clip((val-{low:.3f})*255/{high - low:.3f},0,255)'[{name}_pulled]",
                           f'[{name}_a][{name}_pulled]blend=all_mode=multiply[{name}_tight]', f'[{name}_body][{name}_tight]alphamerge[{name}_choked]']
            label = f'{name}_choked'
        return label

    def light_wrap(self, base: str, joined: str, wraps: list, name: str) -> tuple[str, str]:
        """The blurred background over the layer's edge band (its alpha times one minus its blurred alpha), while a
        wrapped clip shows. Returns the base and the layer to lay over it."""
        h = self.fmt.height; strength = max(amount for _, _, amount in wraps)
        when = '+'.join(f'between(n,{start},{end - 1})' for start, end, _ in wraps)
        self.graph += [f'[{base}]split=2[{name}_base][{name}_b1]', f'[{name}_b1]format=gbrp,gblur=sigma={WRAP_BLUR * h:.3f}[{name}_soft]',
                       f'[{joined}]split=2[{name}_top][{name}_t1]', f'[{name}_t1]alphaextract,split=3[{name}_a0][{name}_a1][{name}_a2]',
                       f'[{name}_a1]gblur=sigma={WRAP_EDGE * h:.3f},negate[{name}_out]',
                       f"[{name}_a0][{name}_out]blend=all_mode=multiply,lut=c0='min(255,val*{WRAP_GAIN * strength:.4f})'[{name}_band]",
                       f'[{name}_soft][{name}_band]alphamerge[{name}_light]',
                       f"[{name}_top][{name}_light]overlay=x=0:y=0:format=gbrp:enable='{when}'[{name}_lit]",
                       f'[{name}_lit][{name}_a2]alphamerge[{name}_wrapped]']
        return f'{name}_base', f'{name}_wrapped'

    def compare_dividers(self) -> dict:
        """Overlay clips revealed by a before / after divider, each with the divider's text item."""
        found = {}
        for layer in self.timeline.layers:
            if layer.kind == 'text' and not getattr(layer, 'hidden', False):
                for item in layer.items:
                    if item.graphic and item.graphic.kind == 'compare-divider' and item.graphic.compare_clip:
                        found.setdefault(item.graphic.compare_clip, item)
        return found

    def compare(self, label: str, graphic, offset: float, frames: int, name: str) -> str:
        """Keeps only what is right of the divider: a white board slid across a black one, stepped as the divider is drawn."""
        from app.services.compare_graphics import split_expression
        fps, w, h = self.fmt.fps, self.fmt.width, self.fmt.height
        seconds = f'{(frames + 1) / fps:.6f}'
        self.graph += [f'color=black:s={w}x{h}:r={fps}:d={seconds},format=gray[{name}_dark]',
                       f'color=white:s={w}x{h}:r={fps}:d={seconds},format=gray[{name}_lit]',
                       f"[{name}_dark][{name}_lit]overlay=x='round(W*({split_expression(graphic, offset, fps)}))':y=0:eval=frame,format=gray,"
                       f'trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB[{name}_split]',
                       f'[{label}]split=2[{name}_cbody][{name}_cown]', f'[{name}_cown]alphaextract[{name}_calpha]',
                       f'[{name}_calpha][{name}_split]blend=all_mode=multiply[{name}_cboth]', f'[{name}_cbody][{name}_cboth]alphamerge[{name}_compared]']
        return f'{name}_compared'

    def shape(self, label: str, mask: ShapeMask, frames: int, name: str) -> str:
        """Keeps only the frame inside the shape: its own transparency times the shape's, so nothing outside the picture appears."""
        fps = self.fmt.fps
        picture = self.folder / f'{name}-shape.png'
        write_shape_mask(mask, self.fmt.width, self.fmt.height, picture)
        index = self.add_input('-loop', '1', '-framerate', str(fps), '-t', f'{(frames + 1) / fps:.6f}', '-i', str(picture))
        self.graph += [f'[{label}]split=2[{name}_body][{name}_own]', f'[{name}_own]alphaextract[{name}_alpha]',
                       f'[{index}:v]format=gbrap,trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB,alphaextract[{name}_shape]',
                       f'[{name}_alpha][{name}_shape]blend=all_mode=multiply[{name}_both]', f'[{name}_body][{name}_both]alphamerge[{name}_shaped]']
        return f'{name}_shaped'

    def moving_transition(self, kind: str, joined: str, joined_frames: int, shown: str, frames: int, overlap: int, out: str, transition=None) -> None:
        """As xfade joins two clips over `overlap` frames, but with the frames between built by moving_transitions.py."""
        n = f'{out}m'
        tail, head = f'{n}_tail', f'{n}_head'
        parts = []
        self.graph.append(f'[{joined}]split=2[{n}_j1][{n}_j2]')
        if joined_frames > overlap:
            self.graph.append(f'[{n}_j1]trim=end_frame={joined_frames - overlap},setpts=PTS-STARTPTS,format=gbrap[{n}_pre]')
            parts.append(f'{n}_pre')
        else:
            self.graph.append(f'[{n}_j1]nullsink')
        self.graph += [f'[{n}_j2]trim=start_frame={joined_frames - overlap},setpts=PTS-STARTPTS,format=rgba[{tail}]', f'[{shown}]split=2[{n}_s1][{n}_s2]',
                       f'[{n}_s1]trim=end_frame={overlap},setpts=PTS-STARTPTS,format=rgba[{head}]']
        moves = Moves(n, self.fmt.width, self.fmt.height, self.fmt.fps, overlap)
        if kind == 'split':
            from app.services.split_transition import build
            made = build(moves, tail, head, transition)
        elif kind == 'split-screen':
            from app.services.split_screen import build as split_screen
            made = split_screen(moves, tail, head, transition)
        elif kind == 'shatter':
            from app.services.shatter import build as shatter
            made = shatter(moves, tail, head, self.folder)
        else:
            made = moves.build(kind, tail, head)
        self.graph += moves.lines
        self.graph.append(f'[{made}]format=gbrap[{n}_made]')
        parts.append(f'{n}_made')
        if frames > overlap:
            self.graph.append(f'[{n}_s2]trim=start_frame={overlap},setpts=PTS-STARTPTS,format=gbrap[{n}_post]')
            parts.append(f'{n}_post')
        else:
            self.graph.append(f'[{n}_s2]nullsink')
        self.graph.append(f"{''.join(f'[{part}]' for part in parts)}{self.concat(len(parts))}[{out}]")

    def whip_blur(self, label: str, first: int, frames: int, total: int, peak: float = WHIP_BLUR, sideways: bool = True) -> str:
        """A blur that peaks halfway through the transition: sideways for a whip, so the cut reads as a fast camera pan;
        every way for a cross blur."""
        fps = self.fmt.fps

        def sigma(frame: int) -> float:
            return peak * self.fmt.height * math.sin(math.pi * min(1, max(0, (frame - first + 0.5) / frames))) if first <= frame < first + frames else 0
        lines = [f'{frame / fps:.6f} gblur@{label}w sigma {sigma(frame):.3f}' + ('' if sideways else f', gblur@{label}w sigmaV {sigma(frame):.3f}') + ';' for frame in range(total)]
        (self.folder / f'{label}-w.cmd').write_text('\n'.join(lines), encoding='utf-8')
        blurred = f'{label}_whip'
        self.graph.append(f'[{label}]sendcmd=f={label}-w.cmd,gblur@{label}w=sigma=0:sigmaV=0:steps=3[{blurred}]')
        return blurred

    def blended(self, base: str, top: str, position: int, mode: str) -> str:
        """Blend the color, then let the layer's own alpha decide how much of that shows. Matches the preview shader."""
        mode = 'addition' if mode == 'add' else mode
        n = f'b{position}'
        self.graph += [f'[{top}]split=2[{n}_color][{n}_shape]', f'[{n}_shape]alphaextract[{n}_mask]', f'[{n}_color]format=gbrp[{n}_rgb]',
                       f'[{base}]format=gbrp,split=2[{n}_under][{n}_base]', f'[{n}_under][{n}_rgb]blend=all_mode={mode},format=gbrp[{n}_mixed]',
                       f'[{n}_mixed]format=gbrap[{n}_open]', f'[{n}_open][{n}_mask]alphamerge[{n}_shaped]']
        return self.overlay(f'{n}_base', f'{n}_shaped', position, '0', '0')

    def overlay(self, base: str, top: str, position: int, x: str, y: str) -> str:
        output = f'v{position}'
        self.graph.append(f"[{base}][{top}]overlay=x='{x}':y='{y}':eval=frame:format=gbrp:eof_action=pass[{output}]")
        return output

    def pin_for(self, text):
        return pin_for(self.timeline, self.media, self.fmt, text)

    def add_text_layer(self, layer, position: int, base: str) -> str:
        fps = self.fmt.fps
        for number, item in enumerate(sorted(layer.items, key=lambda text: text.start)):
            image = self.folder / f'text-{position}-{number}.png'
            render_text_image(item, self.fmt, image)
            frames = self.frames(item.length)
            label, output = f'text{position}_{number}', f't{position}_{number}'
            if item.graphic and (item.graphic.kind in ('step-list', 'timeline-bar', 'compare-divider', 'visualizer', 'diagram', 'code', 'doodle', 'birds') or item.enter and item.enter.preset == 'reveal'):
                from app.services import explainer_graphics
                paths, shown_states = explainer_graphics.frames(item, self.fmt, fps, frames, self.folder, f'text-{position}-{number}-graphic')
                listing = self.folder / f'text-{position}-{number}-graphic.txt'
                rows, run_start = [], 0
                for at in range(1, frames + 1):
                    if at < frames and shown_states[at] == shown_states[run_start]:
                        continue
                    picture = paths[shown_states[run_start]]
                    rows += [f"file '{picture.name}'", f'option framerate {fps}', f'duration {(at-run_start)/fps:.6f}']
                    run_start = at
                rows += [f"file '{paths[shown_states[-1]].name}'", f'option framerate {fps}']
                listing.write_text('\n'.join(rows) + '\n', encoding='utf-8')
                index = self.add_input('-f', 'concat', '-safe', '0', '-i', str(listing))
                self.graph.append(f'[{index}:v]fps={fps},format=gbrap,trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB[{label}]')
                shown = self.pose(label, item.transform, item.enter if item.enter and item.enter.preset != 'reveal' else None, item.exit, item.length, frames, 1, 0, label)
            elif zoom_reveal.needs_frames(item):
                # Zooming through the letters: drawn frame by frame, already in place, as the GPU engine draws it.
                paths, shown_states = zoom_reveal.frames(item, image, (self.fmt.width, self.fmt.height), fps, frames, self.folder, f'text-{position}-{number}')
                listing = self.folder / f'text-{position}-{number}-zoom.txt'
                rows, run_start = [], 0
                for at in range(1, frames + 1):
                    if at < frames and shown_states[at] == shown_states[run_start]:
                        continue
                    rows += [f"file '{Path(paths[shown_states[run_start]]).name}'", f'option framerate {fps}', f'duration {(at - run_start) / fps:.6f}']
                    run_start = at
                rows += [f"file '{Path(paths[shown_states[-1]]).name}'", f'option framerate {fps}']
                listing.write_text('\n'.join(rows) + '\n', encoding='utf-8')
                index = self.add_input('-f', 'concat', '-safe', '0', '-i', str(listing))
                self.graph.append(f'[{index}:v]fps={fps},format=gbrap,trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB[{label}]')
                shown = label
            elif title3d.is_3d(item):
                # Tilted, extruded or pinned: drawn already posed, frame by frame, through the same corners as the preview.
                states = None
                if item.karaoke and item.karaoke.words and not item.design:
                    states = []
                    for state, (start, end, lit) in enumerate(karaoke_states(item)):
                        picture = image if lit is None else self.folder / f'text-{position}-{number}-lit{state}.png'
                        if lit is not None:
                            render_text_image(item, self.fmt, picture, lit=lit)
                        states.append((start, end, picture))
                warped = render_title_frames(item, image, (self.fmt.width, self.fmt.height), fps, frames, self.folder / f'text-{position}-{number}-3d.mkv', self.pin_for(item), states=states)
                index = self.add_input('-i', str(warped))
                self.graph.append(f'[{index}:v]format=gbrap,setpts=PTS-STARTPTS,settb=AVTB[{label}]')
                shown = label
            elif particle_frames.has_particles(item):
                # Particles: the title's own frames drawn as the preview draws them, through its karaoke states if any.
                pictures = {None: image}
                states = karaoke_states(item) if item.karaoke and item.karaoke.words and not item.design else [(0.0, item.length, None)]
                for state, (_, _, lit) in enumerate(states):
                    if lit is not None:
                        pictures[state] = self.folder / f'text-{position}-{number}-lit{state}.png'
                        render_text_image(item, self.fmt, pictures[state], lit=lit)

                def picture_at(t: float, states=states, pictures=pictures) -> Path:
                    state = max(n for n, (start, _, _) in enumerate(states) if start <= t + 1e-6)
                    return pictures.get(state, image) if states[state][2] is not None else image

                pattern = particle_frames.sequence(item, fps, frames, picture_at, self.folder, f'text-{position}-{number}', self.fmt)
                index = self.add_input('-framerate', str(fps), '-i', str(pattern))
                self.graph.append(f'[{index}:v]format=gbrap,trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB[{label}]')
                shown = self.pose(label, item.transform, item.enter, item.exit, item.length, frames, 1, 0, label, pixel_snap=bool(item.graphic and item.graphic.kind=='source'))
            elif item.karaoke and item.karaoke.words and not item.design:
                # Karaoke: one picture for each word sung so far, shown in turn, then posed and moved as one title.
                states = karaoke_states(item)
                listing = self.folder / f'text-{position}-{number}-karaoke.txt'
                # Each state starts on the first frame whose time has reached it (as the preview), so its length is whole frames.
                # 'option framerate' stops each picture's reader from using its own 25 fps clock, which moved the times
                # onto 1/25 s steps (0.3 s became 0.32 s, a frame late at 30 fps).
                first = lambda seconds: math.ceil(seconds * fps - 1e-6)
                rows, picture = [], image
                for state, (start, end, lit) in enumerate(states):
                    shown_frames = first(end) - first(start)
                    if shown_frames <= 0:
                        continue
                    picture = image if lit is None else self.folder / f'text-{position}-{number}-lit{state}.png'
                    if lit is not None:
                        render_text_image(item, self.fmt, picture, lit=lit)
                    rows += [f"file '{picture.name}'", f'option framerate {fps}', f'duration {shown_frames / fps:.6f}']
                rows += [f"file '{picture.name}'", f'option framerate {fps}']  # The concat reader needs the last picture twice.
                listing.write_text('\n'.join(rows) + '\n', encoding='utf-8')
                index = self.add_input('-f', 'concat', '-safe', '0', '-i', str(listing))
                self.graph.append(f'[{index}:v]fps={fps},format=gbrap,trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB[{label}]')
                shown = self.pose(label, item.transform, item.enter, item.exit, item.length, frames, 1, 0, label, pixel_snap=bool(item.graphic and item.graphic.kind=='source'))
            else:
                index = self.add_input('-loop', '1', '-framerate', str(fps), '-t', f'{(frames + 1) / fps:.6f}', '-i', str(image))
                self.graph.append(f'[{index}:v]format=gbrap,trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB[{label}]')
                shown = self.pose(label, item.transform, item.enter, item.exit, item.length, frames, 1, 0, label, pixel_snap=bool(item.graphic and item.graphic.kind=='source'))
            late = f'{label}_late'
            self.graph.append(f'[{shown}]tpad=start={round(item.start * fps)}:color=black@0[{late}]')
            self.graph.append(f'[{base}][{late}]overlay=format=gbrp:eof_action=pass[{output}]')
            base = output
        return base

    def add_blur_layer(self, layer: BlurLayer, position: int, base: str) -> str:
        fps = self.fmt.fps
        for number, item in enumerate(sorted(layer.items, key=lambda box: box.start)):
            name = f'blur{position}_{number}'
            mask = self.folder / f'{name}.png'
            write_blur_mask(item, self.fmt, mask)
            frames = self.frames(item.length)
            index = self.add_input('-loop', '1', '-framerate', str(fps), '-t', f'{(frames + 1) / fps:.6f}', '-i', str(mask))
            self.graph.append(f'[{index}:v]format=gbrap,trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB[{name}_m]')
            shown = self.pose(f'{name}_m', item.transform, None, None, item.length, frames, 1, 0, f'{name}_m')
            start = round(item.start * fps)
            # Clear frames before and after: a mask that simply ended would have its last frame repeated.
            self.graph += [f'[{shown}]tpad=start={start}:stop={max(0, self.total_frames - start - frames)}:stop_mode=add:color=black@0,alphaextract[{name}_alpha]',
                           f'[{base}]split=2[{name}_keep][{name}_src]', f'[{name}_src]{blur_filters(item, self.fmt)},format=gbrap[{name}_fx]',
                           f'[{name}_fx][{name}_alpha]alphamerge[{name}_shaped]', f'[{name}_keep][{name}_shaped]overlay=format=gbrp:eof_action=pass[{name}_out]']
            base = f'{name}_out'
        return base

    def add_caption_layer(self, layer: CaptionLayer, position: int, base: str) -> str:
        """Every caption in one subtitle file, drawn in one step: a long talk has hundreds, too many to add one by one."""
        if layer.shared_images:
            from app.services.shared_captions import add
            return add(self,layer,position,base)
        cues, marks = [], []
        for item in sorted(layer.items, key=lambda caption: caption.start):
            for start, end, lit in caption_states(item, bool(layer.highlight)):
                cues.append({'start': item.start + start, 'end': item.start + end, 'text': item.text, **({'position': item.position} if item.position else {})})
                marks.append(lit)
        if not cues:
            return base
        name = f'captions-{position}.ass'
        write_lyrics(self.folder / name, caption_edit(layer, cues), Path('/dev/null'), size=(self.fmt.width, self.fmt.height), marks=marks, mark_color=layer.highlight)
        fonts = self.folder / 'fonts'
        if not fonts.exists():
            fonts.symlink_to(fonts_dir())
        output = f'cap{position}'
        self.graph.append(f'[{base}]format=rgb24,ass=filename={name}:shaping=complex:fontsdir=fonts,format=gbrp[{output}]')
        return output

    def add_audio_layer(self, layer) -> None:
        if layer.muted:
            return
        for sound in layer.items:
            if sound.muted or sound.volume == 0:
                continue
            if sound.media_id is not None:
                facts = self.media(sound.media_id)
                if not facts.has_audio:
                    continue
                path = facts.path
            else:
                path = self.audio_asset(sound.asset_id)
            steps = sound_steps(sound, layer.volume)
            duck = None
            if sound.duck:  # Auto-duck presets set how it dips; without one, the original gentle dip.
                from app.services.auto_ducking import resolve_duck_params
                duck = resolve_duck_params(sound.duck_preset, sound.duck_threshold, sound.duck_depth, sound.duck_fade) if sound.duck_preset else True
            self.add_audio_track(self.voice(path) if sound.clean_voice else path, sound.in_, sound.out - sound.in_, steps, duck)

    def bus(self, labels: list[str], total: float) -> str:
        # normalize=0 keeps each track's level.
        return f"{''.join(f'[{label}]' for label in labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,apad,atrim=end={total}"

    def mix_tracks(self, total: float) -> None:
        if self.audio and self.ducked:
            # Each way of dipping hears the same other sound (the key) and dips its own sounds.
            groups = list(self.ducked.items())
            keys = ''.join(f'[key{n}]' for n in range(len(groups)))
            self.audio_graph.append(f'{self.bus(self.audio, total)},asplit={len(groups) + 1}[main]{keys}')
            for n, (dip, labels) in enumerate(groups):
                self.audio_graph.append(f'{self.bus(labels, total)}[under{n}]')
                if dip is None:
                    self.audio_graph.append(f'[under{n}][key{n}]{DUCK_FILTER}[dipped{n}]')
                else:
                    from app.services.auto_ducking import duck_graph
                    self.audio_graph += duck_graph(f'under{n}', f'key{n}', f'dipped{n}', *dip, name=f'duck{n}')
            dipped = ''.join(f'[dipped{n}]' for n in range(len(groups)))
            self.audio_graph.append(f'[main]{dipped}amix=inputs={len(groups) + 1}:duration=longest:normalize=0[mix]')
        elif self.audio or self.ducked:
            self.audio_graph.append(f'{self.bus(self.audio or [label for labels in self.ducked.values() for label in labels], total)}[mix]')

    def add_finish(self, current: str) -> str:
        """The cinematic finish over everything so far: captions come after it, above the bars."""
        finish = self.timeline.finish
        if self.timeline.lut and self.timeline.lut_amount > 0:
            from app.services.lut_service import resolve
            # A copy under a plain name: pack names have spaces, apostrophes and commas the graph would need escaped.
            path = (self.folder / 'project.cube').as_posix()
            shutil.copyfile(resolve(self.timeline.lut), path)
            amount = self.timeline.lut_amount
            graded, mixed, original = 'project_lut', 'project_lut_mix', 'project_lut_source'
            # Labels here are bare, as everywhere in the graph: [label] only where a line reads or writes one.
            self.graph += [f'[{current}]split=2[{original}][{graded}]', f'[{graded}]lut3d=file=\'{path}\':interp=trilinear[{graded}done]',
                           f'[{original}][{graded}done]blend=all_expr=\'A*{1 - amount:.6f}+B*{amount:.6f}\'[{mixed}]']
            current = mixed
        if finish is None or not (finish.letterbox or finish.grade or finish.glow or finish.vignette or finish.grain):
            return current
        steps, out, inputs = finish_filters(finish, self.fmt.width, self.fmt.height, self.folder, 'finish', current)
        if inputs:
            index = self.add_input(*inputs)
            steps = [line.replace('[MASK]', f'[{index}:v]') for line in steps]
        self.graph += steps
        return out

    def add_brand_layers(self, brand_layers, current: str) -> str:
        """Watermarks over the cinematic finish (bars included), under the captions. Matches the preview's drawBrand."""
        for position, layer in brand_layers:
            current = self.add_video_layer(layer, position, current)
        return current

    def build(self) -> Compiled:
        fmt = self.fmt
        self.graph.append(f'color=c=black:s={fmt.width}x{fmt.height}:r={fmt.fps}:d={self.total_frames / fmt.fps},format=gbrp,trim=end_frame={self.total_frames}[canvas]')
        current = 'canvas'
        finished = False
        brand_layers = []
        for position, layer in enumerate(self.timeline.layers):
            if layer.hidden or not layer.items:
                continue
            if layer.kind == 'video' and layer.id in BRAND_LAYER_IDS:  # drawn after the finish, before the captions
                brand_layers.append((position, layer))
                continue
            if layer.kind == 'captions' and not finished:
                current, finished = self.add_finish(current), True
                current = self.add_brand_layers(brand_layers, current)
            if layer.kind == 'video':
                current = self.add_video_layer(layer, position, current)
            elif layer.kind == 'text':
                current = self.add_text_layer(layer, position, current)
            elif layer.kind == 'blur':
                current = self.add_blur_layer(layer, position, current)
            elif layer.kind == 'adjust':
                from app.services.adjust_layer import add_adjust_layer
                current = add_adjust_layer(self.graph, layer, position, current, self.fmt.width, self.fmt.height, self.fmt.fps)
            elif layer.kind == 'captions':
                current = self.add_caption_layer(layer, position, current)
            else:
                self.add_audio_layer(layer)
        if not finished:
            current = self.add_finish(current)
            current = self.add_brand_layers(brand_layers, current)
        self.graph.append(f'[{current}]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[final]')
        total = self.total_frames / fmt.fps
        self.mix_tracks(total)
        return Compiled(self.args, ';'.join(self.graph), total, self.audio_args, ';'.join(self.audio_graph), self.timeline.normalize_audio)


def apply_bypass(clip):
    """The clip as it plays: effects switched off (`bypass`) left out, their settings kept in the saved timeline.
    frontend/src/timeline/effects.ts applyBypass does the same for the preview."""
    if not clip.bypass:
        return clip
    changes: dict[str, Any] = {}
    for effect in clip.bypass:
        if effect == 'look':
            changes['look'] = 'none'
        elif effect == 'colour':
            changes['adjust'] = clip.adjust.model_copy(update={'brightness': 1, 'contrast': 1, 'saturation': 1, 'gamma': 1, 'temperature': 1, 'tint': 1, 'fade': 0})
        elif effect == 'old_film':
            changes['old_film'] = None
        elif effect == 'signal_damage':
            changes['signal_damage'] = None
        elif effect == 'lens_surface':
            changes['lens_surface'] = None
        elif effect == 'colour_splash':
            changes['colour_splash'] = None
        elif effect == 'dreamy_glow':
            changes['dreamy_glow'] = None
        elif effect in ('tone_grade', 'mirror', 'zoom_blur', 'tilt_shift', 'echo'):
            changes[effect] = None
        elif effect == 'beat_pulse':
            changes['beat_pulse'] = None
        elif effect == 'background':
            changes.update(cutout=None, cutout_pick=None, focus_pull=None)
        elif effect == 'green_screen':
            changes['chroma'] = None
        elif effect == 'steady':
            changes['stabilise'] = False
        elif effect == 'reverse':
            changes['reverse'] = False
        elif effect == 'speed_effect':
            changes['ramp'] = None
        elif effect == 'motion':
            changes['transform'] = clip.transform.model_copy(update={'keyframes': {}})
        elif effect == 'enter_exit':
            changes.update(enter=None, exit=None)
        elif effect == 'transition':
            changes['transition_in'] = None
        elif effect == 'clean_voice':
            changes['clean_voice'] = False
    return clip.model_copy(update=changes)


def playing_timeline(timeline: Timeline) -> Timeline:
    """The timeline with every clip's switched-off effects left out."""
    from app.services.documentary_audio import decorate
    from app.services.source_graphics import decorate as sources
    from app.services.camera import bake
    timeline=sources(timeline)
    timeline=decorate(timeline)
    return bake(without_bypassed(timeline))


def without_bypassed(timeline: Timeline) -> Timeline:
    """Every clip's switched-off effects left out."""
    if not any(layer.kind == 'video' and any(clip.bypass for clip in layer.items) for layer in timeline.layers):
        return timeline
    layers = [layer.model_copy(update={'items': [apply_bypass(clip) for clip in layer.items]}) if layer.kind == 'video' else layer for layer in timeline.layers]
    return timeline.model_copy(update={'layers': layers})


def compile_timeline(timeline: Timeline, media: Callable[[int], MediaFacts], audio_asset: Callable[[str], Path], folder: Path, prepared: Prepared | None = None, masks: Callable[[MediaFacts, Any], Path] | None = None, voices: Callable[[Path], Path] | None = None) -> Compiled:
    if timeline.duration <= 0:
        raise ValueError('Add a clip to the timeline first.')
    return Builder(timeline, media, audio_asset, folder, prepared, masks, voices).build()


def video_inputs(compiled: Compiled) -> int:
    return compiled.args.count('-i')


def mix_audio(ffmpeg: str, compiled: Compiled, folder: Path, should_cancel: Callable[[], bool]) -> Path:
    (folder / 'audio-graph.txt').write_text(compiled.audio_graph, encoding='utf-8')
    target = folder / 'mix.wav'
    result = run_cancellable([ffmpeg, '-nostdin', '-v', 'error', '-y', *compiled.audio_args, '-filter_complex_script', str(folder / 'audio-graph.txt'),
                              '-map', '[mix]', '-c:a', 'pcm_f32le', str(target)], should_cancel)
    if result.returncode:
        logger.error('Audio mix failed: %s', result.stderr[-1000:])
        raise RuntimeError('Export failed. The audio could not be mixed.')
    return target


def normalize_loudness(ffmpeg: str, compiled: Compiled, source: Path, folder: Path, should_cancel: Callable[[], bool]) -> Path:
    """Two passes: measure, then apply one steady gain, so quiet and loud moments keep their balance."""
    measure = run_cancellable([ffmpeg, '-nostdin', '-hide_banner', '-y', '-i', str(source), '-af', f'{LOUDNORM}:print_format=json', '-f', 'null', '-'], should_cancel)
    found = re.search(r'\{[^{}]*"input_i"[^{}]*\}', measure.stderr or '')
    if measure.returncode or not found:
        logger.warning('Could not measure loudness: %s', (measure.stderr or '')[-500:])
        return source
    stats = json.loads(found.group())
    if not math.isfinite(float(stats['input_i'])):  # Silence has no loudness to correct.
        return source
    target = folder / 'normalized.wav'
    measured = f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}"
    result = run_cancellable([ffmpeg, '-nostdin', '-v', 'error', '-y', '-i', str(source), '-af', f'{LOUDNORM}:{measured}:linear=true,aresample=48000,apad,atrim=end={compiled.duration}',
                              '-c:a', 'pcm_f32le', str(target)], should_cancel)
    if result.returncode:
        logger.warning('Loudness correction failed: %s', result.stderr[-500:])
        return source
    return target


THREAD_BUDGET = 3000  # Of the 4096 threads macOS allows one program, with room to spare.
DECODER_THREADS = 11  # About what each input's reading and decoding start when left to choose.
FEW_THREADS = 2  # For each decoder and each scale when a graph is big. Measured on the golden test: no slower.


def limit_scale_threads(graph: str, threads: int) -> str:
    """threads=N on every written scale filter (quoted expressions left whole)."""
    out, i, n = [], 0, len(graph)
    while i < n:
        if not (graph.startswith('scale=', i) and (i == 0 or graph[i - 1] in ',;]')):
            out.append(graph[i])
            i += 1
            continue
        j, quoted = i, False
        while j < n and (quoted or graph[j] not in ',;['):
            quoted ^= graph[j] == "'"
            j += 1
        piece = graph[i:j]
        out.append(piece if 'threads=' in piece else f'{piece}:threads={threads}')
        i = j
    return ''.join(out)


def fit_threads(compiled: Compiled, cores: int | None = None) -> tuple[list[str], str, list[str]]:
    """The inputs, graph and extra options with threads to spare. Every input's decoder and every scale (written, or put
    in by ffmpeg where a format changes) starts its own threads, as many as the machine has cores: a long video can need
    more than the 4096 one program may have (the golden test, 160 inputs and 600 scales, needed 3,729 before this batch).
    A big graph gets FEW_THREADS for each decoder and written scale, which measured no slower; if even that is too many,
    the graph's own thread count comes down. A short video is left as it is."""
    import os
    cores = cores or os.cpu_count() or 8
    inputs = compiled.args.count('-i')
    written, changes = compiled.graph.count('scale='), compiled.graph.count('format=')
    if inputs * DECODER_THREADS + (written + changes) * cores <= THREAD_BUDGET:
        return compiled.args, compiled.graph, []
    args = []
    for arg in compiled.args:
        if arg == '-i':
            args += ['-threads', str(FEW_THREADS)]
        args.append(arg)
    graph = limit_scale_threads(compiled.graph, FEW_THREADS)
    room = THREAD_BUDGET - inputs * (FEW_THREADS + 2) - written * FEW_THREADS
    threads = max(1, min(cores, room // max(1, changes)))
    return args, graph, [] if threads >= cores else ['-filter_complex_threads', str(threads)]


def _render_in_slices(timeline: Timeline, media, audio_asset, target: Path, on_progress, should_cancel, prepared, masks, voices, hardware: bool, ffmpeg: str) -> bool:
    """A long final export in slices side by side (parallel_export); False when it is better made as one graph."""
    import os
    from app.services import parallel_export
    if os.environ.get('KANAA_PARALLEL_EXPORT', '1') == '0':
        return False
    cuts = parallel_export.plan(timeline)
    parts = parallel_export.slices(timeline, cuts) if cuts else None
    if not parts:
        return False
    logger.info('Exporting in %d slices at %s', len(parts), ', '.join(f'{end:.2f}' for _, end, _ in parts[:-1]))

    def render_one(part: Timeline, length: float, path: Path, progress, stop) -> None:
        render_timeline(part, media, audio_asset, path, progress, stop, prepared=prepared, masks=masks, voices=voices, hardware=hardware, window=(0.0, length))

    def mix(folder: Path) -> Path | None:
        compiled = compile_timeline(timeline, media, audio_asset, folder, prepared, masks, voices)
        if not compiled.has_audio:
            return None
        sound = mix_audio(ffmpeg, compiled, folder, should_cancel)
        return normalize_loudness(ffmpeg, compiled, sound, folder, should_cancel) if compiled.normalize_audio else sound

    parallel_export.render(timeline, parts, render_one, mix, ffmpeg, target, on_progress, should_cancel, run_cancellable)
    return True


def render_timeline(timeline: Timeline, media: Callable[[int], MediaFacts], audio_asset: Callable[[str], Path], target: Path,
                    on_progress: Callable[[int], None], should_cancel: Callable[[], bool] = lambda: False, draft: bool = False, prepared: Prepared | None = None, masks: Callable[[MediaFacts, Any], Path] | None = None, voices: Callable[[Path], Path] | None = None, hardware: bool = True,
                    window: tuple[float, float] | None = None, require_gpu: bool = False) -> None:
    """Encode into a private folder, then publish a complete file. A draft is for watching in the editor, so speed comes first.
    window: only that stretch (timeline seconds), silent, for looking at one moment without encoding the whole video."""
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise ValueError('Exporting requires ffmpeg on the server.')
    target.parent.mkdir(parents=True, exist_ok=True)
    if window is None:
        from app.services.gpu_export import try_render
        if try_render(timeline, media, audio_asset, target, on_progress, should_cancel, prepared, masks, voices, hardware, ffmpeg, require_gpu=require_gpu):
            return
    if window is None and not draft and _render_in_slices(timeline, media, audio_asset, target, on_progress, should_cancel, prepared, masks, voices, hardware, ffmpeg):
        return
    if window:
        # Only that moment: a look at minute four should not work through everything before it.
        from app.services import render_window
        timeline, moved = render_window.cut(timeline, window[0], window[1])
        window = (window[0] - moved, window[1] - moved)
        # On the GPU, as the export (AGENTS.md: every feature renders on the GPU); from the moment's own first frame
        # when the timeline could not be cut to it.
        from app.services.gpu_export import try_render
        if try_render(timeline, media, audio_asset, target, on_progress, should_cancel, prepared, masks, voices, hardware, ffmpeg, until=window[1], since=window[0], require_gpu=require_gpu):
            return
    logger.info('Exporting as one graph')
    with tempfile.TemporaryDirectory(prefix='.video-export-', dir=target.parent) as folder:
        folder = Path(folder)
        compiled = compile_timeline(timeline, media, audio_asset, folder, prepared, masks, voices)
        video_args, graph, extra_threads = fit_threads(compiled)
        (folder / 'graph.txt').write_text(graph, encoding='utf-8')
        output = folder / 'output.mp4'
        # Audio is mixed in its own pass: sharing a graph with video let ffmpeg lose the end of a clip's sound.
        audio_input, audio = [], ['-an']
        if compiled.has_audio and window is None:
            mix = mix_audio(ffmpeg, compiled, folder, should_cancel)
            if compiled.normalize_audio and not draft:
                mix = normalize_loudness(ffmpeg, compiled, mix, folder, should_cancel)
            audio_input = ['-i', str(mix)]
            audio = ['-map', f'{video_inputs(compiled)}:a', '-c:a', 'aac', '-b:a', '192k']
        # Hardware encoding (Apple Silicon's Media Engine, Intel Quick Sync, NVENC where available) is several times
        # faster than libx264 at export quality. VideoToolbox takes a bitrate instead of a CRF, so scale it with the
        # frame size. Drafts keep libx264, which is already fast at its low settings.
        short = min(timeline.format.width, timeline.format.height)
        encoder = ['-c:v', 'libx264', *(['-preset', 'veryfast', '-crf', '26', '-g', '15'] if draft else ['-preset', 'fast', '-crf', '20'])]
        if hardware and not draft and _hardware_h264(ffmpeg):
            megabits = {720: 9, 1080: 16, 1440: 28}.get(short, 50 if short >= 2160 else round(short * 0.015))
            encoder = ['-c:v', 'h264_videotoolbox', '-b:v', f'{megabits}M']
        # A window is cut on the output side: ffmpeg still works through the frames before it, but encodes only the window.
        start, end = (max(0.0, window[0]), min(compiled.duration, window[1])) if window else (0.0, compiled.duration)
        if end <= start:
            raise ValueError('Choose a moment inside the video.')
        span = ['-ss', f'{start:.6f}', '-t', f'{end - start:.6f}'] if window else ['-t', f'{compiled.duration:.6f}']
        # The graph goes in a file: a long timeline's graph can exceed the command-line limit.
        args = [ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'error', *video_args, *audio_input, *extra_threads, '-filter_complex_script', str(folder / 'graph.txt'),
                '-map', '[final]', *audio, *span, *encoder, '-pix_fmt', 'yuv420p', *BT709_OUTPUT_ARGS,
                '-map_metadata', '-1', '-movflags', '+faststart', '-progress', 'pipe:1', '-nostats', '-n', str(output)]
        with tempfile.TemporaryFile(mode='w+') as errors:
            process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errors, text=True, cwd=folder)
            last_output = [time.monotonic()]
            seen_output = [False]
            stalled = [False]

            def should_stop() -> bool:
                # Before the first encoded frame ffmpeg can be silently decoding everything ahead of a window (a look):
                # only once output has started does a silence mean the encoder actually stopped.
                limit = STALLED_AFTER_SECONDS if seen_output[0] else NO_OUTPUT_GRACE_SECONDS
                stalled[0] = time.monotonic() - last_output[0] > limit
                return stalled[0] or should_cancel()

            stop_process_when(process, should_stop)
            try:
                assert process.stdout is not None
                for line in process.stdout:
                    last_output[0] = time.monotonic()
                    key, _, value = line.strip().partition('=')
                    if key == 'out_time_us' and value.lstrip('-').isdigit():
                        seen_output[0] = True
                        on_progress(min(99, max(0, int(int(value) / ((end - start) * 1_000_000) * 100))))
                code = process.wait()
                if should_cancel():
                    raise JobCancelled()
                if stalled[0]:
                    raise RuntimeError('Export failed. The encoder stopped responding.')
                if code != 0 or not output.exists() or output.stat().st_size == 0:
                    errors.seek(0)
                    logger.error('Timeline export failed: %s', errors.read()[-1500:].strip())
                    raise RuntimeError('Export failed. The encoder could not process this timeline; see the server log for details.')
                if target.exists():
                    raise RuntimeError('The export destination already exists. Please export again.')
                target.hardlink_to(output)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                if process.stdout is not None:
                    process.stdout.close()


def upgrade_edit_recipe(recipe: dict[str, Any] | None, media_id: int, duration: float, width: int | None, height: int | None) -> dict[str, Any]:
    """Version 1 stored one trimmed clip and global settings. Older recipes stay untouched on disk."""
    if recipe and recipe.get('version') == 2:
        return recipe
    clip = (recipe or {}).get('clips', [{}])[0] if (recipe or {}).get('clips') else {}
    settings = (recipe or {}).get('settings', {})
    item: dict[str, Any] = {
        'id': 'clip-1', 'media_id': clip.get('photo_id', media_id), 'start': 0, 'in': clip.get('in', 0), 'out': clip.get('out') or duration,
        'volume': settings.get('volume', 1), 'muted': settings.get('mute', False),
        'adjust': {key: settings[key] for key in ('rotation', 'flip_horizontal', 'flip_vertical', 'brightness', 'contrast', 'saturation') if key in settings},
    }
    w, h = width or 1920, height or 1080
    if settings.get('rotation') in (90, 270):
        w, h = h, w
    longest = max(w, h)
    if longest > 3840:
        w, h = round(w * 3840 / longest), round(h * 3840 / longest)
    return {'version': 2, 'format': {'width': w - w % 2, 'height': h - h % 2, 'fps': 30},
            'layers': [{'id': 'main', 'kind': 'video', 'name': 'Main', 'magnetic': True, 'items': [item]}]}
