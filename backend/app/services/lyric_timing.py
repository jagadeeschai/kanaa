"""When each lyric line is really sung, for lyrics that are already on the video but early, late or drifting.

The words are known, so nothing is guessed at: the speech model is only asked where in the song each of them is (its own
attention, Whisper's word timing), a stretch of the song at a time around where the lines are now. A line's start is then
settled on the moment the voice begins. A held note from the line before pulls the first sound early, so the start is
worked back from where that sound ends. Every line is listened for three times, over different stretches; where the three
disagree the line is not trusted. Such a line is listened for again where the other times its chorus is sung put it
(a chorus comes back with its lines spaced as before), and if that does not settle it the person is asked.

Runs as a worker (python -m app.services.lyric_timing), apart from OpenCV's own FFmpeg libraries.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unicodedata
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
TOGETHER = 0.4  # No line is sung and over in less than this.
FAR = 1.5  # A line moved further than this is for the person's ear.
CLEAR = 0.7  # A move of more than SMALL needs the line's own words recognised this well.
SMALL = 0.4
LEAST = 0.5  # Under this a line found from a guess is not trusted, however near the guess it is.
LONGEST_SHIFT, SHIFT_GAIN = 15.0, 0.12
AGAIN = 3  # How often the unsure lines are listened for again, from better places.
ROUNDS, HELD = 2, 0.55  # Finding lines from a rough guess: how often, and how clearly a line is heard to be held in place.
FASTEST, SLOWEST = 0.03, 0.25  # Seconds a letter is sung in.
SAME_TUNE = 0.35  # A chorus comes back with its lines this evenly spaced, or the places it gives are not used.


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
        lines.append({**middle, 'sure': bool(sure), 'same': same})
    return in_order(lines)


def in_order(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lines are sung one after another: one that would begin before the last trusted line is not trusted. Of two that
    would begin almost together, the less clear one is not."""
    last: dict[str, Any] | None = None
    for line in lines:
        if not line['sure']:
            continue
        if last and line['start'] < last['start'] + TOGETHER:
            line['sure'] = False
            if line['start'] <= last['start'] + 0.05 or line['clear'] <= last['clear']:
                continue
            line['sure'], last['sure'] = True, False
        last = line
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


def _once(listener: Any, samples: np.ndarray, at: list[dict[str, Any]], spoken: list, heard: np.ndarray, level: np.ndarray, most: float, on_part: Callable[[float], None], wanted: set[int] | None = None) -> list[dict[str, Any]]:
    """Every line listened for once, near where `at` has it, in stretches of up to `most` seconds. wanted: only the
    stretches with one of these lines; the other lines come back as {}."""
    found: list[dict[str, Any]] = []
    n = 0
    while n < len(at):
        stop = n + 1
        while stop < len(at) and at[stop]['end'] - at[n]['start'] <= most:
            stop += 1
        if wanted is not None and wanted.isdisjoint(range(n, stop)):
            found += [{}] * (stop - n)
            n = stop
            continue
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
        on_part(n / len(at))
    return found


def listen(listener: Any, samples: np.ndarray, lines: list[dict[str, Any]], on_progress: Callable[..., None] = lambda **values: None, shift: float | None = None, chorus: bool = True) -> dict[str, Any]:
    """lines: text, start and end, in the song's seconds, in order. Each comes back with start, end, words and sure.
    shift: how far off they all are together, when that is known already. chorus: a line that is not sure is also looked
    for where the other times its chorus is sung put it."""
    level = loudness(samples)
    heard = singing(level)
    if shift is None:
        shift = whole_shift(np.array([line['start'] for line in lines]), heard, [(line['start'], line['end']) for line in lines])
    spoken = [listener.words(line['text']) for line in lines]
    passes, turns = [], len(PASSES) + chorus
    for turn, (most, by) in enumerate(PASSES):
        at = [{'start': line['start'] + shift + by, 'end': line['end'] + shift + by} for line in lines]
        passes.append(_once(listener, samples, at, spoken, heard, level, most, lambda part: on_progress(progress=int(100 * (turn + part) / turns))))
    found = together(passes, lines, shift)
    if chorus:
        at = [{'start': line['start'] + shift, 'end': line['end'] + shift} for line in lines]
        found, _ = again(listener, samples, [line['text'] for line in lines], found, at, False, lambda part: on_progress(progress=int(100 * (turns - 1 + part) / turns)))
    return {'lines': found, 'shift': round(shift, 2)}


def repeats(texts: list[str]) -> list[tuple[int, int, int]]:
    """Where two or more lines come again in the same order, such as a chorus: (first line, the line it comes again at, how many)."""
    said = [''.join(character for character in text.casefold() if character.isalpha() or unicodedata.category(character)[0] == 'M') for text in texts]
    found = []
    for a in range(len(said)):
        for b in range(a + 1, len(said)):
            if said[a] != said[b] or (a and said[a - 1] == said[b - 1]):
                continue
            count = 1
            while b + count < len(said) and said[a + count] == said[b + count]:
                count += 1
            if count > 1:
                found.append((a, b, count))
    return found


def from_chorus(starts: dict[int, float], wanted: set[int], choruses: list[tuple[int, int, int]]) -> dict[int, float]:
    """Where wanted lines begin by the other times they are sung: a chorus comes back with its lines spaced as before,
    so two lines of it that are known both times say how far apart the two are."""
    told = {}
    for n in wanted:
        places = []
        for first, second, count in choruses:
            for here, there in ((first, second), (second, first)):
                i = n - here
                if not 0 <= i < count or there + i not in starts:
                    continue
                apart = [starts[here + k] - starts[there + k] for k in sorted(range(count), key=lambda k: abs(k - i)) if k != i and here + k in starts and there + k in starts][:3]
                if len(apart) > 1 and max(apart[:2]) - min(apart[:2]) <= SAME_TUNE:
                    places.append(starts[there + i] + float(np.median(apart if max(apart) - min(apart) <= SAME_TUNE else apart[:2])))
        if places and max(places) - min(places) <= SAME_TUNE:
            told[n] = float(np.median(places))
    return told


def in_turn(found: dict[int, tuple[float, float, float]], letters: np.ndarray) -> dict[int, tuple[float, float]]:
    """Of lines found at (start, end, how clearly), the clearest set that can be sung one after another."""
    worth: dict[int, float] = {}
    came: dict[int, int | None] = {}
    for n in sorted(found):
        worth[n], came[n] = found[n][2], None
        for k in worth:
            if k < n and found[k][0] + letters[k:n].sum() * FASTEST < found[n][0] and worth[k] + found[n][2] > worth[n]:
                worth[n], came[n] = worth[k] + found[n][2], k
    n, kept = max(worth, key=worth.get, default=None), {}
    while n is not None:
        kept[n] = found[n][:2]
        n = came[n]
    return kept


def spread(known: dict[int, tuple[float, float]], letters: np.ndarray, heard: np.ndarray) -> list[dict[str, float]]:
    """Every line's place: the known ones where they are, the others shared over the singing between them by their length."""
    count, clock = len(letters), np.arange(len(heard) + 1) / 100
    sung = np.r_[0, np.cumsum(heard.astype(float))] / 100
    at: list[dict[str, float]] = [{'start': 0.0, 'end': 0.0} for _ in range(count)]
    for n, (start, end) in known.items():
        at[n] = {'start': start, 'end': end}
    edges = [-1, *sorted(known), count]
    for a, b in zip(edges, edges[1:]):
        if b - a < 2:
            continue
        left, right = known[a][1] if a >= 0 else 0.0, known[b][0] if b < count else clock[-1]
        right = max(right, left + 0.1 * (b - a))
        first, last = np.interp([left + (0.15 if a >= 0 else 0.0), right], clock, sung)  # Not on the last breath of the line before.
        parts = np.r_[0, np.cumsum(letters[a + 1:b])] / letters[a + 1:b].sum()
        cuts = [float(clock[min(len(clock) - 1, np.searchsorted(sung, first + (last - first) * part + 0.02))]) for part in parts] if last - first > 0.5 else [left + (right - left) * part for part in parts]
        for n, start, end in zip(range(a + 1, b), cuts, cuts[1:]):
            start = min(max(left, start), right)
            at[n] = {'start': start, 'end': max(start + 0.3, min(end, start + letters[n] * SLOWEST + 1))}
    return at


def search(listener: Any, samples: np.ndarray, lines: list[dict[str, Any]], on_progress: Callable[..., None] = lambda **values: None) -> dict[str, Any]:
    """listen, for lines whose times are only a first guess (`review` marks the worst of them) and may be half a minute
    out. The lines heard clearly are held, the others are shared over the singing between those and listened for again,
    a few times over. Each line also comes back with `near`: its best place when it is not sure."""
    level = loudness(samples)
    heard = singing(level)
    spoken = [listener.words(line['text']) for line in lines]
    letters = np.array([max(1, sum(character.isalnum() for character in line['text'])) for line in lines], float)
    turns = 1 + 2 * ROUNDS + 2 * len(PASSES)

    def once(at, most, turn):
        return _once(listener, samples, at, spoken, heard, level, most, lambda part: on_progress(progress=int(100 * (turn + part) / turns)))
    first = once(lines, PASSES[0][0], 0)
    found = {n: (line['start'], line['end'], 1.0) for n, line in enumerate(lines) if not line.get('review')}
    found.update({n: (one['start'], one['end'], one['clear']) for n, one in enumerate(first) if one['clear'] >= HELD})
    at = spread(in_turn(found, letters), letters, heard)
    for turn in range(ROUNDS):
        one, two = once(at, PASSES[0][0], 1 + 2 * turn), once(at, PASSES[1][0], 2 + 2 * turn)
        found = {n: (a['start'], a['end'], min(a['clear'], b['clear'])) for n, (a, b) in enumerate(zip(one, two)) if abs(a['start'] - b['start']) <= AGREE and min(a['clear'], b['clear']) >= HELD}
        at = spread(in_turn(found, letters), letters, heard)
    done = turns - 2 * len(PASSES)
    result = listen(listener, samples, [{'text': line['text'], **place} for line, place in zip(lines, at)], lambda progress: on_progress(progress=(100 * done + progress * len(PASSES)) // turns), 0.0, False)
    result['lines'], at = again(listener, samples, [line['text'] for line in lines], result['lines'], at, True, lambda part: on_progress(progress=int(100 * (turns - (1 - part) * len(PASSES)) / turns)))
    return {**result, 'lines': [{**line, 'near': [round(place['start'], 3), round(place['end'], 3)]} for line, place in zip(result['lines'], at)]}


def again(listener: Any, samples: np.ndarray, texts: list[str], lines: list[dict[str, Any]], at: list[dict[str, float]], by_ear: bool, on_part: Callable[[float], None]) -> tuple[list[dict[str, Any]], list[dict[str, float]]]:
    """The lines that are not sure, listened for once more from better places: where the other times a chorus is sung put
    them and, with by_ear, where every listening heard them although the first guess was far away."""
    level = loudness(samples)
    heard = singing(level)
    spoken, choruses = [listener.words(text) for text in texts], repeats(texts)
    letters = np.array([max(1, sum(character.isalnum() for character in text)) for text in texts], float)
    lines, at = [{**line, 'sure': line['sure'] and not (by_ear and line['clear'] < LEAST)} for line in lines], list(at)
    for turn in range(AGAIN):
        known = {n: line['start'] for n, line in enumerate(lines) if line['sure']}
        unsure = {n for n in range(len(lines)) if n not in known}
        told = from_chorus(known, unsure, choruses)
        found = {n: (lines[n]['start'], lines[n]['end'], 3.0) for n in known}
        if by_ear:
            found.update({n: (lines[n]['start'], lines[n]['end'], lines[n]['clear']) for n in unsure if lines[n]['clear'] >= (HELD if lines[n]['same'] else CLEAR)})
        found.update({n: (start, start + letters[n] * SLOWEST / 2, 2.0) for n, start in told.items()})
        kept = in_turn(found, letters)
        wanted = unsure if by_ear else unsure & set(told) & set(kept)
        if not wanted:
            break
        places = spread(kept, letters, heard) if by_ear else [{'start': kept[n][0], 'end': kept[n][1]} if n in kept else at[n] for n in range(len(lines))]
        passes = [_once(listener, samples, [{key: value + by for key, value in place.items()} for place in places], spoken, heard, level, most, lambda part: on_part((turn + (each + part) / len(PASSES)) / AGAIN), wanted) for each, (most, by) in enumerate(PASSES)]
        better = False
        for n in sorted(wanted):
            line = together([[one[n]] for one in passes], [places[n]])[0]
            line['sure'] = line['sure'] and (n in told or not by_ear or line['clear'] >= LEAST)
            if not line['sure'] and n in told and n in kept and not (line['same'] and line['clear'] >= CLEAR):
                line = {**line, 'start': round(told[n], 3), 'end': round(max(told[n] + 0.3, min(line['end'], told[n] + letters[n] * SLOWEST + 1)), 3), 'sure': True}  # The tune alone.
            better = better or line['sure'] or abs(line['start'] - lines[n]['start']) > AGREE
            lines[n], at[n] = line, places[n]
        lines = in_order(lines)
        if not better:
            break
    return lines, at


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
        emit(result=(search if sys.argv[5:] == ['search'] else listen)(Listener(model, Path(cache), language), read(Path(audio)), json.load(sys.stdin), emit))
    except Exception as exc:  # noqa: BLE001 - the reason goes to the person through the job.
        emit(error=str(exc))
        raise SystemExit(1)
