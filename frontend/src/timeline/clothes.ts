/**
 * Clothes in another colour (dye_service.py): which pictures of the video can be changed along with this one, and the
 * new pictures in the place of the old. Only the picture changes: every place, time, move, arrival and cut-out stays.
 * A living picture is a video made from its photo, so each one is made again from the new photo before anything lands.
 */
import { extrasOf, livingSource, type LivingChoice } from './living.ts';
import { mainLayer, type Clip, type LivingLink, type SourceFacts, type Timeline } from './model.ts';

export type DyeTap = { x: number; y: number; /** false: this is not part of it. */ keep: boolean };
export type HowMuch = 'little' | 'some' | 'lots';
export type DyePart = { taps: DyeTap[]; colour: string; /** All over the person, not only the piece that was tapped. */ everywhere: boolean; much: HowMuch };
export const MOST_PARTS = 6, MOST_TAPS = 12, MOST_PICTURES = 200;
export const DYES = ['#8e1b32', '#c8385f', '#f2bccb', '#e07a2c', '#e5b13a', '#3f7d4e', '#1f7a80', '#2f4f9a', '#6a3f8f', '#b48a60', '#f1e8d6', '#2c2a33'];
const NEAR = 0.025;

export const newPart = (colour = DYES[0]): DyePart => ({ taps: [], colour, everywhere: false, much: 'some' });
/** A tap on the picture: on a mark it takes that away, anywhere else it adds one. */
export function tappedOn(part: DyePart, x: number, y: number, keep: boolean): DyePart {
  const at = part.taps.findIndex((tap) => Math.hypot(tap.x - x, tap.y - y) < NEAR);
  if (at >= 0) return { ...part, taps: part.taps.filter((_, index) => index !== at) };
  const round = (value: number) => Math.round(Math.min(1, Math.max(0, value)) * 10000) / 10000;
  return part.taps.length >= MOST_TAPS ? part : { ...part, taps: [...part.taps, { x: round(x), y: round(y), keep }] };
}
/** The parts that say something: each with at least one place that belongs to it. */
export const readyParts = (parts: DyePart[]) => parts.filter((part) => part.taps.some((tap) => tap.keep));

export type OtherPicture = { id: number; start: number; /** It is first seen after the picture being changed. */ after: boolean };
/** The video's other photos, once each, in the order they show. */
export function otherPictures(timeline: Timeline, clip: Clip, isPicture: (id: number) => boolean): OtherPicture[] {
  const mine = livingSource(clip), seen = new Map<number, OtherPicture>();
  for (const item of mainLayer(timeline).items) {
    const id = livingSource(item);
    if (id !== mine && !seen.has(id) && isPicture(id)) seen.set(id, { id, start: item.start, after: item.start > clip.start });
  }
  return [...seen.values()].slice(0, MOST_PICTURES);
}

type Pictures = ReadonlyMap<number, number>;  // {the photo it was: the new one}
/** The same move through the new photos; a flight goes on into the new one too. */
function renewed(link: LivingLink, pictures: Pictures): LivingLink {
  const to = (id: number) => pictures.get(id) ?? id;
  return { ...link, original_media_id: to(link.original_media_id), ...(link.fly ? { fly: { ...link.fly, next: { ...link.fly.next, original_media_id: to(link.fly.next.original_media_id) } } } : {}) };
}
const concerns = (clip: Clip, pictures: Pictures) => Boolean(clip.living && (pictures.has(clip.living.original_media_id) || (clip.living.fly && pictures.has(clip.living.fly.next.original_media_id))));
const videoClips = (timeline: Timeline) => timeline.layers.flatMap((layer) => (layer.kind === 'video' ? layer.items : []));

export type Remake = { /** The made video it takes the place of. */ video: number; picture: number; seconds: number; choice: LivingChoice & { fly?: LivingLink['fly'] } };
/** The living pictures to make again, each once however many clips show it, exactly as long as they were. */
export function toRemake(timeline: Timeline, pictures: Pictures, facts: (id: number) => SourceFacts | undefined): Remake[] {
  const jobs = new Map<number, Remake>();
  for (const clip of videoClips(timeline)) {
    if (!clip.living || jobs.has(clip.media_id) || !concerns(clip, pictures)) continue;
    const link = renewed(clip.living, pictures);
    jobs.set(clip.media_id, { video: clip.media_id, picture: link.original_media_id, seconds: facts(clip.media_id)?.duration ?? clip.out, choice: { move: link.move, strength: link.strength, dust: link.dust, mist: link.mist, ...extrasOf(link), ...(link.fly ? { fly: link.fly } : {}) } });
  }
  return [...jobs.values()];
}

/** The new pictures, and the `videos` made again from them, in the place of the old. What has no new video yet stays as it is, people in front of words included. */
export function recolour(timeline: Timeline, pictures: Pictures, videos: ReadonlyMap<number, number>): { timeline: Timeline; changed: number } {
  let changed = 0;
  const layers = timeline.layers.map((layer) => {
    if (layer.kind !== 'video') return layer;
    let here = 0;
    const items = layer.items.map((clip): Clip => {
      const media_id = (clip.living || !pictures.has(clip.media_id) ? videos.get(clip.media_id) : pictures.get(clip.media_id)) ?? clip.media_id;
      if (media_id === clip.media_id) return clip;
      here += 1;
      return { ...clip, media_id, ...(clip.living ? { living: renewed(clip.living, pictures) } : {}) };
    });
    changed += here;
    return here ? { ...layer, items } : layer;
  });
  return { timeline: changed ? { ...timeline, layers } : timeline, changed };
}
