/**
 * Movie magic on a video: weather in its depth, light round somebody, people turned to dust. The same choices a living
 * picture has, kept as one look on the clip (stack.ts), so it stacks with the others and comes off again.
 */
import { lightOf, peopleOf, type LightId, type People } from './living.ts';
import { clipLength, mainLayer, type Clip, type LightHue, type Magic, type Timeline, type ToDust } from './model.ts';
import type { HowMuch, WeatherId } from './simple-pictures.ts';
import { AMOUNTS } from './simple-pictures.ts';
import { cannotLook, looksOf, originalPart, withLook, withoutLook, type Look } from './stack.ts';

export const NO_MAGIC: Magic = { weather: 'none', amount: AMOUNTS.some, energy: 'none', to_dust: 'none' };
export const MAGIC_SECONDS: [number, number] = [0.5, 60];  // video_magic_service.SECONDS.
export const isPlain = (magic: Magic) => magic.weather === 'none' && magic.energy === 'none' && magic.to_dust === 'none';
export function magicOf(clip: Clip): Magic {
  const found = looksOf(clip).find((look) => look.kind === 'magic');
  return found?.kind === 'magic' ? { weather: found.weather, amount: found.amount, energy: found.energy, to_dust: found.to_dust } : NO_MAGIC;
}
/** The clip's looks with this magic among them, or without any. */
export const magicLooks = (clip: Clip, magic: Magic): Look[] => (isPlain(magic) ? withoutLook(looksOf(clip), 'magic') : withLook(looksOf(clip), { kind: 'magic', ...magic }));

/** Mist is the Atmosphere look's; the rest fall in the video's depth. */
export type VideoWeather = Exclude<WeatherId, 'mist'> | 'none';
export const withWeather = (magic: Magic, weather: VideoWeather, much: HowMuch): Magic => ({ ...magic, weather, amount: AMOUNTS[much] });
export const withLightRound = (magic: Magic, light: LightId, hue: LightHue): Magic => ({ ...magic, energy: light === 'none' ? 'none' : `${light}-${hue}` });
export const withDust = (magic: Magic, people: People, gold: boolean): Magic => ({ ...magic, to_dust: (people === 'stay' ? 'none' : gold ? `${people}-gold` : people) as ToDust });
export const howMuch = (magic: Magic): HowMuch => (Object.keys(AMOUNTS) as HowMuch[]).reduce((best, key) => (Math.abs(AMOUNTS[key] - magic.amount) < Math.abs(AMOUNTS[best] - magic.amount) ? key : best), 'some');
export const lightRound = (magic: Magic) => lightOf(magic);
export const dustOf = (magic: Magic) => peopleOf(magic);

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
