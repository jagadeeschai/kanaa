/**
 * The feel of the whole video: how its words appear, how its pictures arrive and how the camera moves through them.
 * Movement only: colours, letters, fonts and words stay. What the person set on one item themselves stays too: it is
 * noted on the item (`own`), and once a video has a feel, the few items that no longer match it were set by hand.
 */
import type { TransitionKind } from './animation.ts';
import { livingSource, extrasOf, type LivingChoice } from './living.ts';
import { clipLength, mainLayer, textLayers, updateClip, type Clip, type LivingMove, type TextItem, type Timeline } from './model.ts';
import { arrivingPictures, movingSeconds, startMoving } from './simple-pictures.ts';
import { flownInto } from './flights.ts';
import { allLyrics, entranceOf, setEntrance, type Entrance } from './simple-words.ts';

export type FeelId = 'calm' | 'romantic' | 'grand' | 'lively';
type Arrive = { kind: TransitionKind; duration: number } | null;
export type Feel = { id: FeelId; label: string; about: string; words: Entrance; /** To a new picture, and between shots of one picture. */ scene: Arrive; shot: Arrive; moves: LivingMove[]; strength: number };
export const FEELS: Feel[] = [
  { id: 'calm', label: 'Calm', about: 'Everything comes and goes slowly', words: 'softly', scene: { kind: 'crossfade', duration: 1.2 }, shot: { kind: 'crossfade', duration: 0.8 }, moves: ['push-in', 'pull-out'], strength: 0.6 },
  { id: 'romantic', label: 'Romantic', about: 'Words out of the mist, soft light', words: 'mist', scene: { kind: 'light-wipe', duration: 0.9 }, shot: { kind: 'cross-blur', duration: 0.7 }, moves: ['orbit-right', 'push-in', 'orbit-left', 'pull-out'], strength: 0.8 },
  { id: 'grand', label: 'Grand', about: 'Big, like a film trailer', words: 'far', scene: { kind: 'dip', duration: 1 }, shot: { kind: 'crossfade', duration: 0.6 }, moves: ['push-in', 'rise', 'orbit-right', 'pull-out'], strength: 1.2 },
  { id: 'lively', label: 'Lively', about: 'Quick cuts, words that jump up', words: 'rise', scene: { kind: 'light-wipe', duration: 0.5 }, shot: null, moves: ['drift-right', 'push-in', 'drift-left', 'orbit-left'], strength: 1.3 },
];
export const feelOf = (timeline: Timeline): Feel | null => FEELS.find((feel) => feel.id === timeline.feel) ?? null;

/**
 * The marks a person's choice for one item leaves in its `own`. The prefix keeps them apart from the settings' names
 * there, which say only that a value differs from its layer's style.
 */
export type Mine = 'mine:enter' | 'mine:transition_in' | 'mine:living';
export const isMine = (item: { own?: string[] }, key: Mine) => (item.own ?? []).includes(key);
/** Notes that the person chose this for these items alone, or (`mine` false) for the whole video. */
export function markMine(timeline: Timeline, ids: string[], key: Mine, mine: boolean): Timeline {
  const wanted = new Set(ids);
  const mark = <T extends { id: string; own?: string[] }>(item: T): T => (!wanted.has(item.id) || isMine(item, key) === mine ? item : { ...item, own: mine ? [...(item.own ?? []), key] : item.own!.filter((entry) => entry !== key) });
  return { ...timeline, layers: timeline.layers.map((layer) => (layer.kind === 'video' ? { ...layer, items: layer.items.map(mark) } : layer.kind === 'text' ? { ...layer, items: layer.items.map(mark) } : layer)) };
}

/** The words a feel moves: the song's lyrics, or in a video without any its plain titles. Credits and graphics have their own way. */
export function feelWords(timeline: Timeline): TextItem[] {
  const lyrics = allLyrics(timeline);
  // Lyrics with cinematic depth come their own way, chosen for the whole song (lyric-depth.ts).
  return lyrics.length ? lyrics.filter((line) => !line.lyric_depth) : textLayers(timeline).filter((layer) => !layer.locked).flatMap((layer) => layer.items).filter((item) => !item.graphic && !item.layout && !item.depth);
}
const wantedArrival = (timeline: Timeline, feel: Feel, clip: Clip): Arrive => {
  const items = mainLayer(timeline).items, before = items[items.findIndex((item) => item.id === clip.id) - 1];
  return before && livingSource(before) === livingSource(clip) ? feel.shot : feel.scene;
};
const sameArrival = (now: Clip['transition_in'], wanted: Arrive) => (now?.kind ?? null) === (wanted?.kind ?? null) && (!wanted || Math.abs(now!.duration - wanted.duration) < 1e-6);
/** A few items unlike the rest were set by hand; when most are, the whole video was changed, and that is no one item's own. */
const few = <T>(items: T[], unlike: (item: T) => boolean): T[] => { const found = items.filter(unlike); return found.length * 2 < items.length ? found : []; };

/** The feel on the words and the way pictures arrive. `kept` counts what the person set and is left as it was. */
export function applyFeel(timeline: Timeline, id: FeelId): { timeline: Timeline; kept: number } {
  const feel = FEELS.find((item) => item.id === id)!, had = feelOf(timeline);
  const words = feelWords(timeline), pictures = arrivingPictures(timeline);
  const oddWords = few(words, (text) => (had ? entranceOf(text) !== had.words : (text.own ?? []).includes('enter')));
  const oddPictures = had ? few(pictures, (clip) => !sameArrival(clip.transition_in, had.scene) && !sameArrival(clip.transition_in, had.shot)) : [];
  const keptWords = words.filter((text) => isMine(text, 'mine:enter') || oddWords.includes(text));
  const keptPictures = pictures.filter((clip) => isMine(clip, 'mine:transition_in') || oddPictures.includes(clip) || flownInto(timeline, clip.id));
  let next = setEntrance(timeline, words.filter((text) => !keptWords.includes(text)).map((text) => text.id), feel.words);
  next = markMine(next, keptWords.map((text) => text.id), 'mine:enter', true);
  next = markMine(next, keptPictures.map((clip) => clip.id), 'mine:transition_in', true);
  for (const clip of pictures) if (!keptPictures.includes(clip)) next = updateClip(next, clip.id, { transition_in: wantedArrival(timeline, feel, clip) });
  return { timeline: { ...next, feel: id }, kept: keptWords.length + keptPictures.length };
}

export type FeelMove = { clipId: string; picture: number; choice: LivingChoice };
/** The camera moves the feel asks for, in turn, for every picture that does not have a fitting one or one of the person's own. */
export function feelMoves(timeline: Timeline, id: FeelId, isPicture: (mediaId: number) => boolean): FeelMove[] {
  const feel = FEELS.find((item) => item.id === id)!;
  let turn = 0;
  return arrivingPictures(timeline).concat(firstPicture(timeline)).sort((a, b) => a.start - b.start).flatMap((clip): FeelMove[] => {
    const picture = livingSource(clip);
    if (!(clip.living || isPicture(picture)) || clip.enabled === false || clip.popout || clip.freeze != null || clip.freeze3d || clip.cutout || clipLength(clip) < 1) return [];
    const move = feel.moves[turn++ % feel.moves.length];
    if (isMine(clip, 'mine:living') || (clip.living && feel.moves.includes(clip.living.move) && Math.abs(clip.living.strength - feel.strength) < 1e-6)) return [];
    return [{ clipId: clip.id, picture, choice: { move, strength: feel.strength, dust: clip.living?.dust ?? 0, mist: clip.living?.mist ?? 0, ...extrasOf(clip.living) } }];
  });
}
/** The picture that opens the film has nothing to arrive from, but its camera moves like the others. */
function firstPicture(timeline: Timeline): Clip[] {
  const items = mainLayer(timeline).items, arriving = new Set(arrivingPictures(timeline).map((clip) => clip.id));
  const first = items.find((clip) => clip.id !== 'brand-intro');
  return first && !arriving.has(first.id) ? [first] : [];
}

/** About how long the moves take to make, in minutes, from measurements on this Mac: a new picture is read once, then drawn. */
export function movesTake(timeline: Timeline, moves: FeelMove[]): number {
  const seconds = moves.reduce((sum, move) => sum + movingSeconds(mainLayer(timeline).items.find((clip) => clip.id === move.clipId)!), 0);
  return Math.max(1, Math.round((new Set(moves.map((move) => move.picture)).size * 15 + seconds * 0.7) / 60));
}
/** Every move that was made, in one step. A picture that was changed, cut or removed meanwhile is left alone, and so is one
 *  whose camera is the person's own, unless `any`: weather keeps the camera as it was. */
export function landMoves(timeline: Timeline, asked: Timeline, made: { move: FeelMove; id: number; seconds: number }[], newId: () => string, any = false): { timeline: Timeline; done: number } {
  const was = (from: Timeline, id: string) => mainLayer(from).items.find((clip) => clip.id === id);
  let next = timeline, done = 0;
  for (const { move, id, seconds } of made) {
    const now = was(timeline, move.clipId), then = was(asked, move.clipId);
    if (!now || !then || now.media_id !== then.media_id || clipLength(now) > clipLength(then) + 0.01 || (!any && isMine(now, 'mine:living'))) continue;
    next = startMoving(next, move.clipId, move.picture, { id, seconds }, move.choice, newId); done += 1;
  }
  return { timeline: next, done };
}
