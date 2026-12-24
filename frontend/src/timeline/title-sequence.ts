/**
 * Movie title sequence: the camera flies through dust and light past the makers' names, solid 3D letters standing in the
 * air, to the song's name, and on through that into the first scene. It is a video made on this Mac
 * (title_sequence_service.py) and laid over the opening, on a credits layer of its own: nothing else in the video moves,
 * and it takes the place of the still opening credits. The lengths here are the service's own.
 */
import { clean, creditTimes, introEnd, above, insert, openingPicture, removeCredits, roomForPictures, type CreditDetails } from './film-credits.ts';
import { clipLength, DEFAULT_ADJUST, type Clip, type SequenceLink, type Timeline } from './model.ts';

export type SequenceStyle = SequenceLink['style'];
export const SEQUENCE_STYLES: { id: SequenceStyle; label: string }[] = [{ id: 'gold', label: 'Gold' }, { id: 'moon', label: 'Moonlight' }, { id: 'ember', label: 'Embers' }];
export const SEQUENCE_ID = 'credit-open-sequence';
const START = 0.5, NAME = 2.3, LEAST_NAME = 1.7, TITLE = 3.4, SHORTEST = 5, LONGEST = 20, MOST_NAMES = 6, SPARE = 4;
const HANDOVER = 0.1;  // Seconds it takes to give way to the scene it is showing by then.

export type SequencePlan = SequenceLink & { start: number; length: number; /** Names there was no time for. */ left: number };
export type NoSequence = 'title' | 'time' | 'layers';

export const sequenceOf = (timeline: Timeline): Clip | undefined => timeline.layers.flatMap((layer) => (layer.kind === 'video' ? layer.items : [])).find((clip) => clip.title_sequence);

/** When it plays and which names it has, or why there can't be one. Any opening credits there now give way to it. */
export function planSequence(timeline: Timeline, details: CreditDetails, style: SequenceStyle): SequencePlan | NoSequence {
  const { title, roles } = clean(details), bare = removeCredits(timeline, /^credit-open/), { opening } = creditTimes(bare);
  if (!title) return 'title';
  if (roomForPictures(bare) < 1) return 'layers';
  if (!opening) return 'time';
  // Straight out of the record label's intro, unless other words come first.
  const intro = introEnd(bare), start = opening[0] - intro < 0.61 ? intro : opening[0], picture = openingPicture(bare);
  const longest = Math.min(LONGEST, opening[1] - start), names = Math.max(0, Math.min(roles.length, MOST_NAMES, Math.floor((longest - START - TITLE) / LEAST_NAME + 1e-6)));
  const wanted = Math.max(SHORTEST, START + NAME * names + TITLE);
  // A lyric video's own opening picture was only there for the credits: come out into the song's first scene when it is near.
  const own = picture?.id === 'credit-opening-bg' ? picture.start + clipLength(picture) - start : 0;
  const { fps } = timeline.format, length = Math.floor(Math.min(longest, own >= wanted - 0.6 && own <= wanted + SPARE ? own : wanted) * fps + 1e-6) / fps;
  if (length < SHORTEST - 1e-6) return 'time';
  return { title: title.slice(0, 80), style, start, length, left: roles.length - names, roles: roles.slice(0, names).map(({ label, name }) => ({ label: label.slice(0, 40), name: name.replace(/\n/g, ', ').slice(0, 80) })) };
}

/** The made video laid over the opening, in the place of the opening credits. */
export function laySequence(timeline: Timeline, plan: SequencePlan, mediaId: number): Timeline {
  const bare = removeCredits(timeline, /^credit-open/), { title, roles, style, start, length } = plan;
  const clip = { id: SEQUENCE_ID, name: 'Title sequence', media_id: mediaId, start: Math.round(start * 1000) / 1000, in: 0, out: Math.round(length * 1000) / 1000, speed: 1, volume: 0, muted: true, enabled: true, fade_in: 0, fade_out: 0,
    adjust: { ...DEFAULT_ADJUST }, exit: { preset: 'fade', duration: HANDOVER }, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, title_sequence: { title, roles, style } } as Clip;
  return insert(bare, above(bare.layers), { id: 'credits-sequence', kind: 'video', name: 'Title sequence', items: [clip] });
}
