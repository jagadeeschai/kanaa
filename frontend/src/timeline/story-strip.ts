/**
 * What the simple editor's strip shows: the pictures of the main track, one line of words under them, and the sound.
 * It only reads the timeline. Words sit at their own times, so a lyric may run across two pictures.
 */
import { clipLength, isEffectSounds, mainLayer, type AudioLayer, type Clip, type Sound, type Timeline } from './model.ts';

/** Pixels a second on the strip: a 5 second scene is about as wide as its picture. */
export const STRIP_SCALE = 24;
/** Words shorter than this on the strip can't be read or tapped. */
const MIN_WORDS_SECONDS = 0.35;
/** A long graphic under a short title still shows where at least this much of it is free. */
const MIN_FREE_SECONDS = 1.5;

export type StripScene = { id: string; clip: Clip; start: number; length: number };
export type StripWords = { id: string; start: number; length: number; text: string; /** Other words and graphics on screen in this time, which have no room of their own. */ more: { id: string; label: string }[] };
export type Strip = { scenes: StripScene[]; words: StripWords[]; total: number };

const GRAPHIC = 3;
const LYRIC_LAYERS = new Set(['lyric-titles', 'lyrics-answer']);
const oneLine = (text: string) => text.replace(/\s+/g, ' ').trim();

type Entry = { id: string; start: number; end: number; text: string; rank: number };

/** Every piece of writing, the ones that tell the story first: lyrics, then captions, then titles, then graphics. */
function entries(timeline: Timeline): Entry[] {
  const found: Entry[] = [];
  for (const layer of timeline.layers) {
    if (layer.hidden || layer.id.startsWith('__')) continue;
    if (layer.kind === 'text') {
      for (const item of layer.items) {
        const own = oneLine(item.text ?? '');
        const text = item.graphic ? own.charAt(0).toUpperCase() + own.slice(1) : own;
        const rank = LYRIC_LAYERS.has(layer.id) ? 0 : item.graphic ? GRAPHIC : 2;
        found.push({ id: item.id, start: item.start, end: item.start + item.length, text: text || (item.graphic ? 'Graphic' : 'Title'), rank });
      }
    } else if (layer.kind === 'captions') {
      for (const item of layer.items) found.push({ id: item.id, start: item.start, end: item.start + item.length, text: oneLine(item.words.map((word) => word.w).join(' ')), rank: 1 });
    }
  }
  return found.sort((a, b) => a.rank - b.rank || a.start - b.start);
}

/** The longest part of `entry` that nothing placed covers. */
function freePart(entry: Entry, placed: Entry[]): Entry | null {
  let from = entry.start, best: Entry | null = null;
  const consider = (start: number, end: number) => { if (end - start >= MIN_FREE_SECONDS && end - start > (best ? best.end - best.start : 0)) best = { ...entry, start, end }; };
  for (const other of [...placed].sort((a, b) => a.start - b.start)) {
    if (other.end <= from || other.start >= entry.end) continue;
    consider(from, other.start);
    from = Math.max(from, other.end);
  }
  consider(from, entry.end);
  return best;
}

export function buildStrip(timeline: Timeline, total: number): Strip {
  const scenes = [...mainLayer(timeline).items].sort((a, b) => a.start - b.start).map((clip) => ({ id: clip.id, clip, start: clip.start, length: clipLength(clip) }));
  const placed: Entry[] = [], waiting: Entry[] = [];
  for (const entry of entries(timeline)) {
    // Lyrics overlap a little as one dissolves into the next, so a new line only needs its own beginning.
    const clash = placed.some((other) => (entry.rank === other.rank
      ? Math.abs(entry.start - other.start) < MIN_WORDS_SECONDS || (entry.start > other.start && entry.end <= other.end)
      : entry.start < other.end && entry.end > other.start));
    if (!clash) { placed.push(entry); continue; }
    waiting.push(entry);
    const free = entry.rank === GRAPHIC ? freePart(entry, placed) : null;
    if (free) placed.push(free);
  }
  placed.sort((a, b) => a.start - b.start);
  const words = placed.map((entry, index) => {
    const end = Math.min(entry.end, placed[index + 1]?.start ?? Infinity);
    return { id: entry.id, start: entry.start, length: Math.max(0, end - entry.start), text: entry.text,
      more: waiting.filter((other) => other.id !== entry.id && other.start < end && other.end > entry.start).map((other) => ({ id: other.id, label: other.text })) };
  });
  return { scenes, words, total };
}

/** The scene showing at `t`; the last one once the pictures have ended. */
export function sceneAt(strip: Strip, t: number): StripScene | undefined {
  return strip.scenes.find((scene) => t >= scene.start && t < scene.start + scene.length) ?? strip.scenes[strip.scenes.length - 1];
}

/** Where to go to see an item properly: past the change from the scene before, or once words have finished appearing. Stays put when already on it. */
export function momentOf(item: { start: number; length: number }, t: number, settle: number): number {
  if (t >= item.start && t < item.start + item.length) return t;
  return Math.round((item.start + Math.min(item.length / 2, settle)) * 1000) / 1000;
}

/** How far into a scene its transition from the one before lasts. */
export const sceneSettle = (clip: Clip) => (clip.transition_in?.duration ?? 0) / 2 + 0.05;

const heard = (layer: AudioLayer, sound: Sound) => !isEffectSounds(layer) && !layer.muted && !layer.hidden && !sound.muted && sound.volume > 0;

/** The sounds heard, music and voice together, each with its own times. The film effects' own are left out: they belong to their effects. */
export function stripSounds(timeline: Timeline): { sound: Sound; start: number; end: number; volume: number }[] {
  return timeline.layers.flatMap((layer) => (layer.kind === 'audio' ? layer.items.filter((sound) => heard(layer, sound)).map((sound) => ({
    sound, start: sound.start, end: sound.start + (sound.out - sound.in) / (sound.speed || 1), volume: Math.min(1, sound.volume * (layer.volume ?? 1)) })) : []));
}

/** The sound to open when the line is tapped at `t`; tapping again moves to the next one playing there. */
export function soundAt(timeline: Timeline, t: number, selectedId: string | null): string | null {
  const here = stripSounds(timeline).filter((entry) => t >= entry.start && t < entry.end).sort((a, b) => (a.end - a.start) - (b.end - b.start));
  if (!here.length) return null;
  const at = here.findIndex((entry) => entry.sound.id === selectedId);
  return here[(at + 1) % here.length].sound.id;
}
