/**
 * Movie magic on a video: weather in its depth, light round somebody, people turned to dust, time that stands still round them. The same choices a living
 * picture has, kept as one look on the clip (stack.ts), so it stacks with the others and comes off again.
 */
import { lightOf, livingSource, type LightId, type People } from './living.ts';
import { clipLength, mainLayer, type Clip, type Going, type LightHue, type Magic, type Timeline, type Who } from './model.ts';
import type { HowMuch, WeatherId } from './simple-pictures.ts';
import { AMOUNTS } from './simple-pictures.ts';
import { cannotLook, looksOf, originalPart, withLook, withoutLook, type Look } from './stack.ts';

export const NO_MAGIC: Magic = { weather: 'none', amount: AMOUNTS.some, energy: 'none', to_dust: 'none' };
export const MAGIC_SECONDS: [number, number] = [0.5, 60];  // video_magic_service.SECONDS.
export const isPlain = (magic: Magic) => magic.weather === 'none' && magic.energy === 'none' && magic.to_dust === 'none' && !magic.freeze;
export function magicOf(clip: Clip): Magic {
  const found = looksOf(clip).find((look) => look.kind === 'magic');
  return found?.kind === 'magic' ? { weather: found.weather, amount: found.amount, energy: found.energy, to_dust: found.to_dust, ...(found.who ? { who: found.who } : {}), ...(found.place ? { place: found.place } : {}), ...(found.freeze ? { freeze: found.freeze } : {}) } : NO_MAGIC;
}
/** The clip's looks with this magic among them, or without any. */
export const magicLooks = (clip: Clip, magic: Magic): Look[] => (isPlain(magic) ? withoutLook(looksOf(clip), 'magic') : withLook(looksOf(clip), { kind: 'magic', ...magic }));

/** Mist is the Atmosphere look's; the rest fall in the video's depth. */
export type VideoWeather = Exclude<WeatherId, 'mist'> | 'none';
export const withWeather = (magic: Magic, weather: VideoWeather, much: HowMuch): Magic => ({ ...magic, weather, amount: AMOUNTS[much] });
export const withLightRound = (magic: Magic, light: LightId, hue: LightHue): Magic => ({ ...magic, energy: light === 'none' ? 'none' : `${light}-${hue}` });
/** How they go, or come: as dust, as gold dust, or through a ring of sparks. */
export type How = 'dust' | 'gold' | 'ring';
export const VIDEO_PEOPLE: { id: People; label: string }[] = [{ id: 'stay', label: 'Stay' }, { id: 'away', label: 'Vanish' }, { id: 'form', label: 'Appear' }];
export const HOWS: { id: How; label: string }[] = [{ id: 'dust', label: 'Dust' }, { id: 'gold', label: 'Gold dust' }, { id: 'ring', label: 'Teleport' }];
export const goingOf = ({ to_dust }: Magic): { people: People; how: How } => { const [people, how] = to_dust.split('-'); return { people: people === 'none' ? 'stay' : people as People, how: (how ?? 'dust') as How }; };
/** What shows through the ring is found again each time it is chosen (`ringed`). Whoever goes on moving while time stands still does not vanish too. */
export const withGoing = ({ place: _, freeze, ...magic }: Magic, people: People, how: How): Magic => ({ ...magic, to_dust: (people === 'stay' ? 'none' : how === 'dust' ? people : `${people}-${how}`) as Going, ...(freeze && people === 'stay' ? { freeze } : {}) });

/** Time stands still round somebody who goes on moving. The numbers are time_stop.py's. */
export const STOP = { stopping: 0.7, back: 0.8, room: 1, least: 1.5, end: 0.15 };
export type Stands = 'moment' | 'longer' | 'end';
export const STANDS: { id: Stands; label: string }[] = [{ id: 'moment', label: 'A moment' }, { id: 'longer', label: 'Longer' }, { id: 'end', label: 'To the end' }];
const HOLDS: Record<Stands, number> = { moment: 1.5, longer: 3, end: 20 };
export const standsFor = ({ freeze }: Magic): Stands | null => (freeze ? (Object.keys(HOLDS) as Stands[]).reduce((best, key) => (Math.abs(HOLDS[key] - freeze[1]) < Math.abs(HOLDS[best] - freeze[1]) ? key : best), 'moment') : null);
/** Stops time at this moment of the source for so long, or lets it run (null). */
export function withFreeze({ freeze: _, ...magic }: Magic, at: number, stands: Stands | null): Magic {
  if (!stands) return magic;
  const { place: __, ...still } = magic;
  return { ...still, to_dust: 'none', freeze: [Math.round(at * 100) / 100, HOLDS[stands]] };
}
/** Which moment of the source a moment on the timeline is, kept where time can stop in it; about a third in when that is outside the clip. */
export function stopAt(clip: Clip, time: number): number {
  const part = originalPart(clip), made = part.media !== clip.media_id, own = clip.in + (time - clip.start) * clip.speed;
  const there = time < clip.start || time > clip.start + clipLength(clip) ? part.start + (part.end - part.start) * 0.3 : made ? part.start + own / (clip.slowmo?.factor ?? 1) : own;
  return Math.round(Math.max(part.start, Math.min(part.end - STOP.room, there)) * 100) / 100;
}
/** When time slows down, stands and runs again, in seconds into a part this long; `runs` null: it stands to the end. */
export function stopTimes(at: number, holds: number, seconds: number): { from: number; stands: number; runs: number | null } {
  const about = Math.max(0, Math.min(at, seconds - STOP.room)), half = Math.min(STOP.stopping / 2, about), runs = about + half + holds;
  return { from: about - half, stands: about + half, runs: runs + STOP.back > seconds - STOP.end ? null : runs };
}
/** Whether the part is long enough for time to stand still in it. */
export const canStop = (clip: Clip) => { const { start, end } = originalPart(clip); return end - start >= STOP.least; };
export const RING_LEAST = 1.5;  // teleport.py LEAST.
export const isRing = (magic: Pick<Magic, 'to_dust'>) => magic.to_dust.endsWith('ring');
/** The clip straight after this one on the main track, or straight before it. */
export function beside(timeline: Timeline, clip: Clip, after: boolean): Clip | null {
  const row = mainLayer(timeline).items.filter((each) => each.enabled !== false), at = row.findIndex((each) => each.id === clip.id), other = at < 0 ? undefined : row[at + (after ? 1 : -1)];
  return other && Math.abs(after ? other.start - clip.start - clipLength(clip) : clip.start - other.start - clipLength(other)) < 0.5 ? other : null;
}
/** What is seen through the ring: where the next scene begins, when it takes them, and where the one before ended, when it brings
 *  them. Nothing beside a title or an intro: then there is only light in it. */
export function otherPlace(timeline: Timeline, clip: Clip, takes: boolean): [number, number] | null {
  const other = beside(timeline, clip, takes);
  if (!other || other.id === 'brand-intro' || other.gallery || other.title_sequence) return null;
  if (other.living) return [livingSource(other), 0];
  const part = originalPart(other), made = part.media !== other.media_id, slower = other.slowmo?.factor ?? 1;
  const at = (own: number) => (made ? part.start + own / slower : own);
  return [part.media, Math.max(0, Math.round((takes ? at(other.in) : at(other.out) - 0.15) * 100) / 100)];
}
/** The same magic with what its ring shows as the scenes lie now; always in one order, so the same choice is the same video. */
export function asPlaced(timeline: Timeline, clip: Clip, { weather, amount, energy, to_dust, who, freeze }: Magic): Magic {
  const place = to_dust.endsWith('ring') ? otherPlace(timeline, clip, to_dust === 'away-ring') : null;
  return { weather, amount, energy, to_dust, ...(who?.length ? { who } : {}), ...(place ? { place } : {}), ...(freeze ? { freeze } : {}) };
}
/** Looks whose ring knows what is behind it. */
export const ringed = (timeline: Timeline, clip: Clip, looks: Look[]): Look[] => looks.map((look) => (look.kind === 'magic' && isRing(look) && !look.place ? { kind: 'magic', ...asPlaced(timeline, clip, look) } : look));
/** Whether the scene beside it is another one than its ring shows. A little trimming is no other scene. */
export function staleRing(timeline: Timeline, clip: Clip): boolean {
  const magic = magicOf(clip);
  if (!isRing(magic)) return false;
  const now = asPlaced(timeline, clip, magic).place;
  return now?.[0] !== magic.place?.[0] || Math.abs((now?.[1] ?? 0) - (magic.place?.[1] ?? 0)) > 1;
}
/** The filmed video right after this one, for whoever a ring took to come out in. */
export function comesOutIn(timeline: Timeline, clip: Clip, isVideo: (mediaId: number) => boolean): Clip | null {
  const next = beside(timeline, clip, true);
  return next && magicVideos(timeline, isVideo).some((each) => each.id === next.id) && originalPart(next).end - originalPart(next).start >= RING_LEAST ? next : null;
}
/** For these people alone, or for the largest group again. */
export const withWho = ({ who: _, ...magic }: Magic, who: Who | null): Magic => (who?.length ? { ...magic, who: [...who].sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]) } : magic);
/** Whether it matters whom it is for: weather falls on everyone. */
export const forSomebody = (magic: Magic) => magic.energy !== 'none' || magic.to_dust !== 'none' || Boolean(magic.freeze);
export type Person = { id: number; at: number; x: number; y: number };
export const placeOn = ({ at, x, y }: Person): Who[number] => [at, x, y];
export const isChosen = (who: Who | null | undefined, person: Person) => Boolean(who?.some(([at, x, y]) => at === person.at && x === person.x && y === person.y));
/** The choice with this person in it, or out of it; with nobody left it is for the largest group again. Places that are on
 *  nobody known (an agent's, or from before they were looked for again) go when somebody is tapped. */
export function toggled(who: Who | null | undefined, person: Person, people: Person[]): Who | null {
  const known = people.filter((each) => isChosen(who, each) !== (each.id === person.id));
  return known.length ? known.map(placeOn) : null;
}
export const howMuch = (magic: Magic): HowMuch => (Object.keys(AMOUNTS) as HowMuch[]).reduce((best, key) => (Math.abs(AMOUNTS[key] - magic.amount) < Math.abs(AMOUNTS[best] - magic.amount) ? key : best), 'some');
export const lightRound = (magic: Pick<Magic, 'energy'>) => lightOf({ energy: magic.energy });

/** What stops a video from having it, in plain words. */
export function noMagic(clip: Clip): string | null {
  const { start, end } = originalPart(clip);
  if (end - start < MAGIC_SECONDS[0]) return 'This video is too short for it.';
  if (end - start > MAGIC_SECONDS[1]) return 'This video is longer than a minute. Cut it into shorter pieces first.';
  return cannotLook(clip, 'magic');
}
/** The videos on the strip weather can be laid in: filmed ones, not the photos, whose weather is in their living picture. */
export const magicVideos = (timeline: Timeline, isVideo: (mediaId: number) => boolean) => mainLayer(timeline).items.filter((clip) => !clip.living && !clip.gallery && !clip.title_sequence && !clip.popout && !clip.cutout
  && clip.id !== 'brand-intro' && clip.enabled !== false && clipLength(clip) >= 1 && isVideo(originalPart(clip).media) && !noMagic(clip));
