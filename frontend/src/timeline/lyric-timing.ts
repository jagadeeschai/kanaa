/**
 * Fix my lyric timing: which lines the listening (backend lyric_timing.py) finds early or late, and moving them there.
 * Only the lyrics move. Pictures, song and credits stay, and a line keeps its look, its way in and its words' light.
 */
import { GLOW_RATE } from './karaoke.ts';
import { applyLyricLayout, NEXT_LAYER } from './lyric-layouts.ts';
import { findText, type Sound, type TextItem, type TextLayer, type Timeline } from './model.ts';
import { songOf } from './simple-song.ts';
import { allLyrics, behindThroughout, isBehindPerson, setBehindPerson } from './simple-words.ts';

/** What the listening says of a line, in the song's own seconds. */
export type Heard = { start: number; end: number; words: number[]; clear: number; sure: boolean };
export type Timing = { lines: Heard[]; shift: number; voice: boolean };
export type Asked = { id: string; text: string; start: number; end: number };
export type Finding = { id: string; text: string; was: number; at: number; end: number; words: number[]; kind: 'right' | 'move' | 'ask' | 'leave' };

/** A line this near is right already, and one this far from an unsure guess is worth the person's ear. */
const NEAR = 0.15, WORTH_ASKING = 0.3;
const FOLLOWED = 0.4;  // Below this share of trusted lines, the song was not followed and nothing is suggested.
const TOUCHING = 0.15, SHORTEST = 0.4, TAIL = 0.3;
const round = (value: number) => Math.round(value * 1000) / 1000;
const SCRIPTS: [string, RegExp][] = [['ta', /\p{Script=Tamil}/gu], ['hi', /\p{Script=Devanagari}/gu], ['te', /\p{Script=Telugu}/gu], ['ml', /\p{Script=Malayalam}/gu], ['kn', /\p{Script=Kannada}/gu], ['en', /\p{Script=Latin}/gu]];

const songTime = (song: Sound, at: number) => song.in + (at - song.start) * song.speed;
const videoTime = (song: Sound, at: number) => song.start + (at - song.in) / song.speed;

/** What to listen for: the lyrics with words in them, in the song's seconds. Null without a song or lyrics. */
export function askFor(timeline: Timeline): { asset_id: string; language: string; lines: Asked[]; song: Sound } | null {
  const song = songOf(timeline);
  const lines = allLyrics(timeline).filter((line) => /\p{L}/u.test(line.text)).map((line) => ({ id: line.id, text: line.text.replace(/\s+/g, ' ').trim(), start: round(songTime(song ?? NO_SONG, line.start)), end: round(songTime(song ?? NO_SONG, line.start + line.length)) }));
  if (!song?.asset_id || !lines.length) return null;
  const words = lines.map((line) => line.text).join(' ');
  const language = SCRIPTS.map(([id, script]) => [id, (words.match(script) ?? []).length] as const).sort((a, b) => b[1] - a[1])[0][0];
  return { asset_id: song.asset_id, language, lines, song };
}
const NO_SONG = { in: 0, start: 0, speed: 1 } as Sound;

/** Each line's finding in the video's seconds. `followed`: the song was heard well enough to suggest anything. */
export function readTiming(asked: { lines: Asked[]; song: Sound }, timing: Timing): { followed: boolean; findings: Finding[] } {
  const followed = timing.lines.filter((line) => line.sure).length >= asked.lines.length * FOLLOWED;
  const findings = asked.lines.map((line, n): Finding => {
    const heard = timing.lines[n], was = round(videoTime(asked.song, line.start)), at = round(Math.max(0, videoTime(asked.song, heard.start)));
    const far = Math.abs(at - was);
    const kind = !followed ? 'leave' : heard.sure ? (far < NEAR ? 'right' : 'move') : far < WORTH_ASKING ? 'leave' : 'ask';
    return { id: line.id, text: line.text, was, at, end: round(videoTime(asked.song, heard.end)), words: heard.words.map((word) => round(word / asked.song.speed)), kind };
  });
  return { followed, findings };
}

/** The glow's strengths follow the song, so they slide against a line that moves. */
function slideLevels(levels: number[], by: number): number[] {
  const steps = Math.round(by * GLOW_RATE);
  return steps >= 0 ? (levels.length > steps ? levels.slice(steps) : levels.slice(-1)) : [...Array<number>(-steps).fill(levels[0]), ...levels];
}

/** The chosen lines at the times they were heard. A line someone has moved since the listening is left alone, and so is one that would land on another. */
export function moveLines(timeline: Timeline, findings: Finding[], newId: () => string): { timeline: Timeline; moved: number } {
  const wanted = new Map(findings.map((each) => [each.id, each]));
  const layers = timeline.layers.filter((layer): layer is TextLayer => layer.kind === 'text' && layer.items.some((item) => wanted.has(item.id)));
  // The lyrics often take turns on two layers, so they are kept in order and apart over all of them together.
  const old = layers.flatMap((layer) => layer.items).sort((a, b) => a.start - b.start);
  const starts = old.map((item) => { const to = wanted.get(item.id); return to && Math.abs(to.was - item.start) < 0.01 ? to.at : item.start; });
  // One that would come before its neighbour, or leave it no time, stays where it was.
  for (let again = true; again;) {
    again = false;
    for (let n = 1; n < old.length; n += 1) {
      if (starts[n] - starts[n - 1] >= Math.min(SHORTEST, old[n].start - old[n - 1].start) - 1e-6) continue;
      const back = [n, n - 1].filter((k) => starts[k] !== old[k].start).sort((a, b) => Math.abs(starts[b] - old[b].start) - Math.abs(starts[a] - old[a].start))[0];
      if (back === undefined) continue;
      starts[back] = old[back].start; again = true;
    }
  }
  const moved = new Set<string>(), behind = new Set<string>(), fresh = new Map<string, TextItem>();
  old.forEach((item, n) => {
    const start = round(starts[n]), was = item.start + item.length, sung = wanted.get(item.id)!, changed = start !== item.start;
    const after = old.findIndex((other, k) => k > n && other.start >= was - 0.02);  // The first line that came once this one was gone.
    const room = after < 0 ? Infinity : starts[after], gap = after < 0 ? Infinity : Math.max(0, old[after].start - was);
    // A line that lasted until the next one still does; any other keeps its length, or longer when it is still being sung.
    const end = gap < TOUCHING ? room - gap : Math.min(room, Math.max(start + item.length, changed ? sung.end + TAIL : 0));
    const length = changed || Math.abs(end - was) > 0.002 ? round(Math.max(0.05, end - start)) : item.length;
    if (!changed && length === item.length) return;
    if (changed) { moved.add(item.id); if (isBehindPerson(timeline, item)) behind.add(item.id); }
    const { karaoke } = item;
    const words = karaoke && changed && sung.words.length === karaoke.words.length ? sung.words : karaoke?.words ?? [];
    fresh.set(item.id, { ...item, start, length, ...(karaoke ? { karaoke: { ...karaoke, words: words.map((at) => round(Math.min(at, length))), ...(karaoke.levels?.length && changed ? { levels: slideLevels(karaoke.levels, start - item.start) } : {}) } } : {}) });
  });
  let next: Timeline = { ...timeline, layers: timeline.layers.map((layer) => (layer.kind === 'text' && layers.includes(layer) ? { ...layer, items: layer.items.map((item) => fresh.get(item.id) ?? item) } : layer)) };
  for (const id of behind) {
    const text = findText(next, id)?.text;
    if (text && !behindThroughout(next, text)) next = setBehindPerson(setBehindPerson(next, id, false, newId), id, true, newId);
  }
  if (moved.size && next.layers.some((layer) => layer.id === NEXT_LAYER)) next = applyLyricLayout(next, 'two-line');
  return moved.size ? { timeline: next, moved: moved.size } : { timeline, moved: 0 };
}
