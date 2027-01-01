/**
 * The simple editor's choices for pictures: another picture in the same place, how the camera moves through it, how it
 * arrives, its colour and how long it stays. Each writes only ordinary clip settings, so All tools shows and changes
 * the same things. In a song video no choice moves anything else in time. People cut out of a picture to stand in
 * front of the words are separate copies of it, and follow whatever is done to the picture (followMain).
 */
import type { LookName, TransitionKind } from './animation.ts';
import { shiftKeys } from './keyframes.ts';
import { livingChoice, livingSource, NO_LOOKS, removeLiving, extrasOf, weatherOf, withDay, withLight, withPeople, withWho, type LightId, type LivingChoice, type People } from './living.ts';
import { HANDLE } from './living-all.ts';
import { clipLength, type DayTurn, type LightHue, fillScale, findClip, fittedSize, mainLayer, markOwn, MAX_PHOTO_SECONDS, updateClip, type Clip, type LivingMove, type LivingWeather, type Place, type SourceFacts, type Timeline, type VideoLayer } from './model.ts';
import { isSongVideo, replaceClips, type ReplaceResult } from './songSafe.ts';

const round = (value: number) => Math.round(value * 1000) / 1000;
const NEAR = 0.05;
type Facts = (mediaId: number) => SourceFacts | undefined;
const INTRO = 'brand-intro';
export const isOnMain = (timeline: Timeline, id: string) => mainLayer(timeline).items.some((clip) => clip.id === id);
/** The pictures of the video, without the brand's own opening. */
export const allPictures = (timeline: Timeline) => mainLayer(timeline).items.filter((clip) => clip.id !== INTRO);

/** A long scene is several shots of one picture, one after another: these are the ones round `id`. */
export function shotsOf(timeline: Timeline, id: string): Clip[] {
  const items = mainLayer(timeline).items, at = items.findIndex((clip) => clip.id === id);
  if (at < 0) return [];
  const same = (clip: Clip | undefined) => clip && livingSource(clip) === livingSource(items[at]);
  let from = at, to = at;
  while (same(items[from - 1])) from -= 1;
  while (same(items[to + 1])) to += 1;
  return items.slice(from, to + 1);
}

/** Every person cut out of a changed picture, cut out of what that picture now is, for the same moments as before. */
export function followMain(before: Timeline, after: Timeline, newId: () => string): Timeline {
  const was = mainLayer(before).items, now = mainLayer(after).items;
  // One that only moved along with an edit before it took its people with it already.
  const content = (clip: Clip) => JSON.stringify({ ...clip, start: 0 });
  const kept = new Map(now.map((clip) => [clip.id, content(clip)]));
  const changed = was.filter((clip) => kept.get(clip.id) !== content(clip));
  const plain = (clip: Clip) => !clip.reverse && !clip.ramp;
  const parent = (cover: Clip) => cover.cutout === 'remove' && changed.find((clip) => clip.media_id === cover.media_id && cover.start >= clip.start - NEAR && cover.start + clipLength(cover) <= clip.start + clipLength(clip) + NEAR);
  if (!changed.length) return after;
  return { ...after, layers: after.layers.map((layer) => {
    if (layer.kind !== 'video' || layer === mainLayer(after)) return layer;
    const moved = layer.items.filter(parent).sort((a, b) => a.start - b.start);
    if (!moved.length) return layer;
    const spans: { from: number; to: number; cover: Clip }[] = [];
    for (const cover of moved) {
      const last = spans[spans.length - 1], to = cover.start + clipLength(cover);
      if (last && cover.start <= last.to + NEAR) last.to = Math.max(last.to, to); else spans.push({ from: cover.start, to, cover });
    }
    const ids = moved.map((cover) => cover.id);
    const made = spans.flatMap(({ from, to, cover }) => now.flatMap((clip): Clip[] => {
      const start = Math.max(from, clip.start), end = Math.min(to, clip.start + clipLength(clip));
      if (end - start < NEAR || !plain(clip)) return [];
      const begin = round(clip.in + (start - clip.start) * clip.speed);
      return [{ ...clip, id: ids.shift() ?? newId(), name: cover.name, start: round(start), in: begin, out: round(begin + (end - start) * clip.speed), transform: shiftKeys(clip.transform, clip.start - start),
        cutout: 'remove', cutout_pick: clip.media_id === cover.media_id ? cover.cutout_pick : null, depth_gap: cover.depth_gap, composite: cover.composite, bypass: cover.bypass,
        muted: true, clean_voice: false, enter: null, exit: null, transition_in: null, fade_in: 0, fade_out: 0 }];
    }));
    return { ...layer, items: [...layer.items.filter((item) => !moved.includes(item)), ...made].sort((a, b) => a.start - b.start) };
  }) };
}

// ---- Another picture -------------------------------------------------------

/** A picture this much too tall or wide for the frame is shown whole: filling the frame would cut heads off. */
const MOST_CUT = 1.6;
const fillOf = (source: SourceFacts | undefined, timeline: Timeline) => (source?.width && source.height ? fillScale({ width: source.width, height: source.height }, 0, timeline.format) : 1);
/** A picture taller than the frame keeps its top, where faces are, and loses its foot. */
function headsIn(source: SourceFacts, scale: number, timeline: Timeline): number {
  if (!source.width || !source.height) return 0.5;
  const tall = (fittedSize({ width: source.width, height: source.height }, 0, timeline.format).height * scale) / timeline.format.height;
  return Math.round((0.5 + Math.max(0, tall - 1) / 2) * 10000) / 10000;
}
const COLOURS = ['look', 'dreamy_glow', 'old_film', 'wheels', 'tone_grade'] as const;

/**
 * `source` instead of the picture, in every shot of it, each keeping its place, time, arrival and colour. `moves` are
 * the camera moves the old shots had: the caller makes them again from the new picture.
 */
export function changePicture(timeline: Timeline, id: string, source: SourceFacts, sources: Facts, newId: () => string): (ReplaceResult & { timeline: Timeline; moves: { clipId: string; choice: LivingChoice }[] }) | { problem: string } {
  const shots = shotsOf(timeline, id);
  if (!shots.length) return { problem: 'Tap a picture in the strip first.' };
  const picture = source.media_type === 'image';
  let next = timeline;
  const moves: { clipId: string; choice: LivingChoice }[] = [];
  // A video plays through all the shots; a picture is shown again in each of them.
  for (const group of picture ? shots.map((shot) => [shot]) : [shots]) {
    const first = group[0];
    const result = replaceClips(next, group.map((shot) => shot.id), source, first.id);
    if ('problem' in result) return result;
    const fill = fillOf(source, timeline), closer = Math.max(1, first.transform.scale / fillOf(sources(first.media_id), timeline));
    const colours = Object.fromEntries(COLOURS.filter((key) => first[key] != null).map((key) => [key, first[key]]));
    const made = findClip(result.timeline, first.id)!, scale = fill > MOST_CUT ? 1 : round(fill * (picture ? closer : 1));
    next = updateClip(result.timeline, first.id, { ...colours, muted: first.muted, volume: first.volume, transform: { ...made.transform, scale, y: headsIn(source, scale, timeline) },
      adjust: { ...made.adjust, brightness: first.adjust.brightness, contrast: first.adjust.contrast, saturation: first.adjust.saturation } });
    if (picture && first.living) moves.push({ clipId: first.id, choice: livingChoice(first) });
  }
  return { timeline: followMain(timeline, next, newId), moves };
}

// ---- How it moves ----------------------------------------------------------

export type Move = 'still' | 'closer' | 'back' | 'drift' | 'around' | 'lift';
export const MOVES: { id: Move; label: string; moves: LivingMove[] }[] = [
  { id: 'still', label: 'Still', moves: ['still'] }, { id: 'closer', label: 'Move closer', moves: ['push-in'] }, { id: 'back', label: 'Move back', moves: ['pull-out'] },
  { id: 'drift', label: 'Drift past', moves: ['drift-right', 'drift-left'] }, { id: 'around', label: 'Move around', moves: ['orbit-right', 'orbit-left'] }, { id: 'lift', label: 'Lift up', moves: ['rise'] },
];
/** Null: it moves in a way of its own (a zoom set in All tools), or it is a video, which moves by itself. */
export function moveOf(clip: Clip): Move | null {
  if (clip.living) return MOVES.find((item) => item.moves.includes(clip.living!.move))?.id ?? null;
  return Object.values(clip.transform.keyframes ?? {}).some((keys) => keys && keys.length > 1) ? null : 'still';
}
const CALM = 0.8;
/** Something moves in it besides the camera, so holding the camera still takes a made video too, not the plain photo. */
export const hasAir = (clip: Clip) => Boolean(clip.living && (clip.living.dust > 0 || clip.living.mist > 0 || Object.keys(extrasOf(clip.living)).length));
export const moveChoice = (clip: Clip, move: Move): LivingChoice => ({ ...(clip.living ? livingChoice(clip) : { strength: CALM, dust: 0, mist: 0 }), move: MOVES.find((item) => item.id === move)!.moves[0] });

// ---- Weather ---------------------------------------------------------------

export type WeatherId = Exclude<LivingWeather, 'none'> | 'mist';
export const WEATHERS: { id: WeatherId | 'none'; label: string }[] = [
  { id: 'none', label: 'Clear' }, { id: 'rain', label: 'Rain' }, { id: 'mist', label: 'Mist' }, { id: 'snow', label: 'Snow' }, { id: 'petals', label: 'Falling petals' }, { id: 'leaves', label: 'Falling leaves' }, { id: 'fireflies', label: 'Fireflies' }, { id: 'glitter', label: 'Glitter' },
];
export type HowMuch = 'little' | 'some' | 'lots';
export const AMOUNTS: Record<HowMuch, number> = { little: 0.3, some: 0.6, lots: 1 };
export function weatherIn(clip: Clip): { id: WeatherId | 'none'; much: HowMuch } {
  const link = clip.living, { weather, weather_amount } = weatherOf(link);
  const id = weather ? (weather as WeatherId) : link && link.mist > 0 ? 'mist' : 'none', amount = weather ? weather_amount! : link?.mist ?? 0;
  const much = (Object.keys(AMOUNTS) as HowMuch[]).reduce((best, key) => (Math.abs(AMOUNTS[key] - amount) < Math.abs(AMOUNTS[best] - amount) ? key : best), 'some');
  return { id, much };
}
/** The picture's camera and everything in it now, as a choice to add to. A zoom of its own gives way to a real camera move much like it. */
export const asItIs = (clip: Clip): LivingChoice => (clip.living ? livingChoice(clip) : { move: moveOf(clip) === null ? 'push-in' : 'still', strength: CALM, dust: 0, mist: 0 });
/** The people staying, blowing away or forming out of dust. Null: it only has to be put back as the plain photo. */
export function peopleChoice(clip: Clip, people: People, gold: boolean): LivingChoice | null {
  return orPhoto(withPeople(asItIs(clip), people, gold));
}
/** The dust or the light for these people only; nobody chosen: for all of them. */
export const whoChoice = (clip: Clip, who: Place[]): LivingChoice => withWho(asItIs(clip), who);
/** Light circling the people, or energy along their outline. Null as above. */
export const lightChoice = (clip: Clip, light: LightId, hue: LightHue): LivingChoice | null => orPhoto(withLight(asItIs(clip), light, hue));
/** Evening, night or morning in it. Null as above. */
export const dayChoice = (clip: Clip, day: DayTurn): LivingChoice | null => orPhoto(withDay(asItIs(clip), day));
/** How its people move by themselves. Null as above. */
export const actChoice = (choice: LivingChoice): LivingChoice | null => orPhoto(choice);
/** Null when nothing in it would move, so the plain photo does. */
const orPhoto = (choice: LivingChoice): LivingChoice | null => (choice.move === 'still' && !choice.dust && !choice.mist && !choice.weather && !choice.to_dust && !choice.energy && !choice.day && !choice.act && !choice.fly ? null : choice);
/** What to make for this picture to have the weather, its camera as it is: one that stands still goes on standing still.
 *  Null: it only has to be put back as the plain photo. */
export function weatherChoice(clip: Clip, id: WeatherId | 'none', much: HowMuch): LivingChoice | null {
  const { weather: _w, weather_amount: _a, ...clear } = asItIs(clip);
  if (id === 'none') return orPhoto({ ...clear, mist: 0 });
  return id === 'mist' ? { ...clear, mist: AMOUNTS[much] } : { ...clear, mist: 0, weather: id, weather_amount: AMOUNTS[much] };
}
/** The weather for `ids`: those only to be put back are, in the timeline; the rest are to be made. Any that have it already are left. */
export function setWeather(timeline: Timeline, ids: string[], id: WeatherId | 'none', much: HowMuch, newId: () => string): { timeline: Timeline; moves: { clipId: string; picture: number; choice: LivingChoice }[] } {
  let next = timeline;
  const moves: { clipId: string; picture: number; choice: LivingChoice }[] = [];
  for (const clip of ids.map((each) => findClip(timeline, each)!)) {
    const now = weatherIn(clip);
    if (now.id === id && (id === 'none' || now.much === much)) continue;
    const choice = weatherChoice(clip, id, much);
    if (choice) moves.push({ clipId: clip.id, picture: livingSource(clip), choice }); else next = stopMoving(next, clip.id, newId);
  }
  return { timeline: next, moves };
}
/** Pictures weather can be laid in: whole ones, long enough to be made, not videos. */
export const weatherPictures = (timeline: Timeline, isPicture: (mediaId: number) => boolean) => mainLayer(timeline).items.filter((clip) => clip.id !== INTRO && (clip.living || isPicture(clip.media_id))
  && clip.enabled !== false && !clip.popout && clip.freeze == null && !clip.freeze3d && !clip.cutout && clipLength(clip) >= 1);

/** How long a video to ask for: a little more at each end, so transitions have frames to use. */
export const movingSeconds = (clip: Clip) => Math.round(Math.min(60, clipLength(clip) + HANDLE * 2) * 100) / 100;

/** The still framing without any zoom of its own: the camera's move takes its place. */
export function resting(clip: Clip): Clip['transform'] {
  const { x: _x, y: _y, scale: _s, rotation: _r, ...rest } = clip.transform.keyframes ?? {};
  return { ...clip.transform, keyframes: Object.keys(rest).length ? rest : undefined };
}
export function stopMoving(timeline: Timeline, id: string, newId: () => string): Timeline {
  const clip = findClip(timeline, id);
  if (!clip) return timeline;
  const still = clip.living ? removeLiving(timeline, id) : timeline;
  return followMain(timeline, updateClip(still, id, { transform: resting(findClip(still, id)!) }), newId);
}

/** The middle of a made camera move, over `length` seconds; more slowly when the video is shorter than that. */
export function centred(length: number, made: number): Pick<Clip, 'in' | 'out' | 'speed'> {
  const speed = length > made ? Math.floor((made / length) * 10000) / 10000 : 1;
  const start = Math.max(0, round((made - length * speed) / 2));
  return { in: start, out: round(start + length * speed), speed };
}
/** The made video in the picture's place, for as long as the picture now lasts. Nothing changes if it has gone or shows another picture. */
export function startMoving(timeline: Timeline, id: string, picture: number, made: { id: number; seconds: number }, choice: LivingChoice, newId: () => string): Timeline {
  const clip = findClip(timeline, id);
  if (!clip || livingSource(clip) !== picture) return timeline;
  return followMain(timeline, updateClip(timeline, id, { ...NO_LOOKS, ...centred(clipLength(clip), made.seconds), media_id: made.id, ramp: null, reverse: false, transform: resting(clip), living: { original_media_id: picture, ...choice } }), newId);
}

// ---- How it arrives --------------------------------------------------------

export type Arrival = 'straight' | 'melt' | 'blur' | 'black' | 'light' | 'glass' | 'portal' | 'dream';
export const ARRIVALS: { id: Arrival; label: string; kind: TransitionKind | null; seconds: number }[] = [
  { id: 'straight', label: 'Straight', kind: null, seconds: 0 }, { id: 'melt', label: 'Melt', kind: 'crossfade', seconds: 0.8 }, { id: 'blur', label: 'Soft blur', kind: 'cross-blur', seconds: 0.7 },
  { id: 'black', label: 'Through black', kind: 'dip', seconds: 1 }, { id: 'light', label: 'Sweep of light', kind: 'light-wipe', seconds: 0.8 },
  { id: 'glass', label: 'Breaking glass', kind: 'shatter', seconds: 1.4 }, { id: 'portal', label: 'Ring of fire', kind: 'portal', seconds: 1.8 }, { id: 'dream', label: 'Dream wave', kind: 'dream', seconds: 2 },
];
export const arrivalOf = (clip: Clip): Arrival | null => ARRIVALS.find((item) => item.kind === (clip.transition_in?.kind ?? null))?.id ?? null;
/** The first picture starts the video: nothing goes before it to arrive from. */
export const arrives = (timeline: Timeline, id: string) => mainLayer(timeline).items.findIndex((clip) => clip.id === id) > 0;
export function setArrival(timeline: Timeline, ids: string[], arrival: Arrival): Timeline {
  const { kind, seconds } = ARRIVALS.find((item) => item.id === arrival)!;
  return ids.filter((id) => arrives(timeline, id)).reduce((next, id) => updateClip(next, id, { transition_in: kind ? { kind, duration: seconds } : null }), timeline);
}
/** The pictures "all" means here: not the one that opens the film after the brand's own intro, which has its own way in. */
export const arrivingPictures = (timeline: Timeline) => mainLayer(timeline).items.filter((clip, index, items) => index > 0 && clip.id !== INTRO && items[index - 1].id !== INTRO);

// ---- Colour ----------------------------------------------------------------

export const COLOUR_LOOKS: { id: LookName; label: string }[] = [
  { id: 'none', label: 'As it is' }, { id: 'warm', label: 'Warm' }, { id: 'cool', label: 'Cool' }, { id: 'vivid', label: 'Bright' }, { id: 'film', label: 'Like film' }, { id: 'mono', label: 'Black and white' },
];
export const colourOf = (clip: Clip): LookName => clip.look ?? 'none';
export function setColour(timeline: Timeline, ids: string[], look: LookName, newId: () => string): Timeline {
  return followMain(timeline, ids.reduce((next, id) => markOwn(updateClip(next, id, { look }), id, { look }), timeline), newId);
}

// ---- How long it stays -----------------------------------------------------

const SHORTEST = 1, CALMEST = 0.5;  // Seconds; and a made camera move never plays slower than half its speed.
type End = 'start' | 'end';
function longest(clip: Clip, end: End, source: SourceFacts | undefined): number {
  if (clip.ramp) return clipLength(clip);
  if (source?.media_type === 'image' || clip.freeze != null) return MAX_PHOTO_SECONDS;
  const all = source?.duration ?? clip.out;
  if (clip.living) return all / CALMEST;
  return clipLength(clip) + ((end === 'end') !== Boolean(clip.reverse) ? all - clip.out : clip.in) / clip.speed;
}
function lasting(clip: Clip, length: number, end: End, source: SourceFacts | undefined): Clip {
  const by = length - clipLength(clip), transform = end === 'start' ? shiftKeys(clip.transform, by) : clip.transform;
  if (clip.living) return { ...clip, ...centred(length, source?.duration ?? clip.out), transform };
  if (source?.media_type === 'image' || clip.freeze != null) return { ...clip, out: round(clip.in + length * clip.speed), transform };
  return (end === 'end') !== Boolean(clip.reverse) ? { ...clip, out: round(clip.out + by * clip.speed), transform } : { ...clip, in: round(Math.max(0, clip.in - by * clip.speed)), transform };
}
/** In a song video the picture beside it gives or takes the time: the next one, or for the last picture the one before. */
function partnerOf(timeline: Timeline, id: string): { clip: Clip; after: boolean } | null {
  const items = mainLayer(timeline).items, at = items.findIndex((clip) => clip.id === id), next = items[at + 1], before = items[at - 1];
  return next ? { clip: next, after: true } : before && before.id !== INTRO ? { clip: before, after: false } : null;
}
export type Stay = { now: number; min: number; max: number; /** The picture beside it makes up the time. */ shared: boolean };
export function stayOf(timeline: Timeline, id: string, sources: Facts): Stay | null {
  const clip = mainLayer(timeline).items.find((item) => item.id === id);
  if (!clip || clip.ramp) return null;
  const now = clipLength(clip), mostOf = (item: Clip, end: End) => Math.max(clipLength(item), longest(item, end, sources(item.media_id)));
  if (!isSongVideo(timeline)) return { now, min: Math.min(now, SHORTEST), max: Math.min(30, mostOf(clip, 'end')), shared: false };
  const partner = partnerOf(timeline, id);
  if (!partner || partner.clip.ramp) return null;
  const other = clipLength(partner.clip);
  const more = Math.min(Math.max(0, other - SHORTEST), mostOf(clip, partner.after ? 'end' : 'start') - now);
  const less = Math.min(Math.max(0, now - SHORTEST), mostOf(partner.clip, partner.after ? 'start' : 'end') - other);
  // Rounded inwards, so the ends of the slider are always possible.
  const min = Math.ceil((now - less) * 10 - 1e-6) / 10, max = Math.floor((now + more) * 10 + 1e-6) / 10;
  return max - min < 0.2 ? null : { now, min: Math.min(min, now), max: Math.max(max, now), shared: true };
}
export function setStay(timeline: Timeline, id: string, seconds: number, sources: Facts, newId: () => string): Timeline {
  const stay = stayOf(timeline, id, sources), main = mainLayer(timeline);
  if (!stay) return timeline;
  // On whole frames, or the two pictures' lengths would no longer add up to the same.
  const fps = timeline.format.fps, clip = main.items.find((item) => item.id === id)!;
  const wanted = Math.min(stay.max, Math.max(stay.min, seconds)), by = Math.round((wanted - stay.now) * fps) / fps;
  if (!by) return timeline;
  if (!stay.shared) return followMain(timeline, updateClip(timeline, id, lasting(clip, stay.now + by, 'end', sources(clip.media_id))), newId);
  const partner = partnerOf(timeline, id)!, pair = clipLength(clip) + clipLength(partner.clip), from = Math.min(clip.start, partner.clip.start);
  const own = lasting(clip, stay.now + by, partner.after ? 'end' : 'start', sources(clip.media_id));
  // Speeds round, so the neighbour takes exactly what is left: the pair's length never changes.
  const other = lasting(partner.clip, round(pair - clipLength(own)), partner.after ? 'start' : 'end', sources(partner.clip.media_id));
  const [left, right] = partner.after ? [own, other] : [other, own];
  const placed = new Map([[left.id, { ...left, start: from }], [right.id, { ...right, start: round(from + clipLength(left)) }]]);
  const next: Timeline = { ...timeline, layers: timeline.layers.map((layer) => (layer === main ? { ...main, items: main.items.map((item) => placed.get(item.id) ?? item) } as VideoLayer : layer)) };
  return followMain(timeline, next, newId);
}
