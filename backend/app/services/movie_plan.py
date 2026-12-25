"""Clips to movie: from everything filmed on a day to a film of the length asked for, cut to a song.

Works only on the notes clip_eye.py took and on the song's beats, so all of it is tested without a video. In order:
  - `Clip` marks every tenth of a second of a clip for how much it is worth showing, and says which can't be used at all;
  - `people` tells who is who over all the clips, by face and clothes, so nobody is left out;
  - `scenes` parts the day where time passed or the place changed;
  - `choose` takes the shots, best first, each worth less the more it repeats what is there: another moment of the same
    clip, something that looks the same, a scene that has had its share;
  - `lay` puts them in the order they were filmed and ends every one on a beat, shorter where the song is louder.
What was left out is said, with why, so the person can put it back.
"""
from __future__ import annotations

import base64
import math
import random
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np

Feel = Literal['calm', 'romantic', 'grand', 'lively']
GRID = 10  # Marks a second.
EDGE = 0.3  # The very start and end of a phone clip are often the hand pressing record.
SHORTEST = 1.0
PHOTO = 6.0  # A photo can stay this long.
FRESH = 12 * 60  # Seconds between two clips that make a new scene of the day, wherever they are.


@dataclass(frozen=True)
class Style:
    shot: float  # Seconds a shot stays, where the song is neither loud nor quiet.
    slow: float  # The share of shots that may play at half speed, when the clip has the frames for it.
    talk: float  # The share of shots that keep their own sound.
    title: float  # Seconds the title needs over the first shot.
    drop: float  # How far into the film its big moment comes.


STYLES: dict[str, Style] = {
    'calm': Style(4.6, 0.4, 0.25, 4.6, 0.55), 'romantic': Style(3.7, 0.45, 0.2, 5.2, 0.5),
    'grand': Style(3.1, 0.3, 0.15, 5.2, 0.45), 'lively': Style(2.1, 0.1, 0.2, 3.4, 0.3),
}
RHYTHM = (1.0, 0.85, 1.2, 0.95, 0.8, 1.15)  # No two shots after each other stay equally long.

# What is glad to hear, and how far it is trusted: a crowd's noise in a big hall passes for cheering.
GLAD = {'laughter': 1.0, 'baby_laughter': 1.0, 'giggling': 1.0, 'belly_laugh': 1.0, 'chuckle_chortle': 1.0, 'applause': 0.9, 'clapping': 0.8, 'singing': 0.7, 'cheering': 0.65, 'children_shouting': 0.65}
SPOILT = {'wind_noise_microphone', 'wind'}
WHY = {'dark': 'Too dark', 'shaky': 'Too shaky', 'short': 'Too short', 'same': 'Much like another one', 'room': 'No room for it', 'asked': 'You left it out', 'unread': 'Could not be read'}


def unpressed(prints: list[str]) -> np.ndarray:
    """The prints clip_eye.swift pressed into 8 bits, each of length one: their product says how alike two are."""
    rows = [np.frombuffer(base64.b64decode(each), np.int8).astype(np.float32) for each in prints if each]
    size = max((len(row) for row in rows), default=1)
    table = np.zeros((len(prints), size), np.float32)
    at = 0
    for n, each in enumerate(prints):
        if each:
            table[n, :len(rows[at])] = rows[at] / max(1e-6, float(np.linalg.norm(rows[at])))
            at += 1
    return table


def smooth(values: np.ndarray, width: int) -> np.ndarray:
    if width < 2 or len(values) < 2:
        return values
    around = width // 2
    return np.convolve(np.pad(values, around, 'edge'), np.ones(2 * around + 1) / (2 * around + 1), 'valid')


def cut_off(face: list[float]) -> bool:
    """Whether the picture's edge cuts through this face."""
    x, y, w, h, *_ = face
    return x < 0.004 or y < 0.004 or x + w > 0.996 or y + h > 0.996


class Clip:
    """One clip or photo with a mark for each tenth of a second."""

    def __init__(self, media_id: int, kind: str, notes: dict[str, Any], *, width: int = 0, height: int = 0, fps: float | None = None, at: float | None = None, seconds: float | None = None):
        self.media_id, self.kind, self.notes, self.width, self.height, self.fps, self.at = media_id, kind, notes, width, height, fps or 30.0, at
        self.seconds = PHOTO if kind == 'image' else min(float(seconds or notes['seconds']), float(notes['seconds']) + 1 / (fps or 30.0))
        self.t = np.arange(max(1, math.floor(self.seconds * GRID))) / GRID
        steps, looks = np.array(notes['steps']), notes['looks']
        on = lambda values, at=steps: np.interp(self.t, at, np.array(values, dtype=float)) if len(values) else np.zeros(len(self.t))
        across, down = on(notes['across']), on(notes['down'])
        self.speed = np.hypot(across, down)
        self.shake = np.hypot(across - smooth(across, 7), down - smooth(down, 7))
        self.stir, self.light = on(notes['stir']), on(notes['light'])
        self.look_at = np.array([look['t'] for look in looks]) if looks else np.zeros(1)
        self.prints = unpressed([look.get('print', '') for look in looks] or [''])
        self.beauty = on([look.get('beauty', 0.0) for look in looks], self.look_at[:len(looks)]) if looks else np.zeros(len(self.t))
        self.face = on([max((face[4] * min(1.0, face[2] / 0.07) * (0.2 if cut_off(face) else 1) for face in look.get('faces', [])), default=0.0) for look in looks], self.look_at)
        halved = on([float(any(face[2] >= 0.08 and cut_off(face) for face in look.get('faces', []))) for look in looks], self.look_at)
        self.figures = on([min(1.0, sum(person[3] >= 0.25 for person in look.get('people', [])) / 2) for look in looks], self.look_at)
        self.who: list[set[int]] = [set() for _ in looks]  # Filled by `people`.
        self.glad, self.talk = self._heard(notes.get('heard', []))
        self.loud = np.array(notes.get('loud') or [-60.0], dtype=float)
        dark = np.clip((58 - self.light) / 40, 0, 1) + np.clip((self.light - 215) / 30, 0, 1)
        self.worth = 0.45 + 0.8 * self.beauty + 0.5 * np.clip(self.face / 0.42, 0, 1) + 0.12 * self.figures + 0.35 * self.glad \
            + 0.08 * ((self.speed > 0.02) & (self.speed < 0.18)) + 0.1 * np.clip(self.stir / 0.12, 0, 1) \
            - 1.1 * np.clip(self.shake / 0.16, 0, 1) - 0.9 * np.clip((self.speed - 0.3) / 0.5, 0, 1) - 0.8 * dark - 0.35 * halved
        steady = smooth((self.shake < 0.16).astype(float), 5) > 0.5
        self.steady, self.lit = steady & (self.speed < 0.8), (self.light > 24) & (self.light < 246)
        self.good = self.steady & self.lit
        if kind != 'image':
            inside = (self.t >= EDGE) & (self.t <= self.seconds - EDGE)
            self.good &= inside if inside.sum() >= SHORTEST * GRID else True

    def _heard(self, heard: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
        glad, talk = np.zeros(len(self.t)), np.zeros(len(self.t))
        for window in heard:
            here = (self.t >= window['t']) & (self.t < window['t'] + 0.975)
            said, spoilt = window['is'], max((window['is'].get(name, 0) for name in SPOILT), default=0)
            joy = max((said.get(name, 0) * trust for name, trust in GLAD.items()), default=0)
            glad[here] = np.maximum(glad[here], joy * (1 - spoilt))
            talk[here] = np.maximum(talk[here], said.get('speech', 0) * (1 - spoilt))
        return glad, talk

    def runs(self) -> list[tuple[float, float]]:
        """The stretches that can be used at all, longest first."""
        edges = np.flatnonzero(np.diff(np.concatenate(([0], self.good.astype(np.int8), [0]))))
        found = [(self.t[a], min(self.seconds, self.t[b - 1] + 1 / GRID)) for a, b in zip(edges[::2], edges[1::2])]
        return sorted(((round(float(a), 2), round(float(b), 2)) for a, b in found if b - a >= min(SHORTEST, self.seconds - 0.05)), key=lambda run: run[0] - run[1])

    def best(self, first: float, last: float, seconds: float) -> tuple[float, float]:
        """Where the best stretch this long begins between the two, and what it is worth."""
        a, b, length = round(first * GRID), max(round(first * GRID) + 1, round(last * GRID)), max(1, round(seconds * GRID))
        marks = self.worth[a:b]
        if len(marks) <= length:
            return first, float(marks.mean()) if len(marks) else -9.0
        sums = np.convolve(marks, np.ones(length) / length, 'valid')
        n = int(np.argmax(np.round(sums, 3)))
        return round(min(first + n / GRID, last - seconds), 2), float(sums[n])

    def between(self, values: np.ndarray, start: float, end: float) -> float:
        part = values[round(start * GRID):max(round(start * GRID) + 1, round(end * GRID))]
        return float(part.mean()) if len(part) else 0.0

    def seen(self, start: float, end: float) -> np.ndarray:
        """Which looks fall in this stretch; the nearest when none does."""
        inside = np.flatnonzero((self.look_at >= start - 0.05) & (self.look_at <= end + 0.05))
        return inside if len(inside) else np.array([int(np.argmin(np.abs(self.look_at - (start + end) / 2)))])

    def print_of(self, start: float, end: float) -> np.ndarray:
        mean = self.prints[self.seen(start, end)].mean(axis=0)
        return mean / max(1e-6, float(np.linalg.norm(mean)))

    def faces_in(self, start: float, end: float) -> set[int]:
        return set().union(*(self.who[n] for n in self.seen(start, end))) if self.who else set()

    def focus(self, start: float, end: float) -> dict[str, float] | None:
        """Where to look: the middle of the faces, else of the people, over the stretch."""
        for name, least in (('faces', 0.03), ('people', 0.05)):
            boxes = [(x + w / 2, y + h * (0.5 if name == 'faces' else 0.3), w * h) for n in self.seen(start, end) if n < len(self.notes['looks'])
                     for x, y, w, h, *_ in self.notes['looks'][n].get(name, []) if w >= least]
            largest = max((size for *_, size in boxes), default=0)
            boxes = [box for box in boxes if box[2] >= 0.2 * largest]
            if boxes:
                total = sum(size for *_, size in boxes)
                return {'x': round(sum(x * size for x, _, size in boxes) / total, 3), 'y': round(sum(y * size for _, y, size in boxes) / total, 3)}
        return None

    def pan(self, start: float, end: float, shape: float) -> list[float] | None:
        """For a frame narrower than the picture: where its middle stands at the start of the shot and at its end, across the
        picture, so that faces are whole rather than halved. It stays still unless moving keeps more of them."""
        across = shape * self.height / self.width if self.width and self.height else 1.0  # How much of the picture's width shows.
        if across >= 0.98:
            return None
        looks = [(self.notes['looks'][n]['t'], self.notes['looks'][n]) for n in self.seen(start, end) if n < len(self.notes['looks'])]
        marks = []  # Where somebody is, from and to, and how much they count: when, left, right, weight.
        for time, look in looks:
            faces = [(x, x + w, 1.0 + 6 * w) for x, _, w, *_ in look.get('faces', []) if w >= 0.025]
            figures = [(x, x + w, 0.35 + w) for x, _, w, *_ in look.get('people', []) if w >= 0.05 and not any(x <= (a + b) / 2 <= x + w for a, b, _ in faces)]
            marks += [(float(np.clip((time - start) / max(0.1, end - start), 0, 1)), a, b, weight) for a, b, weight in faces + figures]
        if not marks:
            return None
        when, left, right, weight = (np.array(each) for each in zip(*marks))
        largest = weight.max()
        weight = np.where(weight < 0.45 * largest, 0.25 * weight, weight)  # Somebody far behind is not what the shot is of.
        middles = np.arange(across / 2, 1 - across / 2 + 1e-6, 0.02) if across < 0.98 else np.array([0.5])
        first, last = middles[:, None, None], middles[None, :, None]
        at = first + (last - first) * when
        air = 0.12 * (right - left)
        over = np.minimum(at + across / 2, right + air) - np.maximum(at - across / 2, left - air)
        shown = np.clip(over / (right - left + 2 * air), 0, 1)
        # A whole person is worth having, half of one is worse than none; and near the middle is better than at the edge.
        held = np.where(shown >= 0.99, 1.0, np.where(shown <= 0.02, 0.0, -0.7)) - 0.25 * np.abs((left + right) / 2 - at) / across * (shown >= 0.99)
        gone = np.abs(last[..., 0] - first[..., 0])
        score = (held * weight).sum(axis=2) / weight.sum() - 0.6 * gone - 10 * (gone > 0.09 * (end - start))
        n, k = np.unravel_index(int(np.argmax(score)), score.shape)
        return [round(float(middles[n]), 3), round(float(middles[k]), 3)]

    def trouble(self) -> str:
        """Why nothing in it can be used."""
        if self.seconds < SHORTEST and self.kind != 'image':
            return 'short'
        return 'dark' if (~self.lit).mean() >= (~self.steady).mean() else 'shaky'


SAME_PERSON = 0.35  # How far apart two looks at one person may be: half the head, half what they wear.
LEAST_FACE = (0.03, 0.25)  # The width of a face, and how well it came out, to tell whose it is.


def people(clips: list[Clip]) -> dict[int, int]:
    """Who is who over all the clips, by face and clothes: a number for each, and in how many clips they are. Writes the
    numbers into each clip's `who`. One person may get two numbers (turned away, in the dark), which does no harm here:
    the film then tries to show them twice."""
    faces = []
    for c, clip in enumerate(clips):
        for n, look in enumerate(clip.notes['looks']):
            for face, prints in zip(look.get('faces', []), look.get('who', [])):
                if face[2] >= LEAST_FACE[0] and face[4] >= LEAST_FACE[1] and len(prints) == 2 and all(prints):
                    faces.append((c, n, face[4], prints))
    if not faces:
        return {}
    heads, chests = unpressed([each[3][0] for each in faces]), unpressed([each[3][1] for each in faces])
    looks = np.concatenate([heads, chests], axis=1) / math.sqrt(2)
    groups: list[list[int]] = []
    sums = np.zeros((0, looks.shape[1]), np.float32)
    whose = {}
    for n in sorted(range(len(faces)), key=lambda n: -faces[n][2]):  # The clearest first: they are who the others are like.
        near = sums @ looks[n] / np.array([len(group) for group in groups]) if groups else np.zeros(0)
        best = int(np.argmax(near)) if len(near) else -1
        if best >= 0 and 1 - near[best] <= SAME_PERSON:
            groups[best].append(n); sums[best] += looks[n]
        else:
            groups.append([n]); sums = np.vstack([sums, looks[n]]); best = len(groups) - 1
    # Groups that are alike on the whole are one person.
    parts = list(range(len(groups)))
    means = sums / np.array([len(group) for group in groups])[:, None]
    alike = means @ means.T
    for a in range(len(groups)):
        for b in range(a):
            if 1 - alike[a, b] <= SAME_PERSON:
                old, new = parts[a], parts[b]
                parts = [new if part == old else part for part in parts]
    for part, group in zip(parts, groups):
        for n in group:
            whose[n] = part
    in_clips: dict[int, set[int]] = {}
    for n, part in whose.items():
        in_clips.setdefault(part, set()).add(faces[n][0])
    count = {part: sum(whose[n] == part for n in whose) for part in in_clips}
    # Somebody seen once in passing is not one of the party.
    known = {part: len(found) for part, found in in_clips.items() if len(found) >= 2 or count[part] >= 4}
    for n, part in whose.items():
        if part in known:
            clips[faces[n][0]].who[faces[n][1]].add(part)
    return known


def natural(name: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r'(\d+)', name)]


def in_order(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The files in the order they were filmed: by their date (`at`, seconds), else by where their name puts them among
    the others (IMG_1204 after IMG_1203); without any dates, by name."""
    named = sorted(files, key=lambda each: natural(each['name']))
    last = next((each['at'] for each in named if each['at'] is not None), 0.0)
    placed = []
    for n, each in enumerate(named):
        last = each['at'] if each['at'] is not None else last
        placed.append((last, n, each))
    return [each for *_, each in sorted(placed, key=lambda item: item[:2])]


def scenes(clips: list[Clip]) -> list[int]:
    """Which scene of the day each clip is in. A new one starts after a long while, or a short while and another place."""
    numbers, scene = [], 0
    for n, clip in enumerate(clips):
        if n:
            before = clips[n - 1]
            passed = (clip.at - before.at) if clip.at is not None and before.at is not None else None
            alike = float(clip.print_of(0, clip.seconds) @ before.print_of(0, before.seconds))
            if (passed is not None and passed > FRESH) or (passed is None and alike < 0.45) or (passed is not None and passed > 100 and alike < 0.5):
                scene += 1
        numbers.append(scene)
    return numbers


@dataclass(eq=False)
class Shot:
    clip: int
    start: float
    end: float
    run: tuple[float, float]
    value: float
    sound: bool = False  # Its own sound is worth hearing: laughter, or somebody speaking to the camera.
    speed: float = 1.0
    why: str = ''
    faces: set[int] = field(default_factory=set)
    luck: float = 0.0  # Another version may open and end on another shot.
    n: int = 0  # Its row in the table of how alike the shots are.


def quiet_near(clip: Clip, at: float, reach: float, low: float, high: float) -> float:
    """The quietest tenth of a second near this one, so a cut does not fall in the middle of a word."""
    around = [n for n in range(max(0, round((at - reach) * 10)), min(len(clip.loud), round((at + reach) * 10) + 1)) if low - 1e-6 <= n / 10 <= high + 1e-6]
    return round(min(around, key=lambda n: (clip.loud[n], abs(n / 10 - at))) / 10, 2) if around else at


def can_slow(clip: Clip) -> bool:
    return clip.kind == 'video' and clip.fps >= 47


def moments(clips: list[Clip], style: Style, voices: bool, noise: Any, must: set[int]) -> list[Shot]:
    """Every stretch that could be a shot, several from a long clip, each with what it is worth by itself."""
    found = []
    for c, clip in enumerate(clips):
        runs = clip.runs()
        if not runs and clip.media_id in must:
            runs = [(0.0, clip.seconds)]
        for run in runs:
            if voices and clip.kind == 'video':
                found += heard(clip, c, run, max(2.8, style.shot * 1.6))
            free = [run]
            while free:
                first, last = free.pop(0)
                length = min(style.shot, last - first)
                # Half speed makes a short stretch long enough for a slow film, where the clip has the frames for it.
                if length < min(SHORTEST, clip.seconds - 0.05) or (length * (2 if can_slow(clip) else 1) < 0.5 * style.shot and clip.media_id not in must):
                    continue
                start, value = clip.best(first, last, length)
                end = round(start + length, 2)
                found.append(Shot(c, start, end, run, value + noise(), faces=clip.faces_in(start, end)))
                free += [(first, start - 0.8), (end + 0.8, last)]
    return found


def heard(clip: Clip, c: int, run: tuple[float, float], longest: float) -> list[Shot]:
    """The stretches with laughter, singing or cheering in them, or somebody whose face is seen while they speak."""
    a, b = round(run[0] * GRID), round(run[1] * GRID)
    glad, talk = clip.glad[a:b] >= 0.45, (clip.talk[a:b] >= 0.8) & (clip.face[a:b] >= 0.3)
    found = []
    # A laugh heard in one listen of a second alone is often a door or a train: two in a row are believed.
    for wanted, least, bonus, why in ((glad, 1.3, 0.35, 'glad'), (talk, 1.5, 0.12, 'talk')):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], wanted.astype(np.int8), [0]))))
        for x, y in zip(edges[::2], edges[1::2]):
            if (y - x) / GRID < least:
                continue
            start, end = run[0] + x / GRID, min(run[1], run[0] + y / GRID, run[0] + x / GRID + longest)
            start, end = quiet_near(clip, start, 0.4, *run), quiet_near(clip, end, 0.5, *run)
            if end - start >= SHORTEST:
                found.append(Shot(c, start, end, run, clip.between(clip.worth, start, end) + bonus, sound=True, why=why, faces=clip.faces_in(start, end)))
    return found


def of(clips: list[Clip], shot: Shot, marks: str) -> float:
    return clips[shot.clip].between(getattr(clips[shot.clip], marks), shot.start, shot.end)


def as_opening(clips: list[Clip], shot: Shot, needs: float = 3.0) -> float:
    """How well the film can open on it: a view, with room for the title, nobody's face behind the words."""
    return shot.luck + of(clips, shot, 'beauty') - 1.6 * of(clips, shot, 'face') - of(clips, shot, 'shake') - (1 if shot.sound else 0) \
        - 0.15 * max(0.0, needs - (PHOTO if clips[shot.clip].kind == 'image' else (shot.run[1] - shot.run[0]) * (2 if can_slow(clips[shot.clip]) else 1)))


def as_ending(clips: list[Clip], shot: Shot) -> float:
    """How well it can end on it: the people together, in a shot that can stay a while."""
    stays = clips[shot.clip].kind == 'image' or shot.run[1] - shot.run[0] >= 3.2
    return shot.luck + 0.8 * of(clips, shot, 'face') + 0.5 * of(clips, shot, 'figures') + 0.6 * of(clips, shot, 'worth') - (0 if stays else 1) - (0.5 if shot.sound else 0)


def choose(clips: list[Clip], scene: list[int], known: dict[int, int], found: list[Shot], alike: np.ndarray, style: Style, seconds: float, *, must: set[int], without: set[int], share: float = 1.0) -> list[Shot]:
    """The shots for about this many seconds: the opening and the ending, then the best."""
    taken: list[Shot] = []
    left = [shot for shot in found if clips[shot.clip].media_id not in without]
    in_scene = {number: sum(run[1] - run[0] for c, clip in enumerate(clips) if scene[c] == number for run in clip.runs()) for number in set(scene)}
    fair = {number: math.sqrt(max(0.1, held)) for number, held in in_scene.items()}
    whole = sum(fair.values())
    total, spoken, shown = 0.0, 0, set()
    ends = []
    if seconds >= 6 * style.shot and left:
        ends.append(max((shot for shot in left if scene[shot.clip] == scene[min(each.clip for each in left)]), key=lambda shot: as_opening(clips, shot)))
        final = sorted({scene[shot.clip] for shot in left})[-2:]
        if closing := [shot for shot in left if scene[shot.clip] in final and shot.clip != ends[0].clip]:
            ends.append(max(closing, key=lambda shot: as_ending(clips, shot)))
    most_spoken = lambda: max(1, round(style.talk * (len(taken) + 1)))

    def worth(shot: Shot) -> float:
        clip = clips[shot.clip]
        mine = [each for each in taken if each.clip == shot.clip]
        if any(shot.start < each.end + 0.4 and each.start < shot.end + 0.4 for each in mine):
            return -9.0
        if shot.sound and spoken >= most_spoken():
            return -9.0
        value = shot.value - 0.22 * len(mine)
        if clip.media_id in must and not mine:
            value += 5.0
        # Two shots that look the same: the second adds little. From one clip it even looks like a mistake, a jump in the picture.
        value -= 1.6 * max((max(0.0, float(alike[shot.n, each.n]) - 0.62) for each in taken if each.clip != shot.clip), default=0.0)
        value -= 2.6 * max((max(0.0, float(alike[shot.n, each.n]) - 0.7) for each in mine), default=0.0)
        value += 0.4 * min(1, len([face for face in shot.faces if face not in shown and face in known]))
        # A scene nobody has seen yet, and one that has had its share.
        had = sum(each.end - each.start for each in taken if scene[each.clip] == scene[shot.clip])
        due = seconds * fair[scene[shot.clip]] / whole
        return value + (0.45 if not had else 0.0) - 0.7 * max(0.0, had / max(1.0, due) - 1.0)

    while left and (total < seconds * share or any(clips[shot.clip].media_id in must and not any(each.clip == shot.clip for each in taken) for shot in left)):
        if ends:
            shot = ends.pop(0)
            left.remove(shot)
        else:
            marks = [worth(shot) for shot in left]
            n = int(np.argmax(marks))
            if marks[n] < 0.12:
                break
            shot = left.pop(n)
        taken.append(shot)
        shown |= shot.faces
        spoken += shot.sound
        total += shot.end - shot.start
    return taken


def told(clips: list[Clip], scene: list[int], shots: list[Shot], alike: np.ndarray) -> list[Shot]:
    """In the order they were filmed. The film opens on a view, if its first scene has one, and ends on the people rather
    than on whatever was filmed last. Two shots of one clip don't follow each other when another of the same place can
    come between them."""
    ordered = sorted(shots, key=lambda shot: (shot.clip, shot.start))
    if len(ordered) > 3:
        first = [shot for shot in ordered if scene[shot.clip] == scene[ordered[0].clip]][:4]
        opening = max(first, key=lambda shot: as_opening(clips, shot))
        if as_opening(clips, opening) > as_opening(clips, ordered[0]) + 0.1:
            ordered.remove(opening); ordered.insert(0, opening)
        last = ordered[-max(2, min(6, len(ordered) // 5)):]
        ending = max(last, key=lambda shot: as_ending(clips, shot))
        ordered.remove(ending); ordered.append(ending)
    for n in range(1, len(ordered) - 1):
        if ordered[n].clip != ordered[n - 1].clip:
            continue
        for k in (n + 1, n + 2):
            if k < len(ordered) - 1 and ordered[k].clip != ordered[n].clip and scene[ordered[k].clip] == scene[ordered[n].clip] and alike[ordered[k].n, ordered[n].n] > 0.6:
                ordered.insert(n, ordered.pop(k))
                break
    return ordered


@dataclass
class Music:
    """The part of the song the film plays: its beats in the film's own time, and how loud the song is on each (0 to 1)."""
    start: float
    beats: list[float]
    level: list[float]
    seconds: float  # How long it can play from `start`.

    def at(self, time: float) -> float:
        return float(np.interp(time, self.beats, self.level)) if self.beats else 0.5


def levels(samples: np.ndarray, rate: int, beats: list[float]) -> list[float]:
    """How loud the song is around each beat, 0 (its quietest) to 1."""
    if not beats:
        return []
    half = max(0.3, float(np.median(np.diff(beats))) * 2 if len(beats) > 1 else 0.5)
    power = [float(np.sqrt(np.mean(np.square(part))) if len(part := samples[max(0, int((beat - half) * rate)):int((beat + half) * rate)]) else 0.0) for beat in beats]
    db = 20 * np.log10(np.maximum(1e-4, np.array(power)))
    low, high = np.percentile(db, [8, 95])
    return [round(float(value), 3) for value in np.clip((db - low) / max(3.0, high - low), 0, 1)]


def song_shape(path: Path) -> dict[str, Any]:
    """The song's beats and how loud it is on each."""
    from app.services.beat_service import SAMPLE_RATE, beats_from_strength, onset_strength
    decoded = subprocess.run([shutil.which('ffmpeg') or 'ffmpeg', '-nostdin', '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(SAMPLE_RATE), '-f', 'f32le', '-'], capture_output=True, timeout=120)
    samples = np.frombuffer(decoded.stdout[:len(decoded.stdout) // 4 * 4], np.float32)
    if decoded.returncode or len(samples) < SAMPLE_RATE:
        raise ValueError('This song could not be read.')
    strength = onset_strength(samples)
    beats, bpm = beats_from_strength(strength)
    tenths = samples[:len(samples) // (SAMPLE_RATE // 10) * (SAMPLE_RATE // 10)].reshape(-1, SAMPLE_RATE // 10)
    loud = 20 * np.log10(np.maximum(1e-3, np.sqrt((tenths ** 2).mean(axis=1))))
    return {'beats': beats, 'bpm': bpm, 'level': levels(samples, SAMPLE_RATE, beats), 'seconds': round(len(samples) / SAMPLE_RATE, 2), 'loud': [round(float(value), 1) for value in loud]}


def part_of(song: dict[str, Any] | None, seconds: float, style: Style, version: int = 0) -> Music:
    """Which part of the song to play: where it lifts at the film's big moment, and never mid-bar. A film as long as the
    song has it from its start."""
    if not song or len(song['beats']) < 8:
        return Music(0.0, [], [], song['seconds'] if song else math.inf)
    beats, level = np.array(song['beats']), np.array(song['level'])
    bars = beats[::4]
    fits = [float(bar) for bar in bars if bar + seconds <= song['seconds'] - 0.5]
    # From the very start when most of the song is played anyway.
    if not fits or seconds > song['seconds'] * 0.8:
        start = float(bars[0]) if bars[0] + seconds <= song['seconds'] else 0.0
    else:
        def lift(start: float) -> float:
            inside = (beats >= start) & (beats < start + seconds)
            time = (beats[inside] - start) / seconds
            before, after = level[inside][time < style.drop], level[inside][(time >= style.drop) & (time < 0.92)]
            into = level[(beats >= start - 0.1) & (beats < start + 4)]
            rises = float(after.mean() - before.mean()) if len(before) and len(after) else 0.0
            return rises + 0.5 * float(level[inside].mean()) - 0.25 * float(into.mean() if len(into) else 0) + (0.12 if start < 3 else 0.0)
        ranked = sorted(fits, key=lift, reverse=True)
        # Another version of the film has another part of the song, one that is really elsewhere.
        chosen: list[float] = []
        for start in ranked:
            if all(abs(start - each) > max(4.0, seconds * 0.15) for each in chosen):
                chosen.append(start)
        start = chosen[version % min(4, len(chosen))]
    inside = beats >= start - 1e-3
    return Music(round(start, 3), [round(float(beat - start), 3) for beat in beats[inside]], [float(value) for value in level[inside]], song['seconds'] - start)


def slowed(clips: list[Clip], shots: list[Shot], style: Style) -> None:
    """The shots that play at half speed: filmed with the frames for it, people moving, nothing to hear."""
    can = []
    for shot in shots:
        clip = clips[shot.clip]
        shot.speed = 1.0
        if can_slow(clip) and not shot.sound and clip.between(clip.figures, shot.start, shot.end) >= 0.4 and clip.between(clip.speed, shot.start, shot.end) < 0.35:
            can.append((clip.between(clip.stir, shot.start, shot.end), shot))
    for _, shot in sorted(can, key=lambda item: -item[0])[:round(style.slow * len(shots))]:
        shot.speed = 0.5


def lay(clips: list[Clip], shots: list[Shot], music: Music, style: Style, titled: bool = True) -> list[dict[str, Any]]:
    """Every shot's place in the film. Each ends on a beat; a louder part of the song has shorter shots."""
    placed, cursor = [], 0.0
    beats = [beat for beat in music.beats if beat > 0.2]
    for n, shot in enumerate(shots):
        clip = clips[shot.clip]
        others = sorted((each.start, each.end) for each in shots if each is not shot and each.clip == shot.clip)
        # Two shots of one clip share what is between them, or both would move to the same best moment.
        low = max([shot.run[0], *((end + shot.start) / 2 for _, end in others if end <= shot.start + 1e-6)])
        high = min([shot.run[1], *((shot.end + start) / 2 for start, _ in others if start >= shot.end - 1e-6)])
        wanted = style.shot * RHYTHM[n % len(RHYTHM)] * (1.22 - 0.44 * music.at(cursor + 1))
        if n == 0 and titled:
            wanted = max(wanted, style.title)
        if n == len(shots) - 1:
            wanted = max(wanted, 3.2)  # The film ends, it doesn't stop.
        if not shot.sound and can_slow(clip) and high - low < 0.85 * wanted:
            shot.speed = 0.5  # Too short for this film, but long enough at half speed.
        longest = (high - low) / shot.speed
        if shot.sound:
            wanted = shot.end - shot.start
        elif clip.kind == 'image':
            wanted *= 0.85
        elif shot.speed < 1:
            wanted *= 1.15
        wanted = min(wanted, longest)
        least = min(longest, SHORTEST if not shot.sound else (shot.end - shot.start) * 0.8)
        ends = [beat for beat in beats if least - 1e-3 <= beat - cursor <= longest + 1e-3]
        length = min(ends, key=lambda beat: abs(beat - cursor - wanted)) - cursor if ends else wanted
        used = length * shot.speed
        if shot.sound:
            start = max(low, min(shot.start, high - used))
        else:
            start, _ = clip.best(low, high, used)
        start = round(max(low, min(start, high - used)), 3)
        placed.append({'shot': shot, 'start': round(cursor, 3), 'length': round(length, 3), 'in': start, 'out': round(start + used, 3)})
        cursor = round(cursor + length, 3)
    return placed


def loudness(clip: Clip, start: float, end: float) -> float:
    """How loud its louder moments are, in dB below full, so voices, places and the song can be set against each other."""
    part = clip.loud[int(start * 10):max(int(start * 10) + 1, int(end * 10))]
    return round(float(np.percentile(part, 80)), 1) if len(part) else -60.0


def left_out(clips: list[Clip], shots: list[Shot], without: set[int]) -> list[dict[str, Any]]:
    used = {shot.clip for shot in shots}
    said = []
    for c, clip in enumerate(clips):
        if c in used:
            continue
        if clip.media_id in without:
            why = 'asked'
        elif not clip.runs() or clip.seconds < SHORTEST:
            why = clip.trouble()
        else:
            start, _ = clip.best(*clip.runs()[0], min(3.0, clip.runs()[0][1] - clip.runs()[0][0]))
            mine = clip.print_of(start, start + 3)
            why = 'same' if max((float(mine @ clips[shot.clip].print_of(shot.start, shot.end)) for shot in shots), default=0) > 0.86 else 'room'
        said.append({'media_id': clip.media_id, 'why': why, 'says': WHY[why]})
    return said


def plan(clips: list[Clip], song: dict[str, Any] | None, *, feel: Feel, seconds: float, version: int = 0, voices: bool = True, titled: bool = True, shape: float = 16 / 9, must: set[int] = frozenset(), without: set[int] = frozenset()) -> dict[str, Any]:
    """The whole film. `clips` in the order they were filmed. `must` are media the person wants in it, `without` those they
    turned down; another `version` is another film of the same clips."""
    style, chance = STYLES[feel], random.Random(version)
    noise = (lambda: chance.uniform(-0.3, 0.3)) if version else (lambda: 0.0)
    known, scene = people(clips), scenes(clips)
    if song and seconds > song['seconds']:
        seconds = song['seconds']
    music = part_of(song, seconds, style, version)
    found = moments(clips, style, voices, noise, must)
    for n, shot in enumerate(found):
        shot.n, shot.luck = n, noise()
    prints = np.array([clips[shot.clip].print_of(shot.start, shot.end) for shot in found] or [[0.0]])
    alike = prints @ prints.T
    share, best, before = 1.0, None, set()
    for _ in range(14):  # More shots or fewer until the film is as long as it was asked to be.
        shots = told(clips, scene, choose(clips, scene, known, found, alike, style, seconds, must=must, without=without, share=share), alike)
        if not shots:
            break
        slowed(clips, shots, style)
        placed = lay(clips, shots, music, style, titled)
        total = placed[-1]['start'] + placed[-1]['length']
        if best is None or abs(total - seconds) < abs(best[1] - seconds):
            best = (placed, total)
        if abs(total - seconds) <= style.shot * 0.6 or before == (before := set(shots)):
            break  # As long as it was asked to be, or as long as these clips can make it.
        share *= min(1.6, max(0.6, seconds / total))
    if best is None:
        raise NothingToShow('None of these can be used: they are all too dark, too shaky or too short.')
    placed, total = best
    shots = [each['shot'] for each in placed]
    film = [{'media_id': clips[shot.clip].media_id, 'kind': clips[shot.clip].kind, 'start': each['start'], 'length': each['length'], 'in': 0.0 if clips[shot.clip].kind == 'image' else each['in'],
             'out': each['length'] if clips[shot.clip].kind == 'image' else each['out'], 'speed': shot.speed, 'sound': shot.sound, 'heard': shot.why if shot.sound else None, 'loud': loudness(clips[shot.clip], each['in'], each['out']), 'scene': scene[shot.clip],
             'focus': clips[shot.clip].focus(each['in'], each['out']), 'pan': clips[shot.clip].pan(each['in'], each['out'], shape), 'light': round(clips[shot.clip].between(clips[shot.clip].light, each['in'], each['out'])),
             'faces': sorted(clips[shot.clip].faces_in(each['in'], each['out'])), 'moves': round(clips[shot.clip].between(clips[shot.clip].speed, each['in'], each['out']), 3)} for each, shot in zip(placed, shots)]
    return {'seconds': round(total, 3), 'asked': seconds, 'shots': film, 'left': left_out(clips, shots, without), 'scenes': len(set(scene)), 'people': len(known), 'everyone': set(known) <= set().union(*(shot['faces'] for shot in film)),
            'song': {'start': music.start, 'loud': round(float(np.percentile(song['loud'][int(music.start * 10):int((music.start + total) * 10) + 1] or [-14.0], 80)), 1), 'beats': [beat for beat in music.beats if beat <= total + 1], 'level': music.level[:sum(beat <= total + 1 for beat in music.beats)]} if song else None,
            'filmed': next((clip.at for clip in clips if clip.at is not None), None)}


class NothingToShow(ValueError):
    """Not one usable moment."""
