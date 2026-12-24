"""When each lyric line is really sung, for lyrics that are already on the video but early, late or drifting.

The words are known, so nothing is guessed at: the speech model is only asked where in the song each of them is (its own
attention, Whisper's word timing), a stretch of the song at a time around where the lines are now. A line's start is then
settled on the moment the voice begins. A held note from the line before pulls the first sound early, so the start is
worked back from where that sound ends. Every line is listened for three times, over different stretches; where the three
disagree the line is not trusted, and the person is asked.

Runs as a worker (python -m app.services.lyric_timing), apart from OpenCV's own FFmpeg libraries.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np

RATE, HOP = 16000, 160  # The voice at 16 kHz; its loudness every hundredth of a second.
FRAMES = 3000  # What the model hears at once: 30 seconds.
PASSES = ((20.0, 0.0), (13.0, 0.0), (20.0, 0.7))  # The longest stretch, and how far its lines are moved first.
PAD = 1.5
QUIET = 22  # Decibels under the loud parts of the voice that count as silence.
BACK = 0.4  # How long before its first letter is over a line may begin.
SWALLOWED = 0.9  # A first letter held longer than this is the end of something else.
AGREE = 0.25
FAR = 1.5  # A line moved further than this is for the person's ear.
CLEAR = 0.7  # A move of more than SMALL needs the line's own words recognised this well.
SMALL = 0.4
LONGEST_SHIFT, SHIFT_GAIN = 15.0, 0.12


def loudness(samples: np.ndarray) -> np.ndarray:
    count = len(samples) // HOP
    level = np.sqrt((samples[:count * HOP].reshape(count, HOP) ** 2).mean(1) + 1e-12)
    return 20 * np.log10(np.convolve(level, np.ones(5) / 5, 'same') + 1e-6)


def _runs(flags: np.ndarray, value: bool) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.r_[0, (flags == value).astype(int), 0]))
    return list(zip(edges[::2], edges[1::2]))


def singing(level: np.ndarray) -> np.ndarray:
    """Whether the voice is heard, each hundredth of a second: breaths between letters and clicks are left out."""
    heard = level > np.percentile(level, 92) - QUIET
    for a, b in _runs(heard, False):
        if b - a < 12 and a > 0 and b < len(heard):
            heard[a:b] = True
    for a, b in _runs(heard, True):
        if b - a < 8:
            heard[a:b] = False
    return heard


def settle(times: np.ndarray, first: int, heard: np.ndarray, level: np.ndarray) -> float:
    """The moment a line begins. times: when each of its sounds starts; first: the sound after its first letter."""
    first = min(first, len(times) - 1)
    for n in range(1, min(4, len(times))):  # Its first sounds may lie seconds back, in a note held before the line.
        if times[n] - times[n - 1] > SWALLOWED:
            first = max(first, n)
    over = float(times[first])
    # The last breath that ends close by; for a first letter held long, one further back.
    for back in (BACK, SWALLOWED + 0.1):
        a, b = max(9, int(max(times[0] - 0.3, over - back) * 100)), min(len(heard) - 9, int((over + 0.12) * 100))
        begins = [n for n in range(a, b) if heard[n] and not heard[n - 1]]
        if begins:
            return begins[-1] / 100
    a = max(a, int((over - BACK) * 100))
    if over - times[0] < 0.3 or b <= a:
        return float(times[0]) if over - times[0] < SWALLOWED else over
    return max(range(a, b), key=lambda n: level[n:n + 8].mean() - level[n - 8:n].mean()) / 100


def whole_shift(starts: np.ndarray, heard: np.ndarray, spans: list[tuple[float, float]]) -> float:
    """How far off all the lines are together: the move that best lays line starts on the voice's beginnings and the
    lines themselves on singing. 0 unless another place is clearly better."""
    begins = np.zeros(len(heard))
    begins[np.flatnonzero(np.diff(heard.astype(int)) > 0)] = 1
    near = np.convolve(begins, np.exp(-np.linspace(-2.5, 2.5, 81) ** 2), 'same')
    sung = np.r_[0, np.cumsum(heard.astype(float))]
    size = len(heard)

    def score(by: float) -> float:
        at = ((starts + by) * 100).astype(int)
        inside = at[(at >= 0) & (at < size)]
        a, b = (np.clip(((np.array([span[n] for span in spans]) + by) * 100).astype(int), 0, size) for n in (0, 1))
        during, length = (sung[b] - sung[a]).sum(), max(1, (b - a).sum())
        return near[inside].sum() / len(starts) + during / length - (sung[-1] - during) / max(1, size - length)
    moves = np.arange(-LONGEST_SHIFT, LONGEST_SHIFT + 0.05, 0.1)
    best = max(moves, key=score)
    return float(best) if abs(best) > 0.6 and score(best) > max(score(by) for by in np.arange(-0.5, 0.55, 0.1)) + SHIFT_GAIN else 0.0


def together(found: list[list[dict[str, Any]]], now: list[dict[str, Any]], shift: float = 0.0) -> list[dict[str, Any]]:
    """One answer for each line from every pass: the middle one, and whether to trust it."""
    lines = []
    for n, line in enumerate(now):
        heard = sorted((each[n] for each in found), key=lambda one: one['start'])
        middle = heard[len(heard) // 2]
        same = heard[-1]['start'] - heard[0]['start'] <= AGREE
        near = middle['start'] - line['start'] - shift
        sure = same and abs(near) <= FAR and (middle['clear'] >= CLEAR or abs(near) <= SMALL)
        lines.append({**middle, 'sure': bool(sure)})
    # Lines are sung one after another: one that would begin before the last trusted line is not trusted.
    last = -1.0
    for line in lines:
        if line['sure'] and line['start'] <= last + 0.05:
            line['sure'] = False
        if line['sure']:
            last = line['start']
    return lines


class Listener:
    """The speech model, asked where known words are."""

    def __init__(self, model_name: str, cache: Path, language: str):
        from faster_whisper import WhisperModel
        from faster_whisper.tokenizer import Tokenizer
        self.model = WhisperModel(model_name, device='cpu', compute_type='int8', download_root=str(cache), cpu_threads=4)
        self.tokens = Tokenizer(self.model.hf_tokenizer, True, task='transcribe', language=language)

    def words(self, text: str) -> list[list[int]]:
        return [self.tokens.encode(' ' + word) for word in text.split()]

    def first_letter(self, tokens: list[int]) -> int:
        """How many sounds make the first letter: a Tamil letter can be several."""
        count = 1
        while count < len(tokens) and not self.tokens.decode(tokens[:count]).strip().replace('\ufffd', ''):
            count += 1
        return count

    def find(self, samples: np.ndarray, start: float, end: float, lines: list[list[list[int]]]) -> list[tuple[np.ndarray, float]]:
        """For each line, when each of its sounds begins (and the last one ends), and how clearly its words are there."""
        start = max(0.0, start)
        features = self.model.feature_extractor(samples[int(start * RATE):int(end * RATE)])[:, :FRAMES]
        frames = features.shape[-1]
        encoded = self.model.encode(np.pad(features, ((0, 0), (0, FRAMES - frames))))
        flat = [[token for word in line for token in word] for line in lines]
        result = self.model.model.align(encoded, self.tokens.sot_sequence, [sum(flat, [])], frames)[0]
        sound, frame = np.array(result.alignments).T
        times = frame[np.pad(np.diff(sound), (1, 0), constant_values=1).astype(bool)] * 0.02 + start
        found, at = [], 0
        for line in flat:
            found.append((times[at:at + len(line) + 1], float(np.mean(result.text_token_probs[at:at + len(line)]))))
            at += len(line)
        return found


def listen(listener: Any, samples: np.ndarray, lines: list[dict[str, Any]], on_progress: Callable[..., None] = lambda **values: None) -> dict[str, Any]:
    """lines: text, start and end, in the song's seconds, in order. Each comes back with start, end, words and sure."""
    level = loudness(samples)
    heard = singing(level)
    shift = whole_shift(np.array([line['start'] for line in lines]), heard, [(line['start'], line['end']) for line in lines])
    spoken = [listener.words(line['text']) for line in lines]
    passes = []
    for turn, (most, by) in enumerate(PASSES):
        at = [{'start': line['start'] + shift + by, 'end': line['end'] + shift + by} for line in lines]
        found: list[dict[str, Any]] = []
        n = 0
        while n < len(at):
            stop = n + 1
            while stop < len(at) and at[stop]['end'] - at[n]['start'] <= most:
                stop += 1
            # The line before and the one after are listened for too, so no line is the first or last thing heard.
            before = n - 1 if n and at[n]['start'] - at[n - 1]['start'] < 6 else n
            after = stop + 1 if stop < len(at) and at[stop]['end'] - at[before]['start'] < 26 else stop
            begin = at[before]['start'] - PAD
            pieces = listener.find(samples, begin, min(at[after - 1]['end'] + PAD, begin + 30), spoken[before:after])[n - before:stop - before]
            for line, (times, clear) in zip(spoken[n:stop], pieces):
                counts = np.cumsum([0, *(len(word) for word in line)])
                start = settle(times, listener.first_letter(sum(line, [])), heard, level)
                words = [round(max(0.0, float(times[min(count, len(times) - 1)]) - start), 3) for count in counts[:-1]]
                found.append({'start': round(start, 3), 'end': round(max(float(times[-1]), start + 0.1), 3), 'words': [0.0, *np.maximum.accumulate(words[1:]).tolist()] if len(words) > 1 else [0.0], 'clear': round(clear, 3)})
            n = stop
            on_progress(progress=int(100 * (turn + n / len(at)) / len(PASSES)))
        passes.append(found)
    return {'lines': together(passes, lines, shift), 'shift': round(shift, 2)}


def read(audio: Path) -> np.ndarray:
    decoded = subprocess.run([shutil.which('ffmpeg') or 'ffmpeg', '-nostdin', '-v', 'error', '-i', str(audio), '-vn', '-ar', str(RATE), '-ac', '1', '-f', 'f32le', '-'], capture_output=True, check=True, timeout=180)
    samples = np.frombuffer(decoded.stdout, dtype=np.float32).copy()
    if len(samples) < RATE:
        raise ValueError('This song could not be read.')
    return samples


if __name__ == '__main__':
    def emit(**values):
        print(json.dumps(values, ensure_ascii=False), flush=True)
    try:
        audio, model, cache, language = sys.argv[1:5]
        emit(result=listen(Listener(model, Path(cache), language), read(Path(audio)), json.load(sys.stdin), emit))
    except Exception as exc:  # noqa: BLE001 - the reason goes to the person through the job.
        emit(error=str(exc))
        raise SystemExit(1)
