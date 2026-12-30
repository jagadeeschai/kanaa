"""Where a song's beats are. Found from what is struck, led by the drum, over the whole song at once; checked against the
separated drums of ten songs, where following whatever starts to sound landed between the drums in several of them."""
from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

SAMPLE_RATE = 11025
FRAME_SIZE = 1024
HOP_SIZE = 128
HOP = HOP_SIZE / SAMPLE_RATE  # Seconds.
BATCH_FRAMES = 4096
DRUM = 30, 130  # Hz: where a kick or a parai is felt.
STEADY = 100  # How strongly the beats keep their spacing.
MIN_BPM, MAX_BPM = 60, 180
# Tempo estimates pull toward a natural pulse rather than double or half time.
PREFERRED_BPM = 110
DECODE_TIMEOUT_SECONDS = 120


def onset_strength(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """How much is struck in each hop: over all the sound, and in the drum's own low part. A strike stands upright in the
    spectrum and a held note lies flat, so each place counts by how upright it is; sung words and strings count little."""
    frame_count = max(0, (len(samples) - FRAME_SIZE) // HOP_SIZE)
    if not frame_count:
        return np.zeros(0), np.zeros(0)
    window = np.hanning(FRAME_SIZE).astype(np.float32)
    magnitude = np.empty((frame_count, FRAME_SIZE // 2 + 1), np.float32)
    for first in range(0, frame_count, BATCH_FRAMES):
        starts = np.arange(first, min(first + BATCH_FRAMES, frame_count)) * HOP_SIZE
        magnitude[first:first + len(starts)] = np.abs(np.fft.rfft(samples[starts[:, None] + np.arange(FRAME_SIZE)] * window, axis=1))
    flat, upright = cv2.blur(magnitude, (1, 17)) ** 2, cv2.blur(magnitude, (17, 1)) ** 2
    struck = np.log1p(magnitude * (upright / (flat + upright + 1e-9)))
    rises = np.maximum(np.diff(struck, axis=0, prepend=struck[:1]), 0)
    pitch = np.fft.rfftfreq(FRAME_SIZE, 1 / SAMPLE_RATE)
    return rises.sum(axis=1), rises[:, (pitch >= DRUM[0]) & (pitch < DRUM[1])].sum(axis=1)


def _evened(strength: np.ndarray) -> np.ndarray:
    """Against its own second, so a quiet verse counts as much as a loud chorus."""
    around = np.ones(87) / 87
    left = np.maximum(0, strength - np.convolve(strength, around, 'same'))
    return left / (left.std() + 1e-9)


def _tempos(strength: np.ndarray) -> list[int]:
    """The likeliest spacings of the beats, in hops."""
    centered = strength - strength.mean()
    spectrum = np.fft.rfft(centered, n=2 * len(centered))
    correlation = np.fft.irfft(spectrum * np.conj(spectrum))[:len(centered)]
    lags = np.arange(int(60 / MAX_BPM / HOP), min(int(60 / MIN_BPM / HOP), len(correlation) - 1) + 1)
    likely = correlation[lags] * np.exp(-0.5 * (np.log2(60 / (lags * HOP) / PREFERRED_BPM) / 0.7) ** 2)
    peaks = [n for n in range(1, len(likely) - 1) if likely[n] >= likely[n - 1] and likely[n] > likely[n + 1]]
    return [int(lags[n]) for n in sorted(peaks, key=lambda n: -likely[n])[:2]] or [int(lags[np.argmax(likely)])]


def _track(strength: np.ndarray, period: int) -> np.ndarray:
    """The one path through the whole song that lands on the most, its steps staying close to `period`: no early mistake
    is carried along, as it was when each beat was looked for just after the last."""
    back = np.arange(-2 * period, -period // 2 + 1)
    cost = -STEADY * np.log(-back / period) ** 2
    best, came = strength.copy(), np.full(len(strength), -1)
    for at in range(2 * period, len(strength)):
        ways = best[at + back] + cost
        way = int(np.argmax(ways))
        best[at] += ways[way]
        came[at] = at + back[way]
    at, path = len(strength) - period + int(np.argmax(best[-period:])), []
    while at >= 0:
        path.append(at)
        at = came[at]
    return np.array(path[::-1])


def beats_from_strength(strengths: tuple[np.ndarray, np.ndarray]) -> tuple[list[float], float]:
    everything, drum = strengths
    if len(everything) < int(4 / HOP) or not everything.any():
        return [], 0.0
    both = everything / (everything.std() + 1e-9) + drum / (drum.std() + 1e-9)
    whole, led = _evened(everything), _evened(both)

    def lands(path: np.ndarray) -> float:
        on = sum(float(np.mean([one[max(0, at - 2):at + 3].max() for at in path])) for one in (whole, led))
        return on * math.exp(-0.5 * (math.log2(60 / (float(np.median(np.diff(path))) * HOP) / PREFERRED_BPM) / 1.1) ** 2)
    paths = [path for period in dict.fromkeys([*_tempos(everything), *_tempos(both)]) if len(path := _track(led, period)) > 2]
    if not paths:
        return [], 0.0
    path = max(paths, key=lands)
    # A frame registers an onset once it reaches the middle of the frame.
    beats = [round(float(at) * HOP + FRAME_SIZE / 2 / SAMPLE_RATE, 3) for at in path]
    return beats, round(60 / float(np.mean(np.diff(beats))), 1)


def detect_beats(audio: Path) -> tuple[list[float], float]:
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise ValueError('Beat detection requires ffmpeg on the server.')
    decoded = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-i', str(audio), '-vn', '-ac', '1', '-ar', str(SAMPLE_RATE), '-f', 'f32le', '-'],
                             capture_output=True, timeout=DECODE_TIMEOUT_SECONDS)
    if decoded.returncode:
        raise ValueError('The song could not be read for beat detection.')
    return beats_from_strength(onset_strength(np.frombuffer(decoded.stdout, dtype=np.float32)))
