"""The editing timeline, version 2. One document drives preview and export."""
from __future__ import annotations

import math

from typing import Annotated, Dict, List, Literal, Optional, Tuple, Union

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_LAYERS = 8  # Lyric videos carry lights, effects, brand, credits and a person layer; sparse layers cost the preview little.
MAX_ITEMS = 2000  # Captions on a long talk add up.
FONT_NAME = r'^[A-Za-z0-9 ]{1,40}$'
MAX_SCALE = 8  # How big anything may grow...
FLIGHT_SCALE = 60  # ...except a video-inside-text title zooming through its letters (zoom_reveal.py draws it).


def check_size(transform, allowed: float = MAX_SCALE) -> None:
    if transform is not None and any(key.v > allowed for key in transform.keyframes.get('scale', [])):
        raise ValueError(f'Size keyframes must be at most {allowed:g}.')  # A font family name, which can't carry ASS formatting.
Ease = Literal['linear', 'easeOut', 'easeInOut', 'bounce', 'snap']


class Strict(BaseModel):
    model_config = {'allow_inf_nan': False, 'extra': 'forbid', 'populate_by_name': True}


class Format(Strict):
    width: int = Field(default=1080, ge=240, le=3840)
    height: int = Field(default=1920, ge=240, le=3840)
    fps: Literal[24, 25, 30, 50, 60] = 30

    @field_validator('width', 'height')
    @classmethod
    def even(cls, value: int) -> int:
        if value % 2:
            raise ValueError('Frame sizes must be even numbers.')
        return value


class Keyframe(Strict):
    t: float = Field(ge=0)
    v: float
    ease: Ease = 'linear'


class Transform(Strict):
    x: float = 0.5
    y: float = 0.5
    scale: float = Field(default=1, gt=0, le=8)
    opacity: float = Field(default=1, ge=0, le=1)
    rotation: float = Field(default=0, ge=-3600, le=3600)  # Degrees, clockwise.
    # Titles only: leaning back (tilt_x, top away) and turning (tilt_y, right side away), in degrees, in true perspective.
    tilt_x: float = Field(default=0, ge=-80, le=80)
    tilt_y: float = Field(default=0, ge=-80, le=80)
    blur: float = Field(default=0, ge=0, le=0.1)  # Soft focus, a share of the frame height (pictures only; a camera's depth blur).
    keyframes: Dict[Literal['x', 'y', 'scale', 'rotation', 'opacity', 'tilt_x', 'tilt_y', 'blur'], List[Keyframe]] = Field(default_factory=dict)

    @model_validator(mode='after')
    def ordered(self):
        for keys in self.keyframes.values():
            if any(b.t <= a.t for a, b in zip(keys, keys[1:])):
                raise ValueError('Keyframes must be in time order.')
        if any(not 0 <= key.v <= 1 for key in self.keyframes.get('opacity', [])):
            raise ValueError('Opacity keyframes must be between 0 and 1.')
        if any(not 0 <= key.v <= 0.1 for key in self.keyframes.get('blur', [])):
            raise ValueError('Blur keyframes must be between 0 and 0.1.')
        if any(key.v <= 0 or key.v > FLIGHT_SCALE for key in self.keyframes.get('scale', [])):
            raise ValueError(f'Size keyframes must be above 0 and at most {FLIGHT_SCALE}.')
        return self

    @property
    def is_default(self) -> bool:
        return (self.x, self.y, self.scale, self.opacity, self.rotation, self.blur) == (0.5, 0.5, 1, 1, 0, 0) and not self.keyframes


class Adjust(Strict):
    rotation: Literal[0, 90, 180, 270] = 0
    flip_horizontal: bool = False
    flip_vertical: bool = False
    brightness: float = Field(default=1, ge=0.25, le=2)
    contrast: float = Field(default=1, ge=0.25, le=2)
    saturation: float = Field(default=1, ge=0, le=2)
    gamma: float = Field(default=1, ge=0.5, le=2)
    temperature: float = Field(default=1, ge=0.7, le=1.4)  # Warmth: above 1 warms the reds, below 1 cools the blues.
    tint: float = Field(default=1, ge=0.75, le=1.33)  # Green above 1, magenta below.
    fade: float = Field(default=0, ge=0, le=0.6)  # Lifts the blacks toward white, a soft film matte.


class Animation(Strict):
    preset: Literal['fade', 'slide-up', 'slide-down', 'slide-left', 'slide-right', 'zoom', 'pop', 'blur', 'bounce', 'ground-rise', 'blast', 'magic-form', 'magic-vanish', 'particle-form', 'rise-behind', 'push-through',
                    'ink-reveal', 'smoke-reveal', 'ember-reveal', 'reveal', 'soft-edge', 'line', 'chromatic', 'prism', 'echo', 'pop-letters', 'gravity', 'split', 'expand', 'blur-sideways', 'fly-through', 'rapid-zoom', 'fly-reveal', 'fly-through-3d', 'word-rise', 'word-pop', 'word-fade', 'light-write', 'write-on', 'dust', 'shatter',
                    'molten-gold', 'lightning', 'marigold', 'roses', 'jasmine', 'paint', 'wood', 'ink']
    duration: float = Field(default=0.5, ge=0.1, le=3)


class Transition(Strict):
    kind: Literal['crossfade', 'wipe', 'slide', 'zoom', 'flash', 'dip', 'whip', 'circle-open', 'circle-close', 'cross-blur',
                  'spin-in', 'spin-out', 'doorway', 'puzzle-left', 'puzzle-right', 'mosaic', 'ripple', 'cross-zoom',
                  'cube', 'swap', 'page-curl-left', 'page-curl-right', 'shatter', 'portal', 'dream', 'light-wipe', 'split', 'split-screen']
    duration: float = Field(default=0.6, ge=0.1, le=2)
    split_panels: Literal[2,3,4] = 2
    split_direction: Literal['horizontal','vertical','diagonal'] = 'horizontal'
    split_style: Literal['clean','gap','shadow'] = 'clean'
    # Which way a wipe's edge or a slide's pictures travel; none is left. A portal opens on that side; none is the middle.
    # Mirrors Transition in animation.ts.
    direction: Optional[Literal['left', 'right', 'up', 'down']] = None
    # What a dip or flash passes through; none is black for a dip and white for a flash. A portal's light, none is fire; a dream's, none is warm white. Mirrors animation.ts.
    color: Optional[str] = Field(default=None, pattern=r'^#[0-9a-fA-F]{6}$')


class Chroma(Strict):
    """Removes a background colour. Similarity and softness are chroma distances, 0 to about 0.7."""
    color: str = Field(default='#00b140', pattern=r'^#[0-9a-fA-F]{6}$')
    similarity: float = Field(default=0.08, ge=0.001, le=0.5)
    softness: float = Field(default=0.06, ge=0.001, le=0.5)
    spill: float = Field(default=0.5, ge=0, le=1)


class RampPoint(Strict):
    t: float = Field(ge=0, le=1)  # Through the clip's time.
    v: float = Field(ge=0.05, le=10)  # Relative speed; a ramp is scaled to average 1.


class CutoutPick(Strict):
    """Which of the people, or the objects, a cut-out keeps. Numbers are from the clip's list of them; None keeps them all."""
    kind: Literal['people', 'objects', 'land', 'depth']  # land: everything but the sky; depth: everything nearer than `near`.
    ids: Optional[List[int]] = Field(default=None, min_length=1, max_length=6)
    near: Optional[float] = Field(default=None, ge=0.02, le=0.98, allow_inf_nan=False)  # depth: 0 far to 1 near.

    @field_validator('ids')
    @classmethod
    def known(cls, ids):
        if ids is not None and any(not 0 <= number < 6 for number in ids):
            raise ValueError('Pick from the people or objects found.')
        return sorted(set(ids)) if ids is not None else None

    @model_validator(mode='after')
    def whole_land(self):
        if self.kind in ('land', 'depth') and self.ids is not None:
            raise ValueError('The land, or everything nearer than a depth, is kept whole: no numbers.')
        if (self.kind == 'depth') != (self.near is not None):
            raise ValueError('A depth needs how near, and only a depth has one.')
        return self


class FocusPull(Strict):
    """With a blurred background: part way through, the focus moves from who was chosen to `to` (None is all of them).
    `at` is in the clip's source seconds, of the steadied or reversed copy when there is one."""
    to: Optional[List[int]] = Field(default=None, min_length=1, max_length=6)
    at: float = Field(ge=0)
    length: float = Field(default=1, ge=0.2, le=4)


class Crop(Strict):
    """The part of its own picture a clip shows, as shares of it (x0, y0 the top left kept, x1, y1 the bottom right). The
    rest is see-through; the picture keeps its place and size, so a piece moves with the clip (Slice into pieces)."""
    x0: float = Field(default=0, ge=0, le=1)
    y0: float = Field(default=0, ge=0, le=1)
    x1: float = Field(default=1, ge=0, le=1)
    y1: float = Field(default=1, ge=0, le=1)

    @model_validator(mode='after')
    def kept(self):
        if self.x1 - self.x0 < 0.01 or self.y1 - self.y0 < 0.01:
            raise ValueError('A crop must keep some of the picture.')
        return self


class ShapeMask(Strict):
    """Only the part of the frame inside `points` shows, with a soft edge. Points are 0 to 1 across and down the frame."""
    points: List[Tuple[float, float]] = Field(min_length=3, max_length=200)
    feather: float = Field(default=0.004, ge=0, le=0.05)  # Of the frame height.

    @field_validator('points')
    @classmethod
    def inside(cls, points):
        if any(not (-0.1 <= x <= 1.1 and -0.1 <= y <= 1.1) for x, y in points):
            raise ValueError('A shape must stay on the frame.')
        return points


class Freeze3DLink(Strict):
    """A time freeze in 3D: a made video of the camera moving around one frozen moment; what it froze, to remake it."""
    original_media_id: int
    at: float = Field(ge=0)  # Source seconds of the frozen moment.
    move: Literal['orbit-left', 'orbit-right', 'push-in', 'rise'] = 'orbit-right'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning over the preset (look_tune).


class Act(Strict):
    """How the people in a living picture move by themselves (people_moves.py)."""
    style: Literal['eyes', 'gentle', 'beat', 'pull']
    amount: float = Field(default=1, ge=0.3, le=1.6)
    beats: List[Annotated[float, Field(ge=0, le=61)]] = Field(default_factory=list, max_length=400)  # Seconds into the made video.
    holds: List[Tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]]] = Field(default_factory=list, max_length=4)  # Places on what they hold, which stays stiff.
    light: bool = False  # Light goes out from where it strikes.


class LivingShot(Strict):
    """How a living picture is made: a video of the camera moving through a still picture."""
    original_media_id: int
    move: Literal['orbit-right', 'orbit-left', 'push-in', 'pull-out', 'drift-right', 'drift-left', 'rise', 'still'] = 'orbit-right'
    strength: float = Field(default=1, ge=0.3, le=1.6)
    dust: float = Field(default=0, ge=0, le=1)
    mist: float = Field(default=0, ge=0, le=1)
    weather: Literal['none', 'rain', 'snow', 'petals', 'leaves', 'fireflies', 'glitter'] = 'none'  # Behind and in front of the people.
    weather_amount: float = Field(default=0, ge=0, le=1)
    to_dust: Literal['none', 'away', 'away-gold', 'form', 'form-gold'] = 'none'  # The people turn to dust, or form out of it.
    energy: Literal['none', 'ribbons-gold', 'ribbons-blue', 'ribbons-rose', 'ribbons-fire', 'energy-gold', 'energy-blue', 'energy-rose', 'energy-fire'] = 'none'  # Light trails circling the people, or energy along their outline.
    day: Literal['none', 'to-night', 'night', 'to-day', 'alive'] = 'none'  # Evening falls over the picture, it is night, or morning comes.
    who: List[Tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]]] = Field(default_factory=list, max_length=8)  # Places on the people the dust and the light are for; empty: all of them.
    act: Optional[Act] = None


class Flight(Strict):
    """The camera flies on into the next picture at the end of a living one (fly_through.py). It is drawn into this
    picture's own video, so it says what the next clip was when it was made; flights.ts makes it again when that changes."""
    next: LivingShot  # How the next clip's video was made,
    length: float = Field(ge=0.5, le=61)  # and how long that is.
    at: float = Field(ge=0)  # Where in this video the next clip takes over,
    begin: float = Field(ge=0)  # and where in the next video that is.
    lasts: float = Field(ge=0.4, le=3)
    speed: float = Field(default=1, gt=0, le=4)  # How fast the next clip plays, against this one.
    place: List[float] = Field(min_length=3, max_length=3)  # This picture's pixel p is the next one's p · [0] + ([1], [2]).
    view: List[float] = Field(min_length=4, max_length=4)  # The part of this picture that shows: left, top, right, bottom, as shares.


class LivingLink(LivingShot):
    """A clip that is a living picture; what it was, so Remove puts it back."""
    fly: Optional[Flight] = None


class SequenceName(Strict):
    label: str = Field(default='', max_length=40)
    name: str = Field(min_length=1, max_length=80)


class SequenceLink(Strict):
    """A clip that is a movie title sequence (title_sequence_service.py): its words, so it can be made again."""
    title: str = Field(min_length=1, max_length=80)
    roles: List[SequenceName] = Field(default_factory=list, max_length=24)
    style: Literal['gold', 'moon', 'ember'] = 'gold'


class GalleryLink(Strict):
    """A clip that is a memory gallery (memory_gallery_service.py), a storybook (storybook_service.py; its styles are
    classic, wedding and playful) or scenes in the letters of a title (letter_film_service.py: red, gold and silver): its
    photos in order, their captions and its words, so it can be made again."""
    photos: List[int] = Field(min_length=3, max_length=40)
    words: str = Field(default='', max_length=80)
    style: Literal['lamps', 'moon', 'rose', 'classic', 'wedding', 'playful', 'red', 'gold', 'silver'] = 'lamps'
    captions: List[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=20)  # Handwritten under each photo, '' for none.
    beats: Optional[List[Annotated[float, Field(ge=0, le=60)]]] = Field(default=None, max_length=80)  # In the letters: the song's, from its start.
    hold: Optional[float] = Field(default=None, ge=1, le=30)  # In the letters: seconds the title stays.
    back: Optional[float] = Field(default=None, ge=2.6, le=12)  # In the letters: seconds the camera takes to draw back.
    over: Optional[int] = None  # In the letters: a picture with a clear ground, a portrait, painted on the wall meanwhile.
    printed: Optional[bool] = None  # In the letters: the scenes on the wall are photos with a white border.

    @model_validator(mode='after')
    def _fits(self):
        if self.style not in ('red', 'gold', 'silver') and len(self.photos) > 20:
            raise ValueError('up to 20 photos')
        return self


class SkyLink(Strict):
    """A clip under a new sky (Sky swap): a made copy of its part; what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    sky: Literal['sunset', 'night', 'storm', 'blue']
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning over the preset (look_tune).


class HalationLink(Strict):
    """A clip with film halation (a made copy of its part); what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['subtle', 'classic', 'dreamy'] = 'classic'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)


class ShakeLink(Strict):
    """A clip with handheld camera shake (a made copy of its part); what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['docu', 'float', 'impact', 'beat'] = 'docu'
    hits: Optional[List[float]] = Field(default=None, max_length=600)  # On the beat: the beats, seconds into the part.
    steadied: bool = False  # The clip had Steady on before the shake; turned back on when the shake is taken off.
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)


class WeaveLink(Strict):
    """A clip with film gate weave (a made copy of its part); what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['subtle', 'classic', 'worn'] = 'classic'
    steadied: bool = False  # The clip had Steady on before the weave; turned back on when the weave is taken off.
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)


class BreathingLink(Strict):
    """A clip with lens breathing (a made copy of its part); what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['subtle', 'classic', 'deep'] = 'classic'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)


class MagicLink(Strict):
    """A video with movie magic (video_magic_service, a made copy of its part): weather in its depth, light round somebody, or
    people turned to dust; what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    weather: Literal['none', 'rain', 'snow', 'petals', 'leaves', 'fireflies', 'glitter'] = 'none'
    amount: float = Field(default=0.5, ge=0, le=1)
    energy: Literal['none', 'ribbons-gold', 'ribbons-blue', 'ribbons-rose', 'ribbons-fire', 'energy-gold', 'energy-blue', 'energy-rose', 'energy-fire'] = 'none'
    to_dust: Literal['none', 'away', 'away-gold', 'away-ring', 'form', 'form-gold', 'form-ring'] = 'none'
    place: Optional[tuple[int, float]] = None  # What is seen through the ring of a teleport: a photo, or a video and a moment in it.
    freeze: Optional[tuple[float, float]] = None  # Time stands still round them: when it stops (seconds into the source), and for how long.
    # Whom the light and the dust are for: a place on each of them, [seconds into the source, x, y] (people_apart). None: the largest group.
    who: Optional[list[tuple[float, float, float]]] = Field(default=None, max_length=8)


class BlurLink(Strict):
    """A clip with real motion blur (a made copy of its part); what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['natural', 'dreamy', 'action'] = 'natural'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning (look_tune).


class MatchLink(Strict):
    """A clip in the colour of another (shot-to-shot colour match): a made copy of its part; the shot it was matched to;
    and what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    reference_media_id: int
    reference_in: float = Field(ge=0)
    reference_out: float = Field(gt=0)
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning (look_tune).


class RaysLink(Strict):
    """A clip with god rays (a made copy of its part); what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['soft', 'strong', 'dusty'] = 'soft'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning over the preset (look_tune).


class NightLink(Strict):
    """A clip turned to night (Day for night): a made copy of its part; what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    mood: Literal['moonlit', 'dark'] = 'moonlit'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning over the preset (look_tune).


class AtmosphereLink(Strict):
    """A clip with air laid in (Atmosphere from depth): a made copy of its part; what it was, so Remove puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['mist', 'sunset', 'rain', 'low-fog']
    strength: Literal['light', 'medium', 'heavy'] = 'medium'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning over the preset (look_tune).


class LensLink(Strict):
    """A clip shown through the Cinematic lens: a made copy of its part; what it was, so Remove lens puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    preset: Literal['portrait', 'dreamy', 'rack-out', 'rack-in']
    strength: Literal['soft', 'medium', 'strong'] = 'medium'
    tune: Optional[Dict[str, float]] = Field(default=None, max_length=8)  # Fine-tuning over the preset (look_tune).


class SlowLink(Strict):
    """A clip in Smooth slow motion: a made, slowed copy of its part; what it was, so Normal speed puts it back."""
    original_media_id: int
    original_in: float = Field(ge=0)
    original_out: float = Field(gt=0)
    factor: Literal[2, 4, 8]


class PopoutLink(Strict):
    """A Pop-out (3D) clip shows a filled background, its person on a layer above: what it was before, so it can go back."""
    original_media_id: int
    person_clip_id: str = Field(min_length=1, max_length=64)
    original_transform: Optional[Transform] = None
    softened: bool = False  # Video pop-out dimmed the scene behind the person; removing it puts `original_adjust` back.
    original_adjust: Optional[Adjust] = None


class Composite(Strict):
    """How a keyed or cut-out clip sits on what is behind it. Same numbers in the preview shader and the export."""
    choke: float = Field(default=0, ge=0, le=0.9)          # Tightens the edge: alpha below this goes, the rest is stretched.
    wrap: float = Field(default=0, ge=0, le=1)             # Light wrap: the background's blurred light over the edge.
    match: float = Field(default=0, ge=0, le=1)            # How far toward match_gain the clip's colour goes.
    match_gain: Optional[Tuple[float, float, float]] = None  # Red, green, blue gains measured against the background.

    @field_validator('match_gain')
    @classmethod
    def sensible(cls, gain):
        if gain is not None and any(not (0.4 <= value <= 2.5) for value in gain):
            raise ValueError('Colour match gains must be between 0.4 and 2.5.')
        return gain


class OldFilm(Strict):
    """Clip-level distressed film stock. Values are strengths from off to strong."""
    intensity: float = Field(default=0.65, ge=0, le=1)
    grain: float = Field(default=0.55, ge=0, le=1)
    scratches: float = Field(default=0.45, ge=0, le=1)
    dust: float = Field(default=0.35, ge=0, le=1)
    weave: float = Field(default=0.25, ge=0, le=1)


class SignalDamage(Strict):
    mode: Literal['glitch', 'vhs'] = 'glitch'
    intensity: float = Field(default=0.6, ge=0, le=1)
    rgb_split: float = Field(default=0.5, ge=0, le=1)
    jitter: float = Field(default=0.45, ge=0, le=1)
    scanlines: float = Field(default=0.35, ge=0, le=1)
    noise: float = Field(default=0.3, ge=0, le=1)


class LensSurface(Strict):
    mode: Literal['dirt', 'raindrops'] = 'raindrops'
    intensity: float = Field(default=0.6, ge=0, le=1)
    amount: float = Field(default=0.5, ge=0, le=1)
    refraction: float = Field(default=0.55, ge=0, le=1)
    softness: float = Field(default=0.4, ge=0, le=1)


class ColourSplash(Strict):
    color: str = Field(default='#d52836', pattern=r'^#[0-9a-fA-F]{6}$')
    intensity: float = Field(default=1, ge=0, le=1)
    tolerance: float = Field(default=0.12, ge=0.01, le=0.5)
    softness: float = Field(default=0.08, ge=0.001, le=0.3)


class Wheel(Strict):
    hue: float = Field(default=0, ge=0, le=360)
    amount: float = Field(default=0, ge=0, le=1)
    brightness: float = Field(default=0, ge=-1, le=1)


class ColourWheels(Strict):
    """Shadows, midtones and highlights (lift, gamma, gain), after the look and adjustments. See colour_wheels.py."""
    shadows: Wheel = Field(default_factory=Wheel)
    midtones: Wheel = Field(default_factory=Wheel)
    highlights: Wheel = Field(default_factory=Wheel)


class DreamyGlow(Strict):
    intensity: float = Field(default=0.45, ge=0, le=1)
    softness: float = Field(default=0.5, ge=0, le=1)
    warmth: float = Field(default=0.2, ge=0, le=1)


class BeatPulse(Strict):
    strength: float = Field(default=0.6, ge=0, le=1)
    size: float = Field(default=0.04, ge=0.005, le=0.15)
    bpm: float = Field(default=120, ge=30, le=300)
    offset: float = Field(default=0, ge=0, le=60)


class ToneGrade(Strict):
    """Duotone maps dark to `shadow` and light to `highlight`; split-tone tints shadows and highlights of the real colours."""
    mode: Literal['duotone', 'split'] = 'split'
    shadow: str = Field(default='#1f6f78', pattern=r'^#[0-9a-fA-F]{6}$')
    highlight: str = Field(default='#f2a541', pattern=r'^#[0-9a-fA-F]{6}$')
    balance: float = Field(default=0.5, ge=0, le=1)
    intensity: float = Field(default=0.7, ge=0, le=1)


class Mirror(Strict):
    mode: Literal['left', 'top', 'quad', 'kaleido'] = 'left'
    segments: int = Field(default=6, ge=3, le=12)
    angle: float = Field(default=0, ge=-180, le=180)


class ZoomBlur(Strict):
    intensity: float = Field(default=0.5, ge=0, le=1)
    center_x: float = Field(default=0.5, ge=0, le=1)
    center_y: float = Field(default=0.5, ge=0, le=1)


class TiltShift(Strict):
    focus_y: float = Field(default=0.55, ge=0, le=1)
    band: float = Field(default=0.22, ge=0.02, le=0.8)
    blur: float = Field(default=0.6, ge=0, le=1)
    saturation: float = Field(default=0.35, ge=0, le=1)


class Echo(Strict):
    """Echo blends the last few frames; smear keeps bright parts lingering, like light trails."""
    mode: Literal['echo', 'smear'] = 'echo'
    trails: int = Field(default=4, ge=2, le=8)
    decay: float = Field(default=0.6, ge=0.2, le=0.95)


class Clip(Strict):
    """A video or photo on a video layer. `in` and `out` are source seconds, `start` timeline seconds."""
    id: str = Field(min_length=1, max_length=64)
    # What the clip is for, shown on it in the timeline; none shows the file's name. The export ignores it.
    name: Optional[str] = Field(default=None, max_length=80)
    # Settings this item sets for itself, over its layer's style (Layer.style). Names of the item's own fields.
    own: List[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=80)
    media_id: int
    start: float = Field(ge=0)
    in_: float = Field(default=0, ge=0, alias='in')
    out: float = Field(gt=0)
    speed: float = Field(default=1, ge=0.05, le=20)  # Wider than the slider: halves of a split ramp need it.
    volume: float = Field(default=1, ge=0, le=2)
    muted: bool = False
    enabled: bool = True  # An inactive multicam angle stays timed on the timeline but is absent from preview and export.
    fade_in: float = Field(default=0, ge=0)
    fade_out: float = Field(default=0, ge=0)
    transform: Transform = Field(default_factory=Transform)
    adjust: Adjust = Field(default_factory=Adjust)
    frame_locked: bool = True  # Prevents accidental position, size, and rotation changes in the editor.
    enter: Optional[Animation] = None
    exit: Optional[Animation] = None
    transition_in: Optional[Transition] = None
    look: Literal['none', 'warm', 'cool', 'mono', 'vivid', 'film'] = 'none'
    old_film: Optional[OldFilm] = None
    signal_damage: Optional[SignalDamage] = None
    lens_surface: Optional[LensSurface] = None
    colour_splash: Optional[ColourSplash] = None
    dreamy_glow: Optional[DreamyGlow] = None
    wheels: Optional[ColourWheels] = None
    audio_presets: List[Literal['remove-rumble', 'clearer-voice', 'warmer-music', 'even-out']] = Field(default_factory=list, max_length=4)  # audio_presets.py
    beat_pulse: Optional[BeatPulse] = None
    tone_grade: Optional[ToneGrade] = None
    mirror: Optional[Mirror] = None
    zoom_blur: Optional[ZoomBlur] = None
    tilt_shift: Optional[TiltShift] = None
    echo: Optional[Echo] = None  # Export blends frames inline; the preview plays a prepared copy made the same way.
    chroma: Optional[Chroma] = None
    freeze: Optional[float] = Field(default=None, ge=0)  # Source seconds of the frame held for the whole clip.
    reverse: bool = False  # Plays in..out backwards, without sound.
    stabilise: bool = False  # Uses the steadied copy, slightly zoomed in.
    ramp: Optional[List[RampPoint]] = Field(default=None, max_length=20)  # Speed through the clip, without sound.
    cutout: Optional[Literal['remove', 'blur']] = None  # The person's background, removed or blurred.
    cutout_pick: Optional[CutoutPick] = None  # Only these people, or these objects, stay (remove) or stay sharp (blur).
    depth_gap: Literal[0, 1, 2, 3, 4, 5] = 0  # Extra clear space around a foreground used to hide a title behind it.
    blur_amount: Literal['subtle', 'medium', 'strong'] = 'medium'  # How soft the background goes, with blur.
    focus_pull: Optional[FocusPull] = None  # With blur: the focus moves to someone else part way through.
    bypass: Optional[List[Literal['look', 'colour', 'old_film', 'signal_damage', 'lens_surface', 'colour_splash', 'dreamy_glow', 'beat_pulse', 'tone_grade', 'mirror', 'zoom_blur', 'tilt_shift', 'echo', 'background', 'green_screen', 'steady', 'reverse', 'speed_effect', 'motion', 'enter_exit', 'transition', 'clean_voice']]] = Field(default=None, max_length=22)  # Effects switched off, their settings kept.
    clean_voice: bool = False  # Its sound plays from the cleaned copy.
    shape_mask: Optional[ShapeMask] = None  # Shows only part of the frame, to put a title behind scenery.
    crop: Optional[Crop] = None  # The part of its picture it shows (Crop).
    stretch: float = Field(default=1, ge=0.1, le=10, allow_inf_nan=False)  # Width against height: 1 keeps the picture's shape, more is wider. Before it is fitted.
    popout: Optional[PopoutLink] = None  # Set by Pop-out (3D); Remove pop-out puts the original picture back.
    lens: Optional[LensLink] = None  # Shown through the Cinematic lens (a made copy).
    freeze3d: Optional[Freeze3DLink] = None  # A time freeze in 3D (a made video of the camera moving around it).
    title_sequence: Optional[SequenceLink] = None  # The names in the air over the opening (a made video).
    gallery: Optional[GalleryLink] = None  # Photos hanging in the night air, a camera flying past them (a made video).
    living: Optional[LivingLink] = None  # A living picture (a made video of the camera moving through a still).
    atmosphere: Optional[AtmosphereLink] = None
    magic: Optional[MagicLink] = None  # Weather, light or dust in a video (a made copy).
    halation: Optional[HalationLink] = None  # Film halation (a made copy).
    shake: Optional[ShakeLink] = None  # Handheld camera shake (a made copy).
    weave: Optional[WeaveLink] = None  # Film gate weave (a made copy).
    breathing: Optional[BreathingLink] = None  # Lens breathing (a made copy).
    motion_blur: Optional[BlurLink] = None  # Real motion blur (a made copy).
    colour_match: Optional[MatchLink] = None  # In the colour of another shot (a made copy).
    rays: Optional[RaysLink] = None  # God rays (a made copy).
    night: Optional[NightLink] = None  # Day for night (a made copy).
    new_sky: Optional[SkyLink] = None  # A new sky laid in, the land relit (a made copy).  # Mist, haze or fog laid in by distance (a made copy).
    slowmo: Optional[SlowLink] = None  # Smooth slow motion (a made copy).
    composite: Optional[Composite] = None  # Edge tightening, light wrap and colour match for a keyed or cut-out clip.

    @model_validator(mode='after')
    def valid_range(self):
        if self.out <= self.in_:
            raise ValueError('A clip must end after it starts.')
        check_size(self.transform)
        if any(move and move.preset in ('fly-reveal', 'fly-through-3d') for move in (self.enter, self.exit)):
            raise ValueError('Letter-window reveals are for titles only.')
        if self.ramp is not None and (len(self.ramp) < 2 or self.ramp[0].t != 0 or self.ramp[-1].t != 1 or any(b.t <= a.t for a, b in zip(self.ramp, self.ramp[1:]))):
            raise ValueError('A speed ramp must run from the start of the clip to its end.')
        if self.cutout_pick is not None and self.cutout is None:
            raise ValueError('Choosing who stays needs the background removed or blurred.')
        if self.focus_pull is not None and self.cutout != 'blur':
            raise ValueError('A focus pull needs the background blurred.')
        return self

    @property
    def length(self) -> float:
        return (self.out - self.in_) / self.speed


class TitleDepth(Strict):
    """Extruded letters: copies stepping back into the scene, shaded darker towards the back."""
    amount: float = Field(default=0.5, ge=0, le=4)  # Up to 400%: very deep letters.
    color: str = Field(default='#6b4a1f', pattern=r'^#[0-9a-fA-F]{6}$')  # The sides of the letters.
    light: float = Field(default=0.55, ge=0, le=1)  # How much the sides catch the light.
    material: Optional[Literal['gold', 'chrome', 'stone', 'neon', 'glass']] = None
    bevel: float = Field(default=0, ge=0, le=1)
    shine: float = Field(default=0, ge=0, le=1)
    sweep: bool = False
    sweep_peak: Optional[float] = Field(default=None, ge=0)  # Seconds from the title start.
    angle: float = Field(default=24.44, ge=-180, le=180)  # Extrusion direction: degrees from straight-down towards the right.


class KeepClear(Strict):
    """The title moves aside so no person comes within `gap` of its letters (frame heights). The move itself is ordinary
    x/y keyframes; this only remembers the settings and the position keys from before, so it can be redone or removed."""
    gap: float = Field(default=0.04, ge=0, le=0.15)
    direction: Literal['auto', 'up', 'down', 'left', 'right', 'side'] = 'auto'  # side: left or right, whichever is shorter.
    max_move: float = Field(default=0.35, ge=0.02, le=0.8)  # Frame heights (up/down) or widths (left/right).
    who: Optional[CutoutPick] = None  # The people kept clear of; None: everyone.
    x: float = 0.5  # The position and keys before the move.
    y: float = 0.5
    x_keys: Optional[List[Keyframe]] = Field(default=None, max_length=2000)
    y_keys: Optional[List[Keyframe]] = Field(default=None, max_length=2000)


class Karaoke(Strict):
    """Words light up as they are sung: `words` holds when each word starts, in the title's own seconds."""
    color: str = Field(default='#ffd54a', pattern=r'^#[0-9a-fA-F]{6}$')
    words: List[float] = Field(default_factory=list, max_length=200)
    # The sung word glows in `color`, as strongly as the song is loud: `levels` holds 0..GLOW_LEVELS-1, GLOW_RATE a
    # second through the title (karaoke_states). Empty: a steady glow.
    glow: bool = False
    levels: List[Annotated[int, Field(ge=0, le=2)]] = Field(default_factory=list, max_length=6000)

    @model_validator(mode='after')
    def ordered(self):
        if any(b < a for a, b in zip(self.words, self.words[1:])):
            raise ValueError('Karaoke word times must not go backwards.')
        return self


class StayWith(Strict):
    """The title stays with moving people: it keeps its distance from them and grows as they come nearer. The move is
    ordinary x, y and size keyframes; this remembers the moment it was set at and the position, size and keys from before."""
    at: float = Field(ge=0)  # The title's own seconds.
    x: float = 0.5
    y: float = 0.5
    scale: float = Field(default=1, gt=0)
    x_keys: Optional[List[Keyframe]] = Field(default=None, max_length=2000)
    y_keys: Optional[List[Keyframe]] = Field(default=None, max_length=2000)
    scale_keys: Optional[List[Keyframe]] = Field(default=None, max_length=2000)


class BeforeDepth(Strict):
    """A lyric line as it was before Cinematic depth, so Off puts it back."""
    transform: Transform = Field(default_factory=Transform)
    enter: Optional[Animation] = None
    exit: Optional[Animation] = None
    position: Literal['top', 'center', 'bottom'] = 'bottom'
    own: List[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=80)


class LyricDepth(Strict):
    """Cinematic depth (lyric_depth.py): the line comes from behind the person or from in front of the camera. How it moves
    is ordinary keys, entrance and exit; this remembers which way it comes and what it was before."""
    way: Literal['behind', 'front']
    before: BeforeDepth


class TitlePin(Strict):
    """Locks the title to the scene in a clip: it keeps its place in the world as that clip's camera moves."""
    clip_id: str = Field(min_length=1, max_length=64)
    at: float = Field(ge=0)  # Timeline seconds where the title is placed as it is drawn.
    # Placed in the scene: the spot it sits on (x, y of the source picture, 0..1) and what kind of surface that is. The
    # track then follows that surface only: floor and wall in perspective, upright and sky only panning and turning.
    region: Optional[Tuple[float, float]] = None
    surface: Optional[Literal['floor', 'wall', 'upright', 'sky']] = None


class ChartRow(Strict):
    label: str = Field(min_length=1, max_length=60)
    value: float = Field(ge=-1_000_000_000_000, le=1_000_000_000_000)


class TimelinePoint(Strict):
    date: str = Field(min_length=1, max_length=120)
    label: str = Field(default='', max_length=300)


class MapPlace(Strict):
    name:str=Field(min_length=1,max_length=120)
    lat:float=Field(ge=-85,le=85,allow_inf_nan=False)
    lon:float=Field(ge=-180,le=180,allow_inf_nan=False)


class DiagramNode(Strict):
    """A box in a diagram: its words, where its middle sits in the graphic (shares of the graphic's own area), its
    size, its shape, and the step it appears in."""
    id: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    sub: Optional[str] = Field(default=None, max_length=60)  # A smaller second line: a region, a role, a type.
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(default=0.22, ge=0.06, le=1)
    h: float = Field(default=0.14, ge=0.06, le=1)
    shape: Literal['box', 'round', 'cylinder', 'cloud', 'person', 'tile', 'brick', 'puzzle'] = 'box'  # tile: a big icon above the words (architecture diagrams); brick: a toy building brick in its colour that drops in and snaps on; puzzle: a jigsaw piece that slides in and locks onto the piece on its left.
    step: int = Field(default=0, ge=0, le=7)
    icon: Optional[Literal['database', 'lock', 'shield', 'cloud', 'key', 'user', 'clock', 'server', 'layers', 'bolt', 'gear', 'chart', 'share', 'search', 'snowflake', 'globe', 'money', 'code', 'table', 'warehouse', 'stream', 'task', 'pipe', 'stage', 'bucket', 'queue', 'api', 'function', 'container', 'ai', 'dashboard', 'laptop', 'file', 'network', 'sync', 'firewall', 'mobile', 'mail', 'agent', 'llm', 'tool', 'memory', 'vector-store', 'retrieval', 'mcp', 'guardrail', 'prompt', 'orchestrator', 'human-review', 'evaluation', 'embedding']] = None  # A line icon beside the words.
    # An official cloud icon in its own colours (aws:lambda, azure:openai, gcp:bigquery), in the icon's place; the line
    # icon is used when the pack is not on this Mac. See cloud_icon_service.find.
    logo: Optional[str] = Field(default=None, pattern=r'^(aws|gcp|azure):[a-z0-9][a-z0-9-]{0,80}$')
    color: Optional[str] = Field(default=None, pattern=r'^#[0-9a-fA-F]{6}$')  # Floating cards: the box's own colour.
    badge: Optional[str] = Field(default=None, min_length=1, max_length=2)  # A letter or number in a filled circle, in the icon's place (quiz options).
    label_size: Optional[int] = Field(default=None, ge=8, le=120)  # The label at one fixed size (px at 1080p): wraps to two lines, never shrinks.
    # Ruling out and revealing (a quiz answer, a design choice): from resolve_step a 'wrong' box fades with a cross and
    # resolve_note as its reason; a 'right' box turns green and glows.
    resolve: Optional[Literal['wrong', 'right']] = None
    resolve_step: Optional[int] = Field(default=None, ge=0, le=7)
    resolve_note: Optional[str] = Field(default=None, max_length=40)

    @model_validator(mode='after')
    def resolve_has_step(self):
        if (self.resolve is None) != (self.resolve_step is None):
            raise ValueError('A box that is ruled out or revealed needs both resolve and resolve_step.')
        return self


class DiagramEdge(Strict):
    """An arrow between two boxes: drawn on in its step; `flow` sends data along it as moving dots."""
    source: str = Field(min_length=1, max_length=40)
    target: str = Field(min_length=1, max_length=40)
    label: Optional[str] = Field(default=None, max_length=50)
    step: int = Field(default=0, ge=0, le=7)
    flow: bool = False
    dashed: bool = False
    both: bool = False  # Arrowheads at both ends.
    route: Literal['straight', 'elbow'] = 'straight'  # elbow: across, then down or up, then across (architecture diagrams).


class DiagramGroup(Strict):
    """A labelled boundary behind boxes (a cloud region, an account, a VPC), placed like a box and shown from its step."""
    id: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=40)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(ge=0.06, le=1)
    h: float = Field(ge=0.06, le=1)
    step: int = Field(default=0, ge=0, le=7)
    icon: Optional[Literal['database', 'lock', 'shield', 'cloud', 'key', 'user', 'clock', 'server', 'layers', 'bolt', 'gear', 'chart', 'share', 'search', 'snowflake', 'globe', 'money', 'code', 'table', 'warehouse', 'stream', 'task', 'pipe', 'stage', 'bucket', 'queue', 'api', 'function', 'container', 'ai', 'dashboard', 'laptop', 'file', 'network', 'sync', 'firewall', 'mobile', 'mail', 'agent', 'llm', 'tool', 'memory', 'vector-store', 'retrieval', 'mcp', 'guardrail', 'prompt', 'orchestrator', 'human-review', 'evaluation', 'embedding']] = None
    logo: Optional[str] = Field(default=None, pattern=r'^(aws|gcp|azure):[a-z0-9][a-z0-9-]{0,80}$')  # e.g. aws:group-region.
    color: Optional[str] = Field(default=None, pattern=r'^#[0-9a-fA-F]{6}$')
    dashed: bool = True


class CodeResult(Strict):
    """What the code returns, shown as a table under it after the last step; highlight_rows are tinted (rows that changed)."""
    columns: List[Annotated[str, Field(min_length=1, max_length=24)]] = Field(min_length=1, max_length=5)
    rows: List[List[Annotated[str, Field(max_length=28)]]] = Field(min_length=1, max_length=6)
    highlight_rows: Optional[List[Annotated[int, Field(ge=0, le=5)]]] = Field(default=None, max_length=6)

    @model_validator(mode='after')
    def rows_fit(self):
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError('Each result row needs one value per column.')
        return self


class ExplainerGraphic(Strict):
    """Editable explainer artwork; every coordinate is a share of the output frame."""
    kind: Literal['arrow-straight', 'arrow-curved', 'circle', 'box', 'callout', 'spotlight', 'backlight', 'outline', 'lower-third', 'count-up', 'chapter-card', 'bar-chart', 'line-chart', 'pie-chart', 'step-list', 'timeline-bar', 'icon', 'compare-divider', 'map', 'source', 'visualizer', 'diagram', 'code', 'doodle', 'birds']
    style: Literal['clean', 'hand-drawn', 'neon', 'documentary', 'dark-band', 'bold-colour', 'chalkboard', 'whiteboard', 'warm-paper', 'cards'] = 'clean'
    from_: Tuple[float, float] = Field(alias='from')
    to: Tuple[float, float]
    width: float = Field(default=0.24, ge=0.03, le=1)
    height: float = Field(default=0.18, ge=0.03, le=1)
    line_width: float = Field(default=0.006, ge=0.001, le=0.04)
    # Spotlight: how dark the rest of the frame goes. Backlight: how strong its glow is.
    dim: float = Field(default=0.6, ge=0.1, le=0.95)
    # Glow outline: the object's edge, found once by Click to choose, as frame shares around `to`.
    shape: Optional[List[Tuple[float, float]]] = Field(default=None, min_length=3, max_length=200)
    role: Optional[str] = Field(default=None, max_length=160)
    count_from: int = Field(default=0, ge=-999_999_999_999, le=999_999_999_999)
    count_to: int = Field(default=2000, ge=-999_999_999_999, le=999_999_999_999)
    label: Optional[str] = Field(default=None, max_length=120)
    prefix: str = Field(default='', max_length=20)
    suffix: str = Field(default='', max_length=20)
    indian_grouping: bool = False
    tamil_numerals: bool = False
    card_mode: Literal['full', 'corner'] = 'full'
    data: Optional[List[ChartRow]] = None
    chart_orientation: Literal['horizontal', 'vertical'] = 'horizontal'
    highlight_index: Optional[int] = Field(default=None, ge=0, le=11)
    show_values: bool = True
    donut: bool = False
    steps: Optional[List[Annotated[str, Field(min_length=1, max_length=300)]]] = Field(default=None, min_length=2, max_length=8)
    step_times: Optional[List[Annotated[float, Field(ge=0, allow_inf_nan=False)]]] = Field(default=None, max_length=8)
    step_bullets: bool = False
    highlight_current: bool = True
    points: Optional[List[TimelinePoint]] = Field(default=None, min_length=2, max_length=8)
    timeline_vertical: bool = False
    icon: Literal['bag','tag','calendar','plate','record','headphones','quote','scoreboard','trophy', 'pin', 'warning', 'tick', 'cross', 'question', 'star', 'heart', 'trend-up', 'trend-down', 'database', 'lock', 'shield', 'cloud', 'key', 'user', 'clock', 'server', 'layers', 'bolt', 'gear', 'chart', 'share', 'search', 'snowflake', 'globe', 'money', 'code', 'table', 'warehouse', 'stream', 'task', 'pipe', 'stage', 'bucket', 'queue', 'api', 'function', 'container', 'ai', 'dashboard', 'laptop', 'file', 'network', 'sync', 'firewall', 'mobile', 'mail'] = 'pin'
    icon_badge: bool = False
    # Hand-drawn marks and flying birds (doodle_graphics); `colors` are taken in turn by their parts, else the item's own.
    doodle: Optional[Literal['note', 'notes', 'pair', 'heart', 'hearts', 'love', 'sparkle', 'sparkles', 'burst', 'ring', 'strum', 'swirl', 'coil', 'drops',
                             'puff', 'idea', 'waves', 'shiver', 'swoosh', 'wow', 'what', 'boom', 'stitches', 'arrow']] = None
    birds: Optional[int] = Field(default=None, ge=1, le=6)
    bird: Optional[Literal['bird', 'egret', 'butterfly', 'bee']] = None  # None is a small coloured bird.
    facing: Literal['right', 'left'] = 'right'
    from_above: bool = False
    colors: Optional[List[Annotated[str, Field(pattern=r'^#[0-9a-fA-F]{6}$')]]] = Field(default=None, min_length=1, max_length=8)
    # Before / after split: the divider and labels are drawn here; `compare_clip` (an overlay clip) shows only to its right.
    compare_clip: Optional[str] = Field(default=None, min_length=1, max_length=64)
    # Music visualizer: the song's loudness, baked when the graphic is added (one amplitude 0..1 per state).
    values: Optional[List[Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]]] = Field(default=None, max_length=600)
    viz_bars: int = Field(default=48, ge=8, le=96)
    viz_mode: Literal['bars', 'mirror', 'wave'] = 'bars'
    split_from: float = Field(default=1.0, ge=0, le=1)   # Divider position across the frame when the clip starts.
    split_to: float = Field(default=.5, ge=0, le=1)      # Where it settles.
    split_delay: float = Field(default=.3, ge=0, le=60, allow_inf_nan=False)
    split_move: float = Field(default=1.2, gt=0, le=10, allow_inf_nan=False)
    before_label: str = Field(default='முன்', max_length=40)
    after_label: str = Field(default='பின்', max_length=40)
    comparison_labels: Optional[dict[str, Annotated[str, Field(min_length=1, max_length=60)]]] = Field(default=None, max_length=12)
    spread_step: Optional[int] = Field(default=None, ge=0, le=7)  # Space a row of tiles apart on this beat.
    # Diagram: boxes and arrows that build up step by step (step_times give when each step starts).
    diagram_nodes: Optional[List[DiagramNode]] = Field(default=None, min_length=1, max_length=12)
    diagram_edges: Optional[List[DiagramEdge]] = Field(default=None, max_length=16)
    diagram_groups: Optional[List[DiagramGroup]] = Field(default=None, max_length=6)
    # Diagram and code: earlier steps dim to this brightness while the current one is explained (0.45 is a good start);
    # focus_release adds a last step that lights everything again.
    focus_dim: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    focus_release: bool = False
    # Set only by a look at one moment (render_window): how far into its own clock the graphic begins.
    clock_offset: float = Field(default=0, ge=0, le=86400, allow_inf_nan=False)
    # Code: lines typed in step by step in an editor window, with syntax colours; code_steps = lines shown after each step.
    code_lines: Optional[List[Annotated[str, Field(max_length=100)]]] = Field(default=None, min_length=1, max_length=24)
    code_language: Literal['sql', 'python', 'bash', 'json', 'yaml', 'text'] = 'sql'
    code_steps: Optional[List[Annotated[int, Field(ge=1, le=24)]]] = Field(default=None, max_length=8)
    code_title: Optional[str] = Field(default=None, max_length=60)
    code_result: Optional[CodeResult] = None  # A result table that appears after the last code step.
    code_rows: Optional[int] = Field(default=None, ge=3, le=24)  # Lines shown at once: longer code is drawn larger and scrolls to the step being explained.
    map_places:Optional[List[MapPlace]]=Field(default=None,min_length=1,max_length=8)
    map_region:Literal['world','india','tamil-nadu']='india'
    map_route:bool=True
    map_zoom:bool=True

    @field_validator('from_', 'to')
    @classmethod
    def point_in_frame(cls, point):
        if any(value < 0 or value > 1 for value in point):
            raise ValueError('Graphic points must be inside the frame.')
        return point

    @field_validator('shape')
    @classmethod
    def shape_in_frame(cls, shape):
        if shape is not None and any(value < -0.05 or value > 1.05 for point in shape for value in point):
            raise ValueError('The outline must be inside the frame.')
        return shape

    @model_validator(mode='after')
    def outline_has_shape(self):
        if self.kind=='map' and (not self.map_places or any(not place.name.strip() for place in self.map_places)):
            raise ValueError('Add 1–8 places as name, latitude, longitude.')
        if self.kind == 'outline' and not self.shape:
            raise ValueError('A glow outline needs the outline of something: right-click on it in the preview.')
        if self.kind == 'step-list':
            if not self.steps or any(not step.strip() for step in self.steps):
                raise ValueError('Add 2–8 steps, one per line.')
            if self.step_times and (len(self.step_times) > len(self.steps) or any(b <= a for a, b in zip(self.step_times, self.step_times[1:]))):
                raise ValueError('Step times must increase, with one time per step.')
        if self.kind == 'diagram':
            if not self.diagram_nodes:
                raise ValueError('A diagram needs at least one box.')
            ids = [node.id for node in self.diagram_nodes]
            if self.comparison_labels and not self.comparison_labels.keys() <= set(ids):
                raise ValueError('Each comparison label needs an existing diagram box.')
            if len(set(ids)) != len(ids):
                raise ValueError('Each box in a diagram needs its own id.')
            for edge in self.diagram_edges or []:
                if edge.source not in ids or edge.target not in ids or edge.source == edge.target:
                    raise ValueError(f'An arrow must join two different boxes of the diagram ({edge.source} → {edge.target}).')
            groups = [group.id for group in self.diagram_groups or []]
            if len(set(groups)) != len(groups):
                raise ValueError('Each group in a diagram needs its own id.')
            if self.step_times and any(b <= a for a, b in zip(self.step_times, self.step_times[1:])):
                raise ValueError('Step times must increase.')
        if self.kind == 'code':
            if not self.code_lines or not any(line.strip() for line in self.code_lines):
                raise ValueError('Add the code, one line per line.')
            if self.code_steps and (any(b <= a for a, b in zip(self.code_steps, self.code_steps[1:])) or self.code_steps[-1] > len(self.code_lines)):
                raise ValueError('Each step must show more lines than the last, up to the last line.')
        if self.kind == 'compare-divider' and not self.compare_clip:
            raise ValueError('A before / after split needs the clip it reveals.')
        if self.kind == 'timeline-bar' and (not self.points or any(not point.date.strip() for point in self.points)):
            raise ValueError('Add 2–8 points as date, label.')
        if self.kind in ('bar-chart', 'line-chart', 'pie-chart'):
            if not self.data:
                raise ValueError('Add at least one row as label, value.')
            if self.kind == 'bar-chart' and len(self.data) > 8:
                raise ValueError('A bar chart can have up to 8 rows.')
            if self.kind == 'line-chart' and len(self.data) > 12:
                raise ValueError('A line chart can have up to 12 points.')
            if self.kind == 'pie-chart':
                if len(self.data) > 6:
                    raise ValueError('A pie chart can have up to 6 slices.')
                if any(row.value <= 0 for row in self.data):
                    raise ValueError('Pie values must be greater than zero.')
            if self.highlight_index is not None and self.highlight_index >= len(self.data):
                raise ValueError('The highlighted bar must be one of the data rows.')
        return self


class LayoutOriginal(Strict):
    """A lyric line's own place and look before a one-click lyric layout (lyric-layouts.ts), so Original can put it back."""
    position: Literal['top', 'center', 'bottom'] = 'bottom'
    align: Literal['left', 'center', 'right'] = 'center'
    style: Literal['outline', 'shadow', 'band', 'plain'] = 'band'
    size: int = Field(default=44, ge=8, le=100)
    transform: Transform = Field(default_factory=Transform)
    own: List[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=80)


class TextFill(Strict):
    """What fills the letters: a gold foil, a two-colour gradient, or a picture. The outline and shadow stay as they are."""
    kind: Literal['gold', 'gradient', 'picture']
    colours: List[Annotated[str, Field(pattern=r'^#[0-9a-fA-F]{6}$')]] = Field(default_factory=list, max_length=2)
    media_id: Optional[int] = None


class SceneAnchor(Strict):
    clip_id: str = Field(min_length=1, max_length=64)
    from_: float = Field(alias='from', ge=0)
    cue: float = Field(ge=0)
    to: float = Field(gt=0)

    @model_validator(mode='after')
    def cue_in_phrase(self):
        if not self.from_ <= self.cue < self.to:
            raise ValueError('The trigger word must start within the selected passage.')
        return self


class Text(Strict):
    scene_anchor: Optional[SceneAnchor] = None
    id: str = Field(min_length=1, max_length=64)
    source:Optional[str]=Field(default=None,max_length=500)
    layout_original: Optional[LayoutOriginal] = None  # Set by a lyric layout; Original puts it back.
    fill: Optional[TextFill] = None  # Gold, a gradient or a picture inside the letters.
    knockout: Optional[str] = Field(default=None, pattern=r'^#[0-9a-fA-F]{6}$')  # Video inside the words: a card in this colour with the letters cut out.
    knockout_wash: Optional[float] = Field(default=None, gt=0, lt=1)  # Soft: the clip shows around the letters through this much colour, and each letter gets a thin border.
    # Settings this item sets for itself, over its layer's style (Layer.style). Names of the item's own fields.
    own: List[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=80)
    start: float = Field(ge=0)
    length_: float = Field(gt=0, alias='length')
    text: str = Field(min_length=1, max_length=500)
    style: Literal['outline', 'shadow', 'band', 'plain'] = 'band'  # plain: no outline, shadow or box (for text on white).
    position: Literal['top', 'center', 'bottom'] = 'bottom'
    color: str = Field(default='#ffffff', pattern=r'^#[0-9a-fA-F]{6}$')
    size: int = Field(default=44, ge=8, le=100)  # Credit lines may be small; the editor's slider starts at 20.
    enter: Optional[Animation] = None
    exit: Optional[Animation] = None
    transform: Transform = Field(default_factory=Transform)  # Moves the whole title from where `position` puts it.
    glint: bool = False
    depth: Optional[TitleDepth] = None
    pin: Optional[TitlePin] = None
    keep_clear: Optional[KeepClear] = None
    stay_with: Optional[StayWith] = None
    lyric_depth: Optional[LyricDepth] = None
    graphic: Optional[ExplainerGraphic] = None
    karaoke: Optional[Karaoke] = None
    # credits: one title holds a whole credit block; each line is styled by what it is (title_credits in timeline_service).
    layout: Optional[Literal['credits', 'film', 'corner']] = None  # A block of credits in one title: timeline_service.credit_lines and film_lines.
    # Template looks. A title using none of these is drawn exactly as before.
    subtitle: Optional[str] = Field(default=None, max_length=200)
    subtitle_size: Optional[int] = Field(default=None, ge=10, le=100)  # Defaults to just over half the title's size.
    subtitle_color: Optional[str] = Field(default=None, pattern=r'^#[0-9a-fA-F]{6}$')
    subtitle_above: bool = False
    subtitle_spacing: int = Field(default=0, ge=0, le=30)  # Letter spacing, in points at 720 wide.
    line_spacing: int = Field(default=0, ge=-60, le=60)  # Added between its lines, as a share of the title's size in %; below 0 brings them closer.
    spacing: int = Field(default=0, ge=0, le=30)  # The title's own letter spacing, same units — the wide-tracked cinematic look.
    align: Literal['left', 'center', 'right'] = 'center'
    band_color: Optional[str] = Field(default=None, pattern=r'^#[0-9a-fA-F]{6}$')  # The box behind a band title.
    word_colors: Optional[List[Annotated[str, Field(pattern=r'^#[0-9a-fA-F]{6}$')]]] = Field(default=None, min_length=1, max_length=8)  # Painted wood: the words take these in turn.
    font: Optional[str] = Field(default=None, pattern=FONT_NAME)  # For English and other Latin lines.
    tamil_font: Optional[str] = Field(default=None, pattern=FONT_NAME)  # For Tamil lines.
    # A laid-out title (title_design.py): a bar fading out to the right, a formal bar across the frame, the subtitle
    # overlapping the end of the title, or the title and subtitle in opposite corners. Mirrors TitleDesign in model.ts.
    design: Optional[Literal['gradient', 'formal', 'overlap', 'corners', 'clouds', 'paper', 'torn', 'organic']] = None

    @property
    def designed(self) -> bool:
        return bool(self.subtitle) or self.align != 'center' or self.band_color is not None or bool(self.font) or bool(self.tamil_font) or self.spacing > 0 or self.line_spacing != 0 or self.design is not None or self.karaoke is not None or self.style == 'plain' or self.layout is not None

    @property
    def length(self) -> float:
        return self.length_



    @model_validator(mode='after')
    def sized(self):
        check_size(self.transform, FLIGHT_SCALE if self.knockout else MAX_SCALE)  # Only a video-inside title flies further.
        return self

class CaptionWord(Strict):
    w: str = Field(min_length=1, max_length=80)
    s: float = Field(ge=0)  # Seconds from the caption's start.


class Caption(Strict):
    """One caption line: its words and when each is spoken. The layer holds the look."""
    id: str = Field(min_length=1, max_length=64)
    start: float = Field(ge=0)
    length_: float = Field(gt=0, alias='length')
    words: List[CaptionWord] = Field(min_length=1, max_length=30)
    # This caption's own place, when it differs from its layer's (moved clear of a face). Mirrors model.ts.
    position: Optional[Literal['top', 'center', 'bottom']] = None

    @model_validator(mode='after')
    def ordered(self):
        if any(b.s < a.s for a, b in zip(self.words, self.words[1:])) or self.words[-1].s >= self.length_:
            raise ValueError('Caption words must be in order and inside the caption.')
        return self

    @property
    def length(self) -> float:
        return self.length_

    @property
    def text(self) -> str:
        return ' '.join(word.w for word in self.words)


class BlurBox(Strict):
    """Hides part of the picture under it. Width and height are shares of the frame, before the transform's scale."""
    id: str = Field(min_length=1, max_length=64)
    start: float = Field(ge=0)
    length_: float = Field(gt=0, alias='length')
    style: Literal['blur', 'pixelate'] = 'blur'
    shape: Literal['oval', 'box'] = 'oval'
    amount: float = Field(default=0.6, ge=0.05, le=1)
    width: float = Field(default=0.2, ge=0.02, le=1)
    height: float = Field(default=0.2, ge=0.02, le=1)
    transform: Transform = Field(default_factory=Transform)

    @property
    def length(self) -> float:
        return self.length_



    @model_validator(mode='after')
    def sized(self):
        check_size(self.transform)
        return self

class MusicDip(Strict):
    """Source seconds, so a dip stays on its material through trims and moves."""
    start: float = Field(ge=0)
    end: float = Field(gt=0)

    @model_validator(mode='after')
    def ordered(self):
        if self.end <= self.start:
            raise ValueError('A music dip needs a positive duration.')
        return self


class Sound(Strict):
    """Audio on an audio layer: an uploaded song, or the sound of a media item."""
    id: str = Field(min_length=1, max_length=64)
    asset_id: Optional[str] = Field(default=None, pattern=r'^[a-f0-9]{32}$')
    media_id: Optional[int] = None
    start: float = Field(ge=0)
    in_: float = Field(default=0, ge=0, alias='in')
    out: float = Field(gt=0)
    speed: float = Field(default=1, ge=0.25, le=4)
    volume: float = Field(default=1, ge=0, le=2)
    muted: bool = False
    fade_in: float = Field(default=0, ge=0)
    fade_out: float = Field(default=0, ge=0)
    music_dips: List[MusicDip] = Field(default_factory=list, max_length=256)
    duck: bool = False  # Dips under the timeline's other sound.
    duck_preset: Optional[Literal['light', 'medium', 'strong']] = None
    duck_threshold: Optional[float] = Field(default=None, ge=-60, le=0)
    duck_depth: Optional[float] = Field(default=None, ge=0, le=30)
    duck_fade: Optional[float] = Field(default=None, ge=0.01, le=3)
    name: str = Field(default='', max_length=120)
    source_length: Optional[float] = Field(default=None, gt=0)  # Limits trimming in the editor.
    clean_voice: bool = False  # Plays from the cleaned copy.
    audio_presets: List[Literal['remove-rumble', 'clearer-voice', 'warmer-music', 'even-out']] = Field(default_factory=list, max_length=4)  # audio_presets.py

    @model_validator(mode='after')
    def one_source(self):
        if (self.asset_id is None) == (self.media_id is None):
            raise ValueError('Sound needs exactly one source.')
        if self.out <= self.in_:
            raise ValueError('Sound must end after it starts.')
        return self

    @property
    def length(self) -> float:
        return (self.out - self.in_) / self.speed


class LayerBase(Strict):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(default='', max_length=80)
    hidden: bool = False
    muted: bool = False
    locked: bool = False
    ripple: bool = True  # Moves with the main track's edits (inserting, removing, trimming); false stays put.


class VideoLayer(LayerBase):
    kind: Literal['video'] = 'video'
    depth: float = Field(default=1, ge=0.25, le=10)  # How far back from the camera: 1 the main plane, 2 twice as far (moves half as much).
    magnetic: bool = False
    blend: Literal['add', 'normal', 'multiply', 'screen', 'overlay', 'darken', 'lighten'] = 'normal'
    # The layer's style: settings every item takes unless it sets its own (its `own`). Each item already holds the
    # result, so the export needs nothing from here; the editor keeps it to restyle the layer.
    style: Dict[Annotated[str, Field(max_length=40)], object] = Field(default_factory=dict, max_length=80)
    items: List[Clip] = Field(default_factory=list)


class TextLayer(LayerBase):
    kind: Literal['text']
    depth: float = Field(default=1, ge=0.25, le=10)
    # The layer's style: settings every item takes unless it sets its own (its `own`). Each item already holds the
    # result, so the export needs nothing from here; the editor keeps it to restyle the layer.
    style: Dict[Annotated[str, Field(max_length=40)], object] = Field(default_factory=dict, max_length=80)
    items: List[Text] = Field(default_factory=list)


class BlurLayer(LayerBase):
    kind: Literal['blur']
    items: List[BlurBox] = Field(default_factory=list)


class CaptionLayer(LayerBase):
    kind: Literal['captions']
    shared_images:bool=False
    style: Literal['outline', 'shadow', 'band'] = 'outline'
    position: Literal['top', 'center', 'bottom'] = 'bottom'
    color: str = Field(default='#ffffff', pattern=r'^#[0-9a-fA-F]{6}$')
    highlight: Optional[str] = Field(default='#ffd400', pattern=r'^#[0-9a-fA-F]{6}$')  # The word being spoken, or None.
    size: int = Field(default=48, ge=20, le=100)
    items: List[Caption] = Field(default_factory=list)


class AdjustItem(Strict):
    """A span of an adjustment layer: its look, colour and glow change everything drawn below it, fading in and out."""
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(default='', max_length=80)
    start: float = Field(ge=0)
    length: float = Field(gt=0, le=86400)
    look: Literal['none', 'warm', 'cool', 'mono', 'vivid', 'film'] = 'none'
    adjust: Adjust = Field(default_factory=Adjust)
    dreamy_glow: Optional[DreamyGlow] = None
    wheels: Optional[ColourWheels] = None
    fade_in: float = Field(default=0.5, ge=0, le=5)
    fade_out: float = Field(default=0.5, ge=0, le=5)
    cinema_bars: bool = False  # 2.39 bars slide in over fade_in and out over fade_out, over everything below (adjust_layer.bar_height).


class AdjustLayer(LayerBase):
    kind: Literal['adjust']
    items: List[AdjustItem] = Field(default_factory=list)


class AudioLayer(LayerBase):
    kind: Literal['audio']
    items: List[Sound] = Field(default_factory=list)
    volume: float = Field(default=1, ge=0, le=1.5)  # The whole track's level, multiplied into each sound.


Layer = Annotated[Union[VideoLayer, TextLayer, BlurLayer, AdjustLayer, CaptionLayer, AudioLayer], Field(discriminator='kind')]


class Finish(Strict):
    """A cinematic look over the whole video, under the captions. Each part 0 (off) to 1 (strong)."""
    letterbox: bool = False
    bars_ratio: Optional[float] = Field(default=None, ge=0.3, le=4, allow_inf_nan=False)  # The shape shown between the bars; none is 2.39 on wide frames.
    bars_colour: str = Field(default='#000000', pattern=r'^#[0-9a-fA-F]{6}$')
    grade: float = Field(default=0, ge=0, le=1)  # Teal shadows, orange highlights.
    glow: float = Field(default=0, ge=0, le=1)
    vignette: float = Field(default=0, ge=0, le=1)
    grain: float = Field(default=0, ge=0, le=1)


class MovieSong(Strict):
    asset_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    name: str = Field(max_length=200)
    seconds: float = Field(gt=0)


class Movie(Strict):
    """What Clips to movie (movie_service.py) was asked for, so another version can be made. Only remembered."""
    media_ids: list[int] = Field(min_length=1, max_length=80)
    seconds: float = Field(ge=10, le=600)
    version: int = Field(default=0, ge=0, le=99)
    voices: bool = True
    must: list[int] = Field(default_factory=list, max_length=80)
    without: list[int] = Field(default_factory=list, max_length=80)
    song: Optional[MovieSong] = None
    title: str = Field(default='', max_length=120)
    dated: bool = True


class DocumentarySound(Strict):
    enabled:bool=True
    asset_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    duration:float=Field(gt=0,le=10)
    peak:float=Field(ge=0,le=10)


class Camera(Strict):
    """One camera over the whole picture (camera.py): it pans and pushes in, nearer layers moving more than far ones
    (parallax), and picture layers away from its focus go soft. Keys are in timeline seconds."""
    move: Optional[Literal['push', 'left', 'right', 'drift', 'custom']] = None  # The one-click move it came from, for the editor.
    x: float = Field(default=0, ge=-0.3, le=0.3)  # Pan, a share of the frame width; right is positive.
    y: float = Field(default=0, ge=-0.3, le=0.3)  # Down is positive.
    zoom: float = Field(default=1, ge=1, le=2)
    focus: float = Field(default=1, ge=0.25, le=10)  # The depth in focus.
    depth_blur: float = Field(default=0, ge=0, le=1)  # How soft picture layers away from the focus go.
    keyframes: Dict[Literal['x', 'y', 'zoom', 'focus'], List[Keyframe]] = Field(default_factory=dict)

    @model_validator(mode='after')
    def ordered(self):
        limits = {'x': (-0.3, 0.3), 'y': (-0.3, 0.3), 'zoom': (1, 2), 'focus': (0.25, 10)}
        for name, keys in self.keyframes.items():
            if any(b.t <= a.t for a, b in zip(keys, keys[1:])):
                raise ValueError('Camera keys must be in time order.')
            low, high = limits[name]
            if any(not low <= key.v <= high for key in keys):
                raise ValueError(f'Camera {name} keys must be between {low} and {high}.')
        return self


class Timeline(Strict):
    version: Literal[2] = 2
    format: Format = Field(default_factory=Format)
    layers: List[Layer] = Field(default_factory=list)
    normalize_audio: bool = False
    documentary_sound: Optional[DocumentarySound] = None
    camera: Optional[Camera] = None
    sources_roll:bool=False
    finish: Optional[Finish] = None
    lut: Optional[str] = Field(default=None, pattern=r'^[a-z0-9-]{1,64}$')
    lut_amount: float = Field(default=1, ge=0, le=1)
    # Blur on fast moves: moving clips, titles and graphics are smeared over half a frame, as a film camera's 180° shutter does (gpu_render
    # shutter_taps, playback.ts shutterTaps). Transitions, 3D titles, knockout titles and blend-mode layers keep sharp.
    # Not a clip's own motion_blur (blur_service.py), which smears the movement inside its video.
    shutter_blur: bool = False
    # How the whole video moves (simple-feel.ts). Only remembered: the items hold the movement itself.
    feel: Optional[Literal['calm', 'romantic', 'grand', 'lively']] = None
    movie: Optional[Movie] = None
    # The film effects have sounds of their own (effect-sounds.ts), on layers called effect-sounds. The list is every effect given one so
    # far, so a sound the person took off stays off; none means the video goes without them.
    effect_sounds: Optional[List[str]] = Field(default=None, max_length=MAX_ITEMS)

    @model_validator(mode='after')
    def limits(self):
        if sum(layer.kind == 'video' for layer in self.layers) > MAX_LAYERS:
            raise ValueError(f'Use up to {MAX_LAYERS} video layers.')
        if sum(len(layer.items) for layer in self.layers) > MAX_ITEMS:
            raise ValueError(f'Use up to {MAX_ITEMS} items.')
        ids = [layer.id for layer in self.layers] + [item.id for layer in self.layers for item in layer.items]
        if len(ids) != len(set(ids)):
            raise ValueError('Every layer and item needs its own id.')
        for layer in self.layers:
            ordered = sorted(layer.items, key=lambda item: item.start)
            if any(a.start + a.length > b.start + 1e-6 for a, b in zip(ordered, ordered[1:])):
                raise ValueError(f'Items overlap on layer "{layer.name or layer.id}".')
        return self

    @property
    def duration(self) -> float:
        base=max((item.start + item.length for layer in self.layers if not layer.id.startswith('__source_') for item in layer.items), default=0)
        from app.services.source_graphics import roll_lines,catalog
        lines=roll_lines(catalog(self.model_dump(by_alias=True))) if self.sources_roll else []
        return base+(6+max(0,len(lines)-1)*.8 if lines else 0)


def with_added_layers(timeline: 'Timeline', drop_prefix: str, added: list) -> 'Timeline':
    """The timeline as it is, minus layers whose id starts with drop_prefix, plus the added layers (dicts, checked on
    their own). Leaves the rest unchecked again, so a cut window's deliberate keys before zero survive."""
    from pydantic import TypeAdapter
    new=[TypeAdapter(Layer).validate_python(layer) for layer in added]
    return timeline.model_copy(update={'layers':[layer for layer in timeline.layers if not layer.id.startswith(drop_prefix)]+new})


def frame_at(seconds: float, fps: int) -> int:
    """The frame a moment falls on, halves rounded up (as Math.round in the preview, not Python's round to even). A
    moment a hair under a half counts as the half: 20.825 + 3.025 is 23.849999999999998, and a cut at 23.85 (frame 715.5)
    left one black frame and lost its transition. Matches frameOf in model.ts."""
    return math.floor(seconds * fps + 0.5 + 1e-4)


def clip_frames(clip, fps: int) -> tuple[int, int]:
    """A clip's first frame and how many it covers: from its start's frame to its end's, so clips that meet in seconds
    meet in frames, with no gap or overlap however their lengths round. Matches clipFrames in model.ts."""
    first = frame_at(clip.start, fps)
    return first, max(1, frame_at(clip.start + clip.length, fps) - first)


def value_at(transform: Transform, prop: str, t: float) -> float:
    """Reference implementation, matched by frontend/src/timeline/evaluate.ts and the ffmpeg expressions."""
    keys = transform.keyframes.get(prop)
    if not keys:
        return getattr(transform, prop)
    if t <= keys[0].t:
        return keys[0].v
    for a, b in zip(keys, keys[1:]):
        if t < b.t:
            p = (t - a.t) / (b.t - a.t)
            eased = {'linear': p, 'easeOut': 1 - (1 - p) ** 3,
                     'easeInOut': 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2,
                     'bounce': 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2,
                     'snap': 1 if p >= 1 else 1 - 2 ** (-10 * p)}[a.ease]
            return a.v + (b.v - a.v) * eased
    return keys[-1].v
