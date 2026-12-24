/**
 * The lyrics whose time Kanaa was not sure of when it made the video (lyric_builder.py leaves a note in their `own`).
 * The person hears each one and taps when it begins (editor/CheckLines.tsx); then its note goes.
 */
import { moveLines } from './lyric-timing.ts';
import type { Sound, TextItem, Timeline } from './model.ts';
import { songOf } from './simple-song.ts';
import { allLyrics } from './simple-words.ts';

const ASK = 'ask:timing';
const TAP_LATE = 0.12;  // A finger comes this long after the ear.
const APART = 0.4;  // No line is over sooner than this.
const LEAD = 4, NEXT_IN = 1.5, LONGEST = 40;
const round = (value: number) => Math.round(value * 1000) / 1000;
const asks = (item: TextItem) => (item.own ?? []).includes(ASK);

export const linesToCheck = (timeline: Timeline): TextItem[] => (songOf(timeline)?.asset_id ? allLyrics(timeline).filter(asks) : []);

/** What is played for a line, in the video's seconds: from a few seconds ahead (`earliest` is as far back as it can be sung)
 * until the next line that is sure is heard, as the ones between may be placed wrongly too. */
export function hearingOf(timeline: Timeline, id: string): { song: Sound; line: TextItem; before: TextItem | null; after: TextItem | null; earliest: number; from: number; until: number } | null {
  const song = songOf(timeline), lines = allLyrics(timeline), n = lines.findIndex((line) => line.id === id);
  if (!song || n < 0) return null;
  const line = lines[n], before = lines[n - 1] ?? null, after = lines[n + 1] ?? null;
  const ends = song.start + (song.out - song.in) / song.speed;
  const earliest = Math.max(song.start, before?.start ?? 0), known = lines.slice(n + 1).find((each) => !asks(each));
  return { song, line, before, after, earliest: round(earliest), from: round(Math.max(earliest, line.start - LEAD)), until: round(Math.min(ends, line.start + LONGEST, known ? known.start + NEXT_IN : Infinity)) };
}

/** Where a line goes when it is tapped at `at`: between its neighbours. The ones after it that wait to be checked too make room. */
export function tapped(timeline: Timeline, id: string, at: number): { id: string; at: number }[] {
  const lines = allLyrics(timeline), n = lines.findIndex((line) => line.id === id);
  if (n < 0) return [];
  const first = n ? lines[n - 1].start + APART : 0;
  let free = n + 1;
  while (free < lines.length && asks(lines[free])) free += 1;
  const last = free < lines.length ? lines[free].start - APART * (free - n) : Infinity;
  const moves = [{ id, at: round(Math.max(first, Math.min(last, at - TAP_LATE))) }];
  for (let k = n + 1; k < free; k += 1) {
    const least = moves[moves.length - 1].at + APART;
    if (lines[k].start >= least) break;
    moves.push({ id: lines[k].id, at: round(least) });
  }
  return moves;
}

/** The line is right: at its place, or moved to where it was tapped. Its note goes. */
export function settleLine(timeline: Timeline, id: string, at: number | null, newId: () => string): Timeline {
  const lines = new Map(allLyrics(timeline).map((line) => [line.id, line]));
  const moves = at === null ? [] : tapped(timeline, id, at).filter((move) => Math.abs(move.at - lines.get(move.id)!.start) > 0.02);
  const next = moves.length ? moveLines(timeline, moves.map((move) => { const line = lines.get(move.id)!; return { id: move.id, text: line.text, was: line.start, at: move.at, end: move.at, words: [], kind: 'move' }; }), newId).timeline : timeline;
  return forget(next, [id]);
}

/** Takes the notes away without moving anything. */
export function forget(timeline: Timeline, ids: string[]): Timeline {
  const wanted = new Set(ids);
  return { ...timeline, layers: timeline.layers.map((layer) => (layer.kind === 'text' ? { ...layer, items: layer.items.map((item) => (wanted.has(item.id) && asks(item) ? { ...item, own: item.own!.filter((entry) => entry !== ASK) } : item)) } : layer)) };
}
