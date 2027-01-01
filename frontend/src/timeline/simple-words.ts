/**
 * The simple editor's choices for words: how they appear, their letters, their place and whether they pass behind a
 * person. Each works on one title or on every lyric line at once (a song's lines alternate over two layers), and only
 * writes ordinary title settings, so All tools shows and changes the same things.
 */
import { PAINTS } from './doodles.ts';
import { clipLength, findText, mainLayer, markOwn, MAX_VIDEO_LAYERS, REST_TRANSFORM, sharedKeys, splitClip, updateText, type Clip, type TextItem, type TextLayer, type Timeline, type VideoLayer } from './model.ts';
import type { Preset } from './animation.ts';
import { valueAt, type Transform } from './evaluate.ts';
import { KARAOKE_COLOUR, setKaraoke } from './karaoke.ts';
import { CREDITS } from './song-sections.ts';
import { SONG_LAYER_IDS } from './songSafe.ts';

const round = (value: number) => Math.round(value * 1000) / 1000;

/** Every line of the song, over both of its layers. Credits kept on them are not lyrics. */
export function allLyrics(timeline: Timeline): TextItem[] {
  return timeline.layers.filter((layer): layer is TextLayer => layer.kind === 'text' && SONG_LAYER_IDS.has(layer.id) && !layer.locked)
    .flatMap((layer) => layer.items).filter((item) => !CREDITS.has(item.id) && !item.graphic && !item.layout).sort((a, b) => a.start - b.start);
}

/**
 * Changes each of these titles. A setting that is the same for a whole layer becomes the layer's style, so lines
 * added later match; anything else becomes the title's own.
 */
export function changeWords(timeline: Timeline, ids: string[], changesFor: (text: TextItem) => Partial<TextItem>): Timeline {
  let next = timeline;
  const made = new Map<string, Partial<TextItem>>();
  for (const id of ids) {
    const text = findText(next, id)?.text;
    if (!text) continue;
    const changes = changesFor(text);
    made.set(id, changes);
    next = markOwn(updateText(next, id, changes), id, changes);
  }
  return { ...next, layers: next.layers.map((layer) => {
    if (layer.kind !== 'text' || layer.items.length < 2 || !layer.items.every((item) => made.has(item.id))) return layer;
    const first = made.get(layer.items[0].id)!;
    const same = sharedKeys(first).filter((key) => layer.items.every((item) => JSON.stringify((made.get(item.id) as Record<string, unknown>)[key]) === JSON.stringify((first as Record<string, unknown>)[key])));
    if (!same.length) return layer;
    const style = { ...(layer.style ?? {}) };
    for (const key of same) style[key] = (first as Record<string, unknown>)[key];
    return { ...layer, style, items: layer.items.map((item) => ({ ...item, own: (item.own ?? []).filter((key) => !same.includes(key)) })) };
  }) };
}

/** `seconds` is the longest the entrance takes; a short line gets a third of its time, or half when it is made before our eyes. */
export type Entrance = 'softly' | 'rise' | 'words' | 'mist' | 'far' | 'light' | 'dust' | 'glass' | 'gold' | 'lightning' | 'flowers' | 'paint' | 'wood' | 'ink' | 'at-once';
export type Flower = 'marigold' | 'roses' | 'jasmine';
export const FLOWERS: [Flower, string][] = [['marigold', 'Marigold'], ['roses', 'Rose'], ['jasmine', 'Jasmine']];
export const ENTRANCES: { id: Entrance; label: string; preset: Preset | null; seconds: number }[] = [
  { id: 'softly', label: 'Softly', preset: 'fade', seconds: 0.6 }, { id: 'rise', label: 'Rise up', preset: 'word-rise', seconds: 0.8 },
  { id: 'words', label: 'Word by word', preset: 'word-fade', seconds: 1 }, { id: 'mist', label: 'Out of the mist', preset: 'blur', seconds: 0.7 },
  { id: 'far', label: 'From far away', preset: 'push-through', seconds: 1 },
  { id: 'light', label: 'Written in light', preset: 'light-write', seconds: 2 },
  { id: 'dust', label: 'Out of gold dust', preset: 'dust', seconds: 1.4 },
  { id: 'glass', label: 'Broken glass', preset: 'shatter', seconds: 1.2 },
  { id: 'gold', label: 'Liquid gold', preset: 'molten-gold', seconds: 2.4 }, { id: 'lightning', label: 'Lightning', preset: 'lightning', seconds: 1.6 },
  { id: 'flowers', label: 'Flowers', preset: 'marigold', seconds: 2.4 }, { id: 'paint', label: 'Painted', preset: 'paint', seconds: 0.9 }, { id: 'wood', label: 'Painted wood', preset: 'wood', seconds: 1.6 }, { id: 'ink', label: 'Handwritten', preset: 'ink', seconds: 2 }, { id: 'at-once', label: 'At once', preset: null, seconds: 0 },
];
/** Which flowers the words are made of, if they are. */
export const flowerOf = (text: TextItem): Flower | null => FLOWERS.find(([id]) => id === text.enter?.preset)?.[0] ?? null;
export const entranceOf = (text: TextItem): Entrance | null => (flowerOf(text) ? 'flowers' : ENTRANCES.find((item) => item.preset === (text.enter?.preset ?? null))?.id ?? null);
const TAKES_TIME = new Set<Entrance>(['light', 'gold', 'lightning', 'flowers', 'ink']);  // Half of a short line's time, to be seen happening.

const ARRIVED = 1.5;  // Movement that is over by now was the line's way in.
/** A line that also travels to its place as it appears rests there from the start, so only the chosen entrance shows. */
function settled(text: TextItem): Transform {
  const transform = text.transform ?? REST_TRANSFORM;
  const keyframes = { ...transform.keyframes };
  const next: Transform = { ...transform };
  for (const key of Object.keys(keyframes) as (keyof typeof keyframes)[]) {
    const keys = keyframes[key];
    if (!keys?.length || keys[keys.length - 1].t > Math.min(ARRIVED, text.length / 2)) continue;
    (next as Record<string, unknown>)[key] = keys[keys.length - 1].v;
    delete keyframes[key];
  }
  return { ...next, keyframes };
}

export function setEntrance(timeline: Timeline, ids: string[], entrance: Entrance, flower: Flower = 'marigold'): Timeline {
  const { preset: usual, seconds } = ENTRANCES.find((item) => item.id === entrance)!, preset: Preset | null = entrance === 'flowers' ? flower : usual;
  return changeWords(timeline, ids, (text) => ({
    enter: preset ? { preset, duration: round(Math.min(seconds, Math.max(0.3, text.length / (TAKES_TIME.has(entrance) ? 2 : 3)))) } : null,
    ...(preset === 'wood' && !text.word_colors ? { word_colors: [...PAINTS] } : {}),
    exit: preset === 'wood' ? { preset, duration: 0.3 } : preset === 'dust' || preset === 'shatter' || preset === 'paint' || preset === 'ink' || preset === flower ? { preset, duration: round(Math.min(1.2, text.length / 3)) } : preset ? { preset: 'fade', duration: round(Math.min(0.5, text.length / 4)) } : null,
    transform: settled(text),
  }));
}

export type Letters = 'plain' | 'gold' | 'dark-card' | 'light-card' | 'rose' | 'outline';
const BARE = { fill: null, knockout: null, design: null, band_color: null, depth: null } satisfies Partial<TextItem>;
const ROSE = ['#ffe3ee', '#ff7aa8'];
export const LETTERS: { id: Letters; label: string; changes: Partial<TextItem> }[] = [
  { id: 'plain', label: 'Plain', changes: { ...BARE, style: 'shadow', color: '#ffffff' } },
  { id: 'gold', label: 'Gold', changes: { ...BARE, style: 'shadow', color: '#ffffff', fill: { kind: 'gold' } } },
  { id: 'dark-card', label: 'Dark card', changes: { ...BARE, style: 'band', color: '#ffffff', band_color: '#121016' } },
  { id: 'light-card', label: 'White card', changes: { ...BARE, style: 'band', color: '#121016', band_color: '#ffffff' } },
  { id: 'rose', label: 'Rose', changes: { ...BARE, style: 'shadow', color: '#ffffff', fill: { kind: 'gradient', colours: [...ROSE] } } },
  { id: 'outline', label: 'Outline', changes: { ...BARE, style: 'outline', color: '#ffffff' } },
];
/** Letters that light up as sung take one flat colour, not a filled one; each with a colour for the sung word that shows on it. */
const FLAT: Partial<Record<Letters, string>> = { gold: '#f7c95c', rose: '#ff9dbf' };
const SUNG: Partial<Record<Letters, string>> = { gold: '#ffffff', rose: '#ffffff', 'light-card': '#d02868' };

export function lettersOf(text: TextItem): Letters | null {
  if (text.knockout || text.design || text.depth?.amount) return null;
  const flat = (Object.keys(FLAT) as Letters[]).find((id) => FLAT[id] === text.color.toLowerCase());
  if (flat && text.style === 'shadow' && !text.fill) return flat;
  if (text.fill) return text.fill.kind === 'gold' ? 'gold' : text.fill.colours?.join() === ROSE.join() ? 'rose' : null;
  if (text.style === 'band') return !text.band_color ? null : text.band_color.toLowerCase() === '#ffffff' ? 'light-card' : 'dark-card';
  return text.style === 'outline' ? 'outline' : 'plain';
}
export function setLetters(timeline: Timeline, ids: string[], letters: Letters): Timeline {
  const { changes } = LETTERS.find((item) => item.id === letters)!;
  return changeWords(timeline, ids, (text) => (!text.karaoke ? structuredClone(changes)
    : { ...structuredClone(changes), ...(FLAT[letters] ? { fill: null, color: FLAT[letters] } : {}), karaoke: { ...text.karaoke, color: SUNG[letters] ?? KARAOKE_COLOUR } }));
}

export type Place = TextItem['position'];
const MARGIN = 0.42;  // The words' edge from the middle of their own picture (the 8% margin in timeline_service.py).
const RAISED = 0.055;  // Clear of a line of credits running along the bottom.
const restValue = (text: TextItem, key: 'x' | 'y' | 'scale') => valueAt(text.transform ?? REST_TRANSFORM, key, text.length / 2);

/** Where the words really are, whatever moved them there; none when they stand to one side. */
export function placeOf(text: TextItem): Place | null {
  if (text.pin || Math.abs(restValue(text, 'x') - 0.5) > 0.06) return null;
  const middle = restValue(text, 'y') + (text.position === 'top' ? -0.35 : text.position === 'bottom' ? 0.35 : 0) * restValue(text, 'scale');
  return middle < 0.36 ? 'top' : middle > 0.64 ? 'bottom' : 'center';
}

/** Whether something else is written along the bottom of the picture while one of these lines shows. */
function bottomTaken(timeline: Timeline, lines: TextItem[]): boolean {
  const own = new Set([...lines, ...allLyrics(timeline)].map((line) => line.id));
  return timeline.layers.some((layer) => layer.kind === 'text' && !layer.hidden && layer.items.some((item) => !own.has(item.id) && !item.graphic && placeOf({ ...item, transform: { ...(item.transform ?? REST_TRANSFORM), x: 0.5, keyframes: {} } }) === 'bottom'
    && lines.some((line) => line.start < item.start + item.length && item.start < line.start + line.length)));
}

/** Top, middle or bottom, in the middle of the picture's width, keeping the words' size and their distance from the edge. */
export function setPlace(timeline: Timeline, ids: string[], place: Place): Timeline {
  const lines = ids.flatMap((id) => findText(timeline, id)?.text ?? []);
  const raised = place === 'bottom' && bottomTaken(timeline, lines) ? RAISED : 0;
  return changeWords(timeline, ids, (text) => {
    const { x: _x, y: _y, ...keyframes } = text.transform?.keyframes ?? {};
    const away = MARGIN * (1 - restValue(text, 'scale'));
    const y = place === 'top' ? 0.5 - away : place === 'bottom' ? 0.5 + away - raised : 0.5;
    return { position: place, align: 'center', pin: null, keep_clear: null, stay_with: null, transform: { ...(text.transform ?? REST_TRANSFORM), x: 0.5, y: round(y), keyframes } };
  });
}

/** Each word lights up as it is sung, or stops. The letters keep their style either way. */
export function setSungLight(timeline: Timeline, ids: string[], on: boolean): Timeline {
  let next = setKaraoke(timeline, ids, on ? KARAOKE_COLOUR : null);
  for (const letters of ['gold', 'rose', 'light-card'] as const) {
    const lines = ids.filter((id) => { const text = findText(next, id)?.text; return text && lettersOf(text) === letters; });
    if (lines.length) next = setLetters(next, lines, letters);
  }
  return next;
}

const during = (item: { start: number }, length: number, text: TextItem) => item.start < text.start + text.length - 0.01 && item.start + length > text.start + 0.01;
/** The layer of people cut out in front of this title, while it shows. */
function coverOf(timeline: Timeline, text: TextItem): VideoLayer | null {
  const index = timeline.layers.findIndex((layer) => layer.kind === 'text' && layer.items.some((item) => item.id === text.id));
  const above = timeline.layers[index + 1];
  return above?.kind === 'video' && above.name === 'Person' ? above : null;
}
/** The people are in front for as long as the title shows, not only for part of it. */
export function behindThroughout(timeline: Timeline, text: TextItem): boolean {
  const clips = (coverOf(timeline, text)?.items ?? []).filter((clip) => during(clip, clipLength(clip), text)).sort((a, b) => a.start - b.start);
  let covered = text.start;
  for (const clip of clips) if (clip.start <= covered + 0.05) covered = Math.max(covered, clip.start + clipLength(clip));
  return covered >= text.start + text.length - 0.05;
}
export const isBehindPerson = (timeline: Timeline, text: TextItem) => Boolean(coverOf(timeline, text)?.items.some((clip) => during(clip, clipLength(clip), text)));

/**
 * The words pass behind the people, over every picture they are shown on. Only the moments of this title are cut out,
 * so other lines on the same layer stay in front. The same timeline back when there is no room for another layer.
 */
export function setBehindPerson(timeline: Timeline, id: string, on: boolean, newId: () => string): Timeline {
  const found = findText(timeline, id);
  if (!found) return timeline;
  const { text, layer } = found;
  const cover = coverOf(timeline, text);
  const kept = cover?.items.filter((clip) => !during(clip, clipLength(clip), text)) ?? [];
  const withCover = (items: Clip[]): Timeline => cover
    ? { ...timeline, layers: items.length ? timeline.layers.map((item) => (item === cover ? { ...cover, items } : item)) : timeline.layers.filter((item) => item !== cover) }
    : { ...timeline, layers: timeline.layers.flatMap((item): Timeline['layers'] => (item === layer ? [item, { id: newId(), kind: 'video', name: 'Person', items }] : [item])) };
  if (!on) return cover ? withCover(kept) : timeline;
  if (!cover && timeline.layers.filter((item) => item.kind === 'video').length >= MAX_VIDEO_LAYERS) return timeline;
  const cut = splitClip(splitClip(timeline, text.start, newId()), text.start + text.length, newId());
  const copies = mainLayer(cut).items.filter((clip) => during(clip, clipLength(clip), text)).map((clip): Clip => ({
    ...clip, id: newId(), cutout: 'remove', cutout_pick: null, muted: true, clean_voice: false, enter: null, exit: null, transition_in: null, fade_in: 0, fade_out: 0 }));
  return copies.length ? withCover([...kept, ...copies].sort((a, b) => a.start - b.start)) : timeline;
}
