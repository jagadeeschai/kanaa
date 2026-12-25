"""The sounds of the film effects, made here in code: nothing is downloaded and nothing is owed to anyone.

Each function gives a stereo sound (samples x 2, float) for an effect of a given length, with its loudest moment where
the effect has its own. Three ways of making sound carry all of them: `air` paints noise with a spectrum that changes in
time (wind, a rush, rain, sand), `ring` strikes something that rings (glass, bells), and `hall` puts them in a room, which
is most of what makes a made sound seem real. The same effect always sounds the same.

Where each goes, and how loud, is the page's work (frontend/src/timeline/effect-sounds.ts): it asks for a kind, a length
and the moment it lands, and `made` gives back a sound in Kanaa's store, made once.
"""
from __future__ import annotations

import hashlib
import threading
import wave

import numpy as np

RATE = 44100
HOP, WINDOW = 512, 2048
FREQS = np.fft.rfftfreq(WINDOW, 1 / RATE)


def _count(seconds: float) -> int:
    return max(1, int(round(seconds * RATE)))


def _smooth(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _pan(sound: np.ndarray, where) -> np.ndarray:
    """One sound placed between the ears: -1 left, 1 right; it may move."""
    angle = (np.clip(where, -1, 1) + 1) * np.pi / 4
    return np.stack([sound * np.cos(angle), sound * np.sin(angle)], axis=1) if sound.ndim == 1 else sound


def _fit(sound: np.ndarray, count: int) -> np.ndarray:
    return sound[:count] if len(sound) >= count else np.pad(sound, ((0, count - len(sound)),) + ((0, 0),) * (sound.ndim - 1))


def _add(onto: np.ndarray, sound: np.ndarray, at: float) -> None:
    start = _count(at) if at > 0 else 0
    length = min(len(sound), len(onto) - start)
    if length > 0:
        onto[start:start + length] += sound[:length]


def air(seconds: float, spectrum, luck: np.random.Generator, wide: float = 1.0) -> np.ndarray:
    """Stereo noise whose loudness at each pitch is `spectrum(hz, t)`, for columns of time `t` in seconds. `wide`: 0 the
    same in both ears, 1 quite apart."""
    count = _count(seconds)
    frames = count // HOP + 5
    t = (np.arange(frames) - 2) * HOP / RATE
    paint = np.broadcast_to(spectrum(FREQS[None, :], np.clip(t, 0, seconds)[:, None]), (frames, len(FREQS)))
    window = np.hanning(WINDOW)

    def ear():
        noise = luck.standard_normal(frames * HOP + WINDOW)
        out = np.zeros(frames * HOP + WINDOW)
        for n in range(frames):
            piece = np.fft.irfft(np.fft.rfft(noise[n * HOP:n * HOP + WINDOW] * window) * paint[n])
            out[n * HOP:n * HOP + WINDOW] += piece * window
        return out[2 * HOP:2 * HOP + count] / 1.5
    middle, left, right = ear(), ear(), ear()
    keep = np.sqrt(1 - .5 * wide)
    return np.stack([keep * middle + np.sqrt(.5 * wide) * left, keep * middle + np.sqrt(.5 * wide) * right], axis=1)


def wander(seconds: float, a_second: float, luck: np.random.Generator):
    """A curve of time that drifts between 0 and 1 as wind does, never evenly: about `a_second` turns each second."""
    steps = luck.random(int(seconds * a_second) + 4)
    return lambda at: (lambda x, n: steps[n] + (steps[n + 1] - steps[n]) * _smooth(0, 1, x - n))(np.asarray(at) * a_second, (np.asarray(at) * a_second).astype(int))


def band(hz, centre, octaves):
    """A soft hump of pitches round `centre`."""
    return np.exp(-(np.log2(np.maximum(hz, 1) / centre) / octaves) ** 2)


def ring(partials, seconds: float, attack: float = .001) -> np.ndarray:
    """Something struck: `partials` of (hz, loudness, seconds to die away)."""
    t = np.arange(_count(seconds)) / RATE
    out = sum(much * np.sin(2 * np.pi * hz * t + hz % 6.28) * np.exp(-t / fades) for hz, much, fades in partials if hz < RATE * .45)
    return out * np.minimum(1, t / attack)


def hall(sound: np.ndarray, seconds: float, much: float, luck: np.random.Generator, dull: float = 5000) -> np.ndarray:
    """The sound in a large room: its tail runs on past the end, so the sound grows longer by `seconds`."""
    count = _count(seconds)
    t = np.arange(count) / RATE
    tail = air(seconds, lambda hz, at: np.exp(-at * (3.5 + 5 * hz / dull) / seconds) / (1 + (hz / dull) ** 2) * (hz > 90), luck) * np.minimum(1, t / .012)[:, None]
    size = len(sound) + count
    lets = min(len(sound) // 3, _count(.4))
    sound = sound * np.r_[np.ones(len(sound) - lets), 1 - _smooth(0, 1, np.arange(lets) / lets)][:, None]  # Into the room, never cut off.
    wet = np.fft.irfft(np.fft.rfft(sound, size, axis=0) * np.fft.rfft(tail, size, axis=0), size, axis=0)
    dry = _fit(sound, size)
    power = np.sqrt((wet ** 2).mean()) or 1
    return dry + wet * (much * np.sqrt((dry ** 2).mean()) / power)


def finish(sound: np.ndarray, peak: float) -> np.ndarray:
    """Even, with no click at either end, and its loudest moment at `peak`."""
    sound = sound - sound.mean(axis=0)
    edge = min(len(sound) // 4, _count(.006))
    ramp = np.linspace(0, 1, edge)[:, None]
    sound[:edge] *= ramp
    sound[-edge:] *= ramp[::-1]
    # A soft ceiling, as tape has, rather than one stray sample keeping everything quiet.
    loud = np.percentile(np.abs(sound), 99.9) or 1
    sound = np.tanh(sound / loud * 1.1)
    return sound / (np.abs(sound).max() or 1) * peak


def swell(lands: float = 4.6, after: float = 3.2) -> np.ndarray:
    """The title sequence: a low chord and dark air that grow until the title lands `lands` seconds in, then a deep hit
    and its echo."""
    luck = np.random.default_rng(101)
    total = lands + after
    count = _count(total)
    t = np.arange(count) / RATE
    grows = np.where(t < lands, np.clip(t / lands, 0, 1) ** 1.8, np.exp(-(t - lands) / .5))
    out = np.zeros((count, 2))
    for hz, much in ((41.2, 1), (61.7, .7), (82.4, .55), (123.5, .3), (164.8, .16), (247, .07)):  # An open fifth: neither happy nor sad.
        for side, off in ((0, .997), (1, 1.003)):
            wobble = 1 + .12 * np.sin(2 * np.pi * (.31 + hz / 900) * t + side)
            tone = np.sin(2 * np.pi * hz * (off if hz > 120 else 1) * t)  # The lowest are the same in both ears, or a phone's one speaker loses them.
            out[:, side] += much * .5 * grows * wobble * (tone + .35 * np.tanh(2.5 * tone * grows))
    out += .9 * air(total, lambda hz, at: np.where(at < lands, (np.clip(at / lands, 0, 1)) ** 3.2, np.exp(-(at - lands) / .09)) * band(hz, 300 * 2 ** (3.8 * np.clip(at / lands, 0, 1) ** 2), 1.1), luck)
    s = np.maximum(t - lands, 0)
    on = (t >= lands) * np.minimum(1, s / .002)
    boom = np.sin(2 * np.pi * np.cumsum(38 + 62 * np.exp(-s / .06)) / RATE) * np.exp(-s / .75) * on
    knock = np.sin(2 * np.pi * np.cumsum(120 + 240 * np.exp(-s / .02)) / RATE) * np.exp(-s / .07) * on
    out += (2.6 * boom + .9 * knock)[:, None]
    hit = np.zeros((count, 2))
    _add(hit, air(.6, lambda hz, at: np.exp(-at / .07) * band(hz, 900, 2.2), luck) * 1.6, lands)
    return finish(hall(out + hit, 2.6, .55, luck, 2600)[:count + _count(1.2)] * np.minimum(1, (total + 1.2 - np.arange(count + _count(1.2)) / RATE) / 1.4)[:, None], .92)


def titles(seconds: float, lands: float) -> np.ndarray:
    """The whole title sequence: the swell and its hit, then a rush as the camera leaves through the title."""
    through, after = 1.1, 1.0
    first, last = swell(lands, 2.6), rush(through, after) * .55
    at = max(0.0, seconds - .4 - through)
    out = np.zeros((_count(max(len(first) / RATE, at + len(last) / RATE)), 2))
    _add(out, first, 0)
    _add(out, last, at)
    return out / max(1.0, np.abs(out).max() / .95)


def rush(opens: float = 1.75, after: float = 1.3) -> np.ndarray:
    """Flying on into a picture: air that comes at you, rises, parts to both sides at `opens`, and falls away behind."""
    luck = np.random.default_rng(102)
    total = opens + after
    buffet = wander(total, 11, luck)
    near = lambda at: np.where(at < opens, np.exp(-(opens - at) / (.28 * opens)), np.exp(-(at - opens) / .28))
    out = air(total, lambda hz, at: near(at) ** 1.15 * band(hz, 170 * 2 ** (3.1 * near(at)), .95) * (.7 + .6 * buffet(at)), luck, wide=.9)
    out += .8 * air(total, lambda hz, at: near(at) ** 2.6 * band(hz, 5200, .9), luck, wide=1)
    out += 1.1 * air(total, lambda hz, at: near(at) ** .8 * band(hz, 85, .7), luck, wide=.3)
    t = np.arange(len(out)) / RATE
    s = np.maximum(t - opens, 0)
    out += (.5 * np.sin(2 * np.pi * np.cumsum(46 + 34 * np.exp(-s / .1)) / RATE) * np.exp(-s / .3) * np.minimum(1, s / .01))[:, None]
    return finish(hall(out, 1.1, .3, luck, 4000), .85)


def portal(seconds: float = 2.6, lands: float = 1.33) -> np.ndarray:
    """Sparks draw a circle in the air, once round your head and spitting, it opens with a breath, burns, and the camera goes
    through it at `lands` (0.74 of the way, as portal.glsl)."""
    luck = np.random.default_rng(116)
    total, whole = max(seconds, lands + .6), lands / .74
    drawn, opens = .25 * whole, .22 * whole
    t = np.arange(_count(total)) / RATE
    burns = lambda at: _smooth(0, .05, at) * (1 - _smooth(lands - .05, lands + .35, at))
    flutter, spits = wander(total, 26, luck), wander(total, 55, luck)
    fizz = air(total, lambda hz, at: burns(at) * (.45 + .9 * np.exp(-((at - .6 * drawn) / (.7 * drawn)) ** 2)) * (.35 + .65 * spits(at) ** 2) * (band(hz, 5200, .9) + .35 * band(hz, 2100, .8)), luck, wide=.4)
    turn = 2 * np.pi * np.where(t < drawn, _smooth(0, drawn, t), 1 + 1.6 * (t - drawn)) - np.pi / 2
    round_ = .75 * np.cos(turn) * (1 - .5 * _smooth(drawn, whole, t))
    out = .85 * fizz * np.stack([1 - .8 * np.maximum(round_, 0), 1 + .8 * np.minimum(round_, 0)], axis=1)
    for at in np.sort(luck.uniform(.02, lands, int(26 * lands))):  # Single sparks, cracking.
        _add(out, air(.03, lambda hz, s: np.exp(-s / .004) * band(hz, luck.uniform(2600, 7500), .9), luck, wide=.9) * 1.7 * luck.random() ** 2, at)
    out += 1.0 * air(total, lambda hz, at: burns(at) * _smooth(.5 * opens, 1.5 * opens, at) * (.5 + .5 * flutter(at)) * band(hz, 190, 1.0), luck, wide=.7)  # It burns.
    s = np.maximum(t - opens, 0)
    breath = np.sin(2 * np.pi * np.cumsum(52 + 60 * _smooth(0, .3, s)) / RATE) * np.exp(-s / .26) * np.minimum(1, s / .04)
    out += (.55 * breath)[:, None]
    through = rush(lands, max(.5, total - lands))
    _add(out, 2.4 * through[:len(out)], 0)
    return finish(hall(out, 1.0, .28, luck, 5000), .85)


def teleport(seconds: float = 3.3, lands: float = 1.55) -> np.ndarray:
    """A ring of sparks is drawn in the air, opens with a breath, passes over somebody with a rush at `lands` (0.59 of the way, as
    teleport.py), and closes with a snap."""
    luck = np.random.default_rng(118)
    total, whole = max(seconds, lands + .8), lands / .59
    drawn, opens, shuts = .22 * whole, .24 * whole, .955 * whole
    t = np.arange(_count(total)) / RATE
    burns = lambda at: _smooth(0, .05, at) * (1 - _smooth(shuts - .03, shuts + .10, at))
    flutter, spits = wander(total, 26, luck), wander(total, 55, luck)
    fizz = air(total, lambda hz, at: burns(at) * (.42 + .9 * np.exp(-((at - .6 * drawn) / (.7 * drawn)) ** 2) + .35 * _smooth(.8 * whole, shuts, at)) * (.35 + .65 * spits(at) ** 2) * (band(hz, 5200, .9) + .35 * band(hz, 2100, .8)), luck, wide=.4)
    turn = 2 * np.pi * np.where(t < drawn, _smooth(0, drawn, t), 1 + 1.4 * (t - drawn)) - np.pi / 2
    round_ = .6 * np.cos(turn) * (1 - .5 * _smooth(drawn, whole, t))
    out = .85 * fizz * np.stack([1 - .8 * np.maximum(round_, 0), 1 + .8 * np.minimum(round_, 0)], axis=1)
    for at in np.sort(luck.uniform(.02, shuts, int(24 * shuts))):  # Single sparks, cracking.
        _add(out, air(.03, lambda hz, s: np.exp(-s / .004) * band(hz, luck.uniform(2600, 7500), .9), luck, wide=.9) * 1.6 * luck.random() ** 2, at)
    out += .9 * air(total, lambda hz, at: burns(at) * _smooth(.5 * opens, 1.5 * opens, at) * (.5 + .5 * flutter(at)) * band(hz, 190, 1.0), luck, wide=.7)  # It burns.
    for at, deep, loud in ((opens, 52, .5), (shuts, 74, .75)):  # The breath as it opens, and the thump of its closing.
        s = np.maximum(t - at, 0)
        out += (loud * np.sin(2 * np.pi * np.cumsum(deep + 50 * (_smooth(0, .3, s) if at == opens else 1 - _smooth(0, .12, s))) / RATE) * np.exp(-s / (.24 if at == opens else .11)) * np.minimum(1, s / .015) * (t >= at))[:, None]
    _add(out, air(.09, lambda hz, s: np.exp(-s / .018) * band(hz, 3400, 1.2), luck, wide=.8) * 1.5, shuts)
    passes = rush(.45 * whole, .5 * whole)  # Past them.
    _add(out, 1.7 * passes, max(0.0, lands - .45 * whole))
    return finish(hall(out, .9, .24, luck, 5000), .85)


def halt(seconds: float = 2.4, lands: float = .5) -> np.ndarray:
    """Time comes to a stand at `lands`: the air slows down as a record does under a hand, one deep soft beat, and then only
    something cold and high that hangs there."""
    luck = np.random.default_rng(121)
    total = max(seconds, lands + 1.2)
    slows = lambda at: 1 - _smooth(0, lands, at)
    out = 1.3 * air(total, lambda hz, at: _smooth(0, .25 * lands, at) * np.where(at < lands, .35 + .65 * _smooth(0, lands, at), np.exp(-(at - lands) / .05)) * band(hz, 130 * 2 ** (4.2 * slows(at)), .8), luck, wide=.8)
    t = np.arange(len(out)) / RATE
    turns = 2 * np.pi * np.cumsum(60 + 380 * (1 - np.clip(t / lands, 0, 1)) ** 1.6) / RATE
    out += (.22 * np.sin(turns) * _smooth(0, .3 * lands, t) * np.where(t < lands, 1, np.exp(-(t - lands) / .06)))[:, None]
    s = np.maximum(t - lands, 0)
    out += (.95 * np.sin(2 * np.pi * np.cumsum(41 + 40 * np.exp(-s / .06)) / RATE) * np.exp(-s / .30) * np.minimum(1, s / .006) * (t >= lands))[:, None]
    hangs = np.stack([ring([(hz * (1 + side * .0012), .05 / (1 + n * .4), .9 + .5 * luck.random()) for n, hz in enumerate((1760, 2637, 3520, 5274, 7040))], total - lands, .05) for side in (-1, 1)], axis=1)
    _add(out, hangs, lands)
    return finish(hall(out, 1.6, .34, luck, 6500), .8)


def resume(seconds: float = 2.0, lands: float = .5) -> np.ndarray:
    """Time runs again at `lands`: a breath drawn in, higher and higher, let go in a deep beat, and the air rushes out all round."""
    luck = np.random.default_rng(122)
    total = max(seconds, lands + 1.2)
    drawn = lambda at: np.where(at < lands, np.clip(at / lands, 0, 1) ** 2.4, 0)
    goes = lambda at: np.where(at < lands, 0, np.exp(-(at - lands) / .34)) * _smooth(0, .03, at - lands)
    out = .8 * air(total, lambda hz, at: drawn(at) * band(hz, 420 * 2 ** (3.2 * np.clip(at / lands, 0, 1)), .7), luck, wide=.3)
    out += 1.7 * air(total, lambda hz, at: goes(at) * (band(hz, 2600 * 2 ** (-2.6 * np.clip((at - lands) / .8, 0, 1)), 1.1) + .8 * band(hz, 160, .9)), luck, wide=1)
    t = np.arange(len(out)) / RATE
    s = np.maximum(t - lands, 0)
    out += (.95 * np.sin(2 * np.pi * np.cumsum(44 + 60 * np.exp(-s / .07)) / RATE) * np.exp(-s / .28) * np.minimum(1, s / .006) * (t >= lands))[:, None]
    return finish(hall(out, 1.0, .28, luck, 5000), .82)


def _shard(luck, small: float) -> np.ndarray:
    """One piece of glass knocked: a few ringing tones that belong to no scale."""
    base = 1700 * 2 ** (2.1 * small + luck.uniform(-.25, .25))
    ratios = np.array([1, 1.83, 2.71, 3.36, 4.61]) * luck.uniform(.97, 1.03, 5)
    lasts = .16 * (1 - .6 * small) * luck.uniform(.5, 1.5)
    return ring([(base * r, .9 ** n * luck.uniform(.4, 1), lasts / (1 + .5 * n)) for n, r in enumerate(ratios)], min(.9, 7 * lasts), .0004)


def glass(breaks: float = .3, seconds: float = 2.6) -> np.ndarray:
    """A pane cracks, the cracks run, it bursts at `breaks`, and the pieces fall and tinkle away."""
    luck = np.random.default_rng(103)
    out = np.zeros((_count(seconds), 2))
    tick = lambda much, hz: air(.03, lambda f, at: np.exp(-at / .004) * band(f, hz, 1.1), luck, wide=.2) * much
    _add(out, tick(5, 3200), 0)
    _add(out, _pan(.5 * ring([(2100, 1, .03), (3470, .8, .02), (5230, .6, .015)], .12), 0), .0)
    for at in np.sort(luck.uniform(.02, breaks, 12)):  # The cracks running out.
        _add(out, tick(luck.uniform(.8, 2.4), luck.uniform(3500, 8000)), at)
    _add(out, 2.6 * air(.7, lambda hz, at: np.exp(-at / .055) * band(hz, 4200, 1.7) + .3 * np.exp(-at / .16) * band(hz, 7500, .9), luck), breaks)
    _add(out, _pan(.7 * ring([(190, 1, .05), (310, .6, .04)], .3), 0), breaks)
    for n in range(95):
        at = breaks + luck.gamma(1.5, .27)
        small = luck.random() ** .7
        loud = .5 * luck.random() ** 2.2 * np.exp(-(at - breaks) / .75) + .015
        _add(out, _pan(_shard(luck, small) * loud, luck.uniform(-.9, .9)), at)
    return finish(hall(out, 1.4, .28, luck, 9000), .85)


def gather(seconds: float = 1.6) -> np.ndarray:
    """Pieces coming together: broken glass heard backwards, closing with a soft tick when the last one is home."""
    whole = glass(.12, max(1.2, seconds))
    back = whole[::-1][-_count(seconds):] * _smooth(0, seconds * .6, np.arange(_count(seconds)) / RATE)[:, None]
    end = _pan(ring([(2100, 1, .05), (3150, .5, .04), (4700, .3, .03)], .4), 0) * .35
    out = np.zeros((len(back) + len(end), 2))
    _add(out, back * .8, 0)
    _add(out, end, seconds)
    return finish(out, .7)


SCALE = np.array([0, 2, 4, 7, 9])  # Five notes that agree with one another, whatever the order.


def shimmer(seconds: float = 2.0, after: float = 1.2, key: float = 1046.5) -> np.ndarray:
    """A point of light writing: small bells, one after another and rising a little, moving from left to right with the
    pen, over a breath of bright air."""
    luck = np.random.default_rng(104)
    total = seconds + after
    out = np.zeros((_count(total), 2))
    at, step = .02, 0
    while at < seconds:
        q = at / seconds
        note = int(np.clip(3 + 6 * q + luck.integers(-2, 3), 0, 14))
        hz = key * 2 ** ((SCALE[note % 5] + 12 * (note // 5)) / 12)
        bell = ring([(hz, 1, .42), (hz * 2.003, .35, .25), (hz * 3.01, .16, .14), (hz * 5.43, .07, .05)], 1.2, .004)
        _add(out, _pan(bell * luck.uniform(.25, .6) * (1.15 if step % 4 == 0 else .8), -.7 + 1.4 * q + luck.uniform(-.12, .12)), at)
        at += luck.uniform(.055, .12)
        step += 1
    glint = wander(total, 9, luck)
    glow = air(total, lambda hz, at: _smooth(0, .15, at) * (1 - _smooth(seconds, total, at)) * band(hz, 8200, .55) * (.5 + glint(at)), luck, wide=1)
    return finish(hall(out + .22 * glow, 2.0, .7, luck, 9000), .6)


def ribbons(seconds: float = 5.0) -> np.ndarray:
    """Light flying round someone: a warm, breathing chord that circles the head, with a little brightness on its way
    past."""
    luck = np.random.default_rng(105)
    count = _count(seconds)
    t = np.arange(count) / RATE
    out = np.zeros((count, 2))
    for n, (hz, much) in enumerate(((146.8, .8), (220, .7), (293.7, .55), (370, .3), (440, .3), (587.3, .14))):
        turn = 2 * np.pi * (.34 + .05 * n) * t + n * 1.1
        voice = sum(np.sin(2 * np.pi * hz * off * t + n) for off in (.9965, 1, 1.0035)) / 3
        out += _pan(voice * much * (.62 + .38 * np.cos(turn)), .8 * np.sin(turn))
    out += 1.1 * air(seconds, lambda hz, at: (.3 + .7 * np.sin(np.pi * .68 * at) ** 2) * band(hz, 2600 + 1200 * np.sin(2 * np.pi * .34 * at), .5), luck, wide=1) * .35
    return finish(hall(out, 1.6, .5, luck, 5000)[:count], .5)


def energy(seconds: float = 5.0) -> np.ndarray:
    """Power burning round someone: a low hum that beats, with a soft crackle on it."""
    luck = np.random.default_rng(106)
    count = _count(seconds)
    t = np.arange(count) / RATE
    out = np.zeros((count, 2))
    for side, off in ((0, .996), (1, 1.004)):
        tone = sum(much * np.sin(2 * np.pi * hz * (off if hz > 200 else 1) * t) for hz, much in ((55, 1), (110, .7), (165, .35), (220, .25), (330, .1)))
        out[:, side] = np.tanh(1.4 * tone) * (.75 + .25 * np.sin(2 * np.pi * 5.3 * t + .6 * side))
    burns = wander(seconds, 4, luck)
    out += .8 * air(seconds, lambda hz, at: (.4 + .6 * burns(at)) * band(hz, 700, 1.1), luck)
    for at in np.sort(luck.uniform(0, seconds, int(9 * seconds))):
        _add(out, _pan(ring([(luck.uniform(2500, 6500), 1, .004)], .03, .0003) * luck.uniform(.05, .3), luck.uniform(-.8, .8)), at)
    return finish(hall(out, 1.2, .3, luck, 4000)[:count], .5)


def sand(seconds: float = 2.6) -> np.ndarray:
    """People turning to dust: fine grains lifting off and streaming away to the right on a soft wind."""
    luck = np.random.default_rng(107)
    count = _count(seconds)
    t = np.arange(count) / RATE
    shape = lambda at: _smooth(0, .3 * seconds, at) * (1 - _smooth(.45 * seconds, seconds, at))
    grains = np.zeros(count)  # Each grain is one tick; thousands of them are the hiss of sand.
    number = int(5200 * seconds)
    where = luck.integers(0, count, number)
    grains[where] += luck.standard_normal(number) * shape(where / RATE) * luck.random(number) ** 2
    colour = np.fft.rfftfreq(count, 1 / RATE)
    grains = np.fft.irfft(np.fft.rfft(grains) * band(colour, 5600, .8), count)
    drift = -.35 + 1.1 * _smooth(.1 * seconds, seconds, t)
    out = 9 * _pan(grains, drift)
    blows = wander(seconds, 3, luck)
    wind = air(seconds, lambda hz, at: shape(at) * (.6 + .4 * blows(at)) * band(hz, 420 + 500 * shape(at), .9), luck, wide=.8)
    return finish(hall(out + .55 * wind * np.stack([1 - .35 * drift, 1 + .35 * drift], axis=1), .9, .25, luck, 7000), .55)


def rain(seconds: float = 6.0) -> np.ndarray:
    """Steady quiet rain: the wash of far drops, with near ones among them."""
    luck = np.random.default_rng(108)
    out = air(seconds, lambda hz, at: (.9 + .1 * np.sin(2 * np.pi * .23 * at)) * (.55 * band(hz, 1500, 1.5) + .6 * band(hz, 6500, 1.0)), luck, wide=1)
    for at in luck.uniform(0, seconds, int(55 * seconds)):
        hz = luck.uniform(900, 3800)
        drop = ring([(hz, 1, .006), (hz * 1.6, .4, .004)], .04, .0006) * luck.random() ** 2.5
        _add(out, _pan(drop * 1.6, luck.uniform(-1, 1)), at)
    return finish(out, .42)


def breeze(seconds: float = 6.0) -> np.ndarray:
    """A light wind with leaves in it, for petals, leaves and snow."""
    luck = np.random.default_rng(109)
    slow, quick, rustle = wander(seconds, .5, luck), wander(seconds, 1.7, luck), wander(seconds, 13, luck)
    gust = lambda at: .3 + .45 * slow(at) + .25 * quick(at)
    out = air(seconds, lambda hz, at: gust(at) * band(hz, 260 + 260 * gust(at), .9) + .3 * gust(at) ** 2 * band(hz, 4300, .8) * (.2 + rustle(at) ** 2), luck, wide=1)
    return finish(out, .42)


def night(seconds: float = 6.0) -> np.ndarray:
    """A warm night, for fireflies: crickets near and far."""
    luck = np.random.default_rng(110)
    count = _count(seconds)
    out = np.zeros((count, 2))
    t = np.arange(_count(.5)) / RATE
    for hz, where, loud, every, start in ((4350, -.6, .5, .62, .1), (4720, .7, .32, .71, .35), (4050, .1, .16, .55, .2), (5100, -.2, .1, .83, .5)):
        at = start
        while at < seconds:
            pulses = sum(np.exp(-((t - .02 - n * .034) / .0085) ** 2) for n in range(4))
            _add(out, _pan(np.sin(2 * np.pi * hz * t) * pulses * loud * luck.uniform(.75, 1), where), at)
            at += every * luck.uniform(.95, 1.06)
    out += .3 * air(seconds, lambda hz, at: band(hz, 300, 1.2), luck)
    return finish(hall(out, .8, .35, luck, 6000)[:count], .3)


def page(seconds: float = 1.5) -> np.ndarray:
    """A page of a book turning: it is lifted, swings over with a little air, and settles."""
    luck = np.random.default_rng(111)
    total = seconds + .35
    crackle = wander(total, 45, luck)
    q = lambda at: np.clip(at / seconds, 0, 1)
    swing = lambda at: np.sin(np.pi * q(at)) ** 1.6 * (at < seconds)
    out = air(total, lambda hz, at: swing(at) * (.35 + .65 * crackle(at) ** 2) * band(hz, 2100 + 2300 * q(at), 1.0), luck, wide=.5)
    out += .6 * air(total, lambda hz, at: swing(at) * band(hz, 520, .8), luck, wide=.5)
    out += 1.5 * air(total, lambda hz, at: np.exp(-at / .05) * band(hz, 3300, 1.1), luck, wide=.3)  # Fingers at its edge.
    _add(out, 1.7 * air(.3, lambda hz, at: np.exp(-at / .035) * (band(hz, 900, 1.3) + .4 * band(hz, 4200, 1)), luck, wide=.4), seconds * .93)
    drift = .55 - 1.1 * _smooth(0, seconds, np.arange(len(out)) / RATE)  # From the right hand to the left.
    return finish(hall(out * np.stack([1 - .6 * drift, 1 + .6 * drift], axis=1), .5, .16, luck, 5000), .5)


def shut(seconds: float, lands: float) -> np.ndarray:
    """The pages run back and the cover closes on them with a soft thud at `lands`."""
    luck = np.random.default_rng(112)
    out = np.zeros((_count(max(seconds, lands + .8)), 2))
    runs = max(.4, lands - 1.0)
    for n, at in enumerate(np.linspace(0, runs, max(2, int(runs / .11)))):
        _add(out, luck.uniform(.5, .8) * air(.22, lambda hz, t: np.exp(-t / .05) * _smooth(0, .02, t) * band(hz, luck.uniform(1800, 3600), 1.1), luck, wide=.5), at)
    _add(out, .9 * air(.9, lambda hz, at: _smooth(0, .8, at) * (at < .85) * band(hz, 420, .9), luck, wide=.5), max(0, lands - .85))
    t = np.arange(_count(.7)) / RATE
    thud = np.sin(2 * np.pi * np.cumsum(74 + 70 * np.exp(-t / .02)) / RATE) * np.exp(-t / .11) * np.minimum(1, t / .002)
    _add(out, _pan(2.6 * thud, 0), lands)
    _add(out, 3 * air(.25, lambda hz, at: np.exp(-at / .028) * band(hz, 700, 1.4), luck, wide=.3), lands)
    return finish(hall(out, .7, .2, luck, 3000), .6)


def pour(seconds: float = 2.4) -> np.ndarray:
    """Liquid gold poured into letters: a thick stream that gurgles as they fill, hissing where it lands, and at the end
    the ring of metal that has set."""
    luck = np.random.default_rng(113)
    total = seconds + 1.6
    flows = lambda at: _smooth(0, .18, at) * (1 - _smooth(.8 * seconds, 1.02 * seconds, at))
    thick, quick = wander(total, 7, luck), wander(total, 19, luck)
    out = 1.3 * air(total, lambda hz, at: flows(at) * (.45 + .55 * thick(at)) * band(hz, 260 + 240 * quick(at) + 160 * np.clip(at / seconds, 0, 1), .75), luck, wide=.5)
    out += .16 * air(total, lambda hz, at: np.maximum(flows(at) * (.4 + .6 * quick(at)), .5 * (at > seconds) * np.exp(-(at - seconds) / .35)) * band(hz, 6200, .8), luck, wide=1)
    at = .05
    while at < .95 * seconds:  # Bubbles, higher as the letters fill.
        t = np.arange(_count(.12)) / RATE
        hz = luck.uniform(190, 520) * (1 + .7 * at / seconds)
        glug = np.sin(2 * np.pi * np.cumsum(hz * (1 + 1.4 * t / .12)) / RATE) * np.exp(-t / .03) * np.minimum(1, t / .004)
        _add(out, _pan(glug * luck.uniform(.10, .34), -.6 + 1.2 * at / seconds + luck.uniform(-.2, .2)), at)
        at += luck.uniform(.03, .09)
    for n, (hz, much) in enumerate(((523.3, .5), (784, .38), (1046.5, .34), (1568, .2))):
        _add(out, _pan(much * .55 * ring([(hz, 1, 1.0), (hz * 2.76, .28, .4), (hz * 5.4, .12, .16)], 1.6, .003), (-.4, .3, -.1, .45)[n]), seconds * .98 + .035 * n)
    return finish(hall(out, 1.4, .35, luck, 6000), .6)


def thunder(seconds: float = 4.0, lands: float = 1.05) -> np.ndarray:
    """Two lesser cracks when there is time for them, the great one at `lands`, and its thunder rolling away."""
    luck = np.random.default_rng(114)
    total = max(seconds, lands + 1.5)
    out = np.zeros((_count(total), 2))

    def crack(at, much, where):
        snap = air(.5, lambda hz, t: np.exp(-t / .016) * band(hz, 3600, 2.0) + .55 * np.exp(-t / .07) * band(hz, 1300, 1.4), luck, wide=.5)
        _add(out, snap * 3.2 * much * np.array([1 - .5 * where, 1 + .5 * where]), at)
        for n in range(int(10 * much)):  # It tears rather than knocks.
            _add(out, air(.05, lambda hz, t: np.exp(-t / .006) * band(hz, luck.uniform(1800, 6000), 1.0), luck, wide=.8) * 2.0 * much * luck.random(), at + luck.exponential(.06))
    if lands > .5:
        crack(lands * .1 / .66, .30, -.6)
        crack(lands * .36 / .66, .38, .6)
    crack(lands, 1.0, 0)
    after = total - lands
    rolls = wander(after, 6, luck)
    roll = air(after, lambda hz, at: _smooth(0, .05, at) * np.exp(-at / (.36 * after)) * (.35 + .65 * rolls(at)) * (band(hz, 62, .8) + .6 * band(hz, 150, .9) + .18 * band(hz, 420, .9)), luck, wide=.7)
    _add(out, 3.6 * roll, lands)
    t = np.arange(_count(min(1.2, after))) / RATE
    _add(out, _pan(2.0 * np.sin(2 * np.pi * np.cumsum(36 + 70 * np.exp(-t / .05)) / RATE) * np.exp(-t / .3) * np.minimum(1, t / .002), 0), lands)
    hum = np.arange(len(out)) / RATE
    buzz = np.tanh(2.2 * np.sin(2 * np.pi * 100 * hum)) * .06 * _smooth(0, .05, hum) * np.where(hum < lands, .5, np.exp(-np.maximum(0, hum - lands) / .6))
    out += (buzz * (.6 + .4 * wander(total, 24, luck)(hum)))[:, None]
    out = np.tanh(3.0 * out / np.abs(out).max())  # Its first crack is a hair's breadth of a spike: loud all through rather than sharp at one point.
    return finish(hall(out, 1.8, .4, luck, 3200)[:len(out)] * (1 - _smooth(total - .6, total, hum))[:, None], .88)


def petals(seconds: float = 2.4) -> np.ndarray:
    """Flowers blown in on the wind and settling: a soft gust that rises and falls, their rustle, and a few warm bells."""
    luck = np.random.default_rng(115)
    total = seconds + 1.0
    gust = lambda at: np.sin(np.pi * np.clip(at / (1.05 * seconds), 0, 1)) ** 1.3
    flutter, slow = wander(total, 22, luck), wander(total, 2.5, luck)
    out = air(total, lambda hz, at: gust(at) * (.6 + .4 * slow(at)) * band(hz, 330 + 520 * gust(at), .9), luck, wide=.9)
    out += .55 * air(total, lambda hz, at: gust(at) * flutter(at) ** 2 * band(hz, 4700, .7), luck, wide=1)
    for n, at in enumerate(np.linspace(.35, 1.0, 6) * seconds):
        hz = 392 * 2 ** ((SCALE[(n * 2) % 5] + 12 * (n // 3)) / 12)
        _add(out, _pan(.17 * ring([(hz, 1, .7), (hz * 2.0, .3, .35), (hz * 3.01, .10, .18)], 1.0, .008), -.5 + .2 * n), at)
    return finish(hall(out, 1.5, .5, luck, 6000), .5)


VERSION = 1
LONGEST = 120.0
# Those that land on a moment are given it; the steady ones only a length, and the timeline fades them in and out.
KINDS = {
    'titles': titles, 'flight': lambda seconds, lands: rush(lands, max(.4, seconds - lands)), 'glass': lambda seconds, lands: glass(lands, seconds),
    'gather': lambda seconds, lands: gather(seconds), 'shimmer': lambda seconds, lands: shimmer(seconds), 'sand': lambda seconds, lands: sand(seconds),
    'ribbons': lambda seconds, lands: ribbons(seconds), 'energy': lambda seconds, lands: energy(seconds), 'rain': lambda seconds, lands: rain(seconds),
    'breeze': lambda seconds, lands: breeze(seconds), 'night': lambda seconds, lands: night(seconds),
    'page': lambda seconds, lands: page(seconds), 'shut': shut,
    'pour': lambda seconds, lands: pour(seconds), 'thunder': thunder, 'petals': lambda seconds, lands: petals(seconds), 'portal': portal, 'teleport': teleport,
    'halt': halt, 'resume': resume,
}
_one = threading.Lock()  # Two pages asking for the same sound: it is made once.


def made(kind: str, seconds: float, lands: float = 0.0) -> dict:
    """The sound in Kanaa's store: {asset_id, duration}."""
    from app.services.sound_effect_service import _store, _write_wav
    if kind not in KINDS:
        raise ValueError('Unknown effect sound.')
    seconds, lands = round(min(LONGEST, max(.3, seconds)), 1), round(max(0.0, lands), 2)
    asset_id = hashlib.sha256(f'effect-sound:{kind}:{seconds}:{lands}:v{VERSION}'.encode()).hexdigest()[:32]
    target = _store(asset_id)
    with _one:
        if not target.is_file():
            _write_wav(target, KINDS[kind](seconds, lands))
    with wave.open(str(target)) as sound:
        return {'asset_id': asset_id, 'duration': round(sound.getnframes() / sound.getframerate(), 3)}
