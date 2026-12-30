/**
 * Fly through the scenes: at the end of one picture the camera dives on into it, past its people, and its distance opens
 * onto the next one (fly_through.py). The flight is the tail of the first picture's made video, so nothing on the
 * timeline moves and the cut after it is a plain one. It is drawn for one next picture, framed one way: `staleFlights`
 * finds those whose next picture has changed since, to be made again.
 */
import { valueAt } from './evaluate.ts';
import { livingSource, livingChoice, NO_LOOKS, type LivingChoice } from './living.ts';
import { clipLength, fittedSize, mainLayer, type Clip, type Flight, type Format, type SourceFacts, type Timeline } from './model.ts';
import { asItIs, centred, followMain, movingSeconds, resting } from './simple-pictures.ts';

export const FLIGHT_SECONDS = 2;
const SHARE = 0.5;  // Never more than this much of a shot,
const SHORTEST = 1;  // which lasts at least this long.
const TOUCHING = 0.05;
type Facts = (mediaId: number) => SourceFacts | undefined;
type Size = { width: number; height: number };
const to = (value: number, places: number) => Math.round(value * 10 ** places) / 10 ** places;

/** The size a living picture is made at (read_picture in living_picture_service.py). */
export const madeSize = ({ width, height }: Size): Size => { const by = 2560 / Math.max(width, height); return { width: Math.max(2, Math.round((width * by) / 2) * 2), height: Math.max(2, Math.round((height * by) / 2) * 2) }; };

/** Where this picture's pixels are in the next one's, and the part of it that shows. Mirrors framed in fly_through.py. */
export function framedFor(here: Lies, onward: Lies, frame: Format, sizes: [Size, Size]): Pick<Flight, 'place' | 'view'> {
  const [mine, theirs] = [here, onward].map((lies, n) => (fittedSize(sizes[n], 0, frame).width / sizes[n].width) * lies.scale);
  const across = (key: 'x' | 'y', side: 'width' | 'height') => to(((here[key] - onward[key]) * frame[side] - (sizes[0][side] / 2) * mine) / theirs + sizes[1][side] / 2, 2);
  const edge = (key: 'x' | 'y', side: 'width' | 'height', share: number) => to(Math.min(1, Math.max(0, 0.5 + ((share - here[key]) * frame[side]) / (sizes[0][side] * mine))), 4);
  return { place: [to(mine / theirs, 4), across('x', 'width'), across('y', 'height')], view: [edge('x', 'width', 0), edge('y', 'height', 0), edge('x', 'width', 1), edge('y', 'height', 1)] };
}
type Lies = { x: number; y: number; scale: number };
const lies = (clip: Clip, t: number): Lies => ({ x: valueAt(clip.transform, 'x', t), y: valueAt(clip.transform, 'y', t), scale: valueAt(clip.transform, 'scale', t) });

/** A whole, upright picture playing plainly: anything else is not where the flight would leave it. */
const plain = (clip: Clip, isPicture: (mediaId: number) => boolean) => Boolean((clip.living || isPicture(clip.media_id)) && clip.enabled !== false && !clip.popout && clip.freeze == null && !clip.freeze3d && !clip.cutout && !clip.reverse && !clip.ramp
  && (clip.stretch ?? 1) === 1 && !clip.adjust.rotation && !clip.adjust.flip_horizontal && !clip.adjust.flip_vertical && Math.abs(valueAt(clip.transform, 'rotation', 0)) < 0.01 && clipLength(clip) >= SHORTEST);
/** `id` and the picture after it, when the camera can fly from the one into the other. Shots of one picture cannot: there is nowhere to fly to. */
export function pairFrom(timeline: Timeline, id: string, isPicture: (mediaId: number) => boolean): [Clip, Clip] | null {
  const items = mainLayer(timeline).items, at = items.findIndex((clip) => clip.id === id), clip = items[at], next = items[at + 1];
  return at >= 0 && next && plain(clip, isPicture) && plain(next, isPicture) && livingSource(clip) !== livingSource(next) && Math.abs(clip.start + clipLength(clip) - next.start) < TOUCHING ? [clip, next] : null;
}
/** The picture before `id`: the one that flies into it. */
export const beforeIt = (timeline: Timeline, id: string): Clip | undefined => { const items = mainLayer(timeline).items; return items[items.findIndex((clip) => clip.id === id) - 1]; };
/** The pictures among `ids` the camera can fly into. */
export const canFlyInto = (timeline: Timeline, ids: string[], isPicture: (mediaId: number) => boolean) => ids.filter((id) => { const before = beforeIt(timeline, id); return before && pairFrom(timeline, before.id, isPicture); });
/** Whether its flight is in the part of the video that plays: a clip cut short before it has none. */
const plays = (clip: Clip) => Boolean(clip.living?.fly && clip.out > clip.living.fly.at - clip.living.fly.lasts + 0.02);
/** Whether the picture before flies on into `id`. */
export function flownInto(timeline: Timeline, id: string): boolean { const before = beforeIt(timeline, id); return Boolean(before && plays(before) && !mainLayer(timeline).items.find((clip) => clip.id === id)?.transition_in); }

const lengthOf = (clip: Clip, facts: Facts, fps: number) => (facts(clip.media_id)?.media_type === 'video' && facts(clip.media_id)?.duration) || Math.max(2, Math.round(movingSeconds(clip) * fps)) / fps;
const sizeOf = (clip: Clip, facts: Facts): Size | null => { const known = facts(clip.media_id) ?? facts(livingSource(clip)); return known?.width && known.height ? madeSize({ width: known.width, height: known.height }) : null; };
/** The flight from `here` into `onward`, both living pictures, as they are now. */
function flightFor(here: Clip, onward: Clip, facts: Facts, format: Format): Flight | null {
  const sizes = [sizeOf(here, facts), sizeOf(onward, facts)];
  if (!here.living || !onward.living || !sizes[0] || !sizes[1]) return null;
  const { fly: _, ...next } = { original_media_id: onward.living.original_media_id, ...livingChoice(onward) };
  return { next, length: to(lengthOf(onward, facts, format.fps), 2), at: to(here.out, 3), begin: to(onward.in, 3), lasts: to(Math.min(FLIGHT_SECONDS, (here.out - here.in) * SHARE), 3), speed: to(onward.speed / here.speed, 4),
    ...framedFor(lies(here, clipLength(here)), lies(onward, 0), format, [sizes[0], sizes[1]]) };
}
/** The same flight to the eye: a hair of rounding is no reason to make it again. */
export function sameFlight(a: Flight | null | undefined, b: Flight | null | undefined): boolean {
  if (!a || !b) return !a && !b;
  const close = (x: number, y: number, by: number) => Math.abs(x - y) <= by;
  const shot = ({ weather, weather_amount, to_dust, energy, day, who, act, ...rest }: Flight['next']) => JSON.stringify([rest.original_media_id, rest.move, rest.strength, rest.dust, rest.mist, weather ?? 'none', weather && weather !== 'none' ? weather_amount ?? 0 : 0, to_dust ?? 'none', energy ?? 'none', day ?? 'none', who ?? [], act ? [act.style, act.amount, act.beats, act.holds, act.light] : null]);
  return shot(a.next) === shot(b.next) && close(a.length, b.length, 0.05) && close(a.at, b.at, 0.012) && close(a.begin, b.begin, 0.012) && close(a.lasts, b.lasts, 0.02) && close(a.speed, b.speed, 0.002)
    && close(a.place[0], b.place[0], 0.0006) && close(a.place[1], b.place[1], 1.5) && close(a.place[2], b.place[2], 1.5) && a.view.every((value, n) => close(value, b.view[n], 0.003));
}

/** One video to make for a clip, and the clip as it will be with it. */
export type FlightJob = { clipId: string; picture: number; seconds: number; choice: LivingChoice; clip: Clip };
export type FlightPlan = { jobs: FlightJob[]; /** The pictures flown into. */ into: string[]; /** Those it cannot be done for. */ skipped: number };

/** The `wanted` pictures flying on into the ones after them (`false`: no longer), and whatever has to be made for that. Plain photos become living pictures as they stand. */
export function planFlights(timeline: Timeline, wanted: Map<string, boolean>, facts: Facts): FlightPlan {
  const { fps } = timeline.format, items = mainLayer(timeline).items, isPicture = (id: number) => facts(id)?.media_type === 'image';
  const now = new Map<string, Clip>(), into: string[] = [];
  let skipped = 0;
  const living = (clip: Clip): Clip => {
    const known = now.get(clip.id);
    if (known) return known;
    const made: Clip = clip.living ? clip : { ...clip, ...NO_LOOKS, ...centred(clipLength(clip), lengthOf(clip, facts, fps)), ramp: null, reverse: false, transform: resting(clip), living: { original_media_id: clip.media_id, ...asItIs(clip) } };
    now.set(clip.id, made);
    return made;
  };
  const pairs: [string, string][] = [];
  for (const [id, on] of wanted) {
    const pair = on ? pairFrom(timeline, id, isPicture) : null, clip = items.find((item) => item.id === id);
    if (pair && sizeOf(pair[0], facts) && sizeOf(pair[1], facts)) { living(pair[0]); living(pair[1]); pairs.push([id, pair[1].id]); into.push(pair[1].id); }
    else {
      skipped += Number(on);
      if (clip?.living?.fly) now.set(id, { ...clip, living: { ...clip.living, fly: null } });
    }
  }
  for (const [id, next] of pairs) { const clip = now.get(id)!; now.set(id, { ...clip, living: { ...clip.living!, fly: flightFor(clip, now.get(next)!, facts, timeline.format) } }); }
  const jobs = items.flatMap((clip): FlightJob[] => {
    const next = now.get(clip.id);
    if (!next || (clip.living && sameFlight(clip.living.fly, next.living!.fly))) return [];
    return [{ clipId: clip.id, picture: livingSource(next), seconds: to(clip.living ? lengthOf(clip, facts, fps) : movingSeconds(clip), 2), choice: livingChoice(next), clip: next }];
  });
  return { jobs, into, skipped };
}

/** Pictures whose next one was changed, moved, framed anew, given a transition or taken away since their flight was made: true to fly on into what is there now, false to stop. */
export function staleFlights(timeline: Timeline, facts: Facts): Map<string, boolean> {
  const items = mainLayer(timeline).items, stale = new Map<string, boolean>();
  items.forEach((clip, at) => {
    const next = items[at + 1];
    if (!plays(clip) || !facts(clip.media_id) || (next && !facts(next.media_id))) return;  // Not known here yet: nothing to go by.
    const pair = next?.transition_in ? null : pairFrom(timeline, clip.id, (id) => facts(id)?.media_type === 'image');
    if (!pair) stale.set(clip.id, false);
    else if (!next.living || !sameFlight(clip.living!.fly, flightFor(clip, next, facts, timeline.format))) stale.set(clip.id, true);
  });
  return stale;
}

/** What was made, put in: pictures changed meanwhile are left alone. The pictures flown into arrive without a transition of their own. */
export function landFlights(timeline: Timeline, asked: Timeline, plan: FlightPlan, made: Map<string, number>, newId: () => string): { timeline: Timeline; done: string[] } {
  const then = new Map(mainLayer(asked).items.map((clip) => [clip.id, clip])), jobs = new Map(plan.jobs.map((job) => [job.clipId, job])), main = mainLayer(timeline);
  const same = (clip: Clip) => { const was = then.get(clip.id); return Boolean(was && was.media_id === clip.media_id && Math.abs(was.in - clip.in) < 0.002 && Math.abs(was.out - clip.out) < 0.002); };
  const lands = new Set<string>(), arrived = new Set<string>();
  for (let at = main.items.length - 1; at >= 0; at -= 1) {  // From the end: a flight is right only when what it flies into is there.
    const clip = main.items[at], next = main.items[at + 1], job = jobs.get(clip.id), wanted = Boolean(next && plan.into.includes(next.id));
    const there = Boolean(next && (next.living || lands.has(next.id)) && (!jobs.has(next.id) || same(next)));
    const own = job ? made.has(clip.id) && same(clip) && (!job.clip.living?.fly || there) : same(clip);
    if (own && job) lands.add(clip.id);
    if (own && wanted && there) arrived.add(next.id);
  }
  const items = main.items.map((clip): Clip => {
    const job = jobs.get(clip.id);
    const own = job && lands.has(clip.id) ? { ...clip, ...NO_LOOKS, in: job.clip.in, out: job.clip.out, speed: job.clip.speed, ramp: null, reverse: false, transform: job.clip.transform, living: job.clip.living, media_id: made.get(clip.id)! } : clip;
    return arrived.has(clip.id) && own.transition_in ? { ...own, transition_in: null } : own;
  });
  const done = [...arrived];
  if (items.every((clip, at) => clip === main.items[at])) return { timeline, done };
  return { timeline: followMain(timeline, { ...timeline, layers: timeline.layers.map((layer) => (layer === main ? { ...main, items } : layer)) }, newId), done };
}
