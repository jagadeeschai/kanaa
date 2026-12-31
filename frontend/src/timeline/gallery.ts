/**
 * Memory gallery: photos hang in the night air over still water, among lanterns, and a camera flies from one to the next.
 * Storybook: they are on the pages of a book that turns by itself. The style says which of the two it is.
 * Scenes in the letters: they hang on one great wall that a camera whips over, until they are seen only in the letters of a title.
 * It is a video made on this Mac (memory_gallery_service.py, storybook_service.py, letter_film_service.py) and an ordinary clip on the main track. In a video with a
 * song it takes the place of the pictures that were there, so no lyric ever moves; elsewhere it goes in between them.
 * The lengths and times here are the services' own.
 */
import { insertIndex } from './drop.ts';
import { livingSource } from './living.ts';
import { pictureEnd } from './loop.ts';
import { clipLength, emptyTimeline, findClip, insertClip, mainLayer, newClip, splitClip, updateClip, type Clip, type GalleryLink, type Timeline } from './model.ts';
import { isSongVideo } from './songSafe.ts';

export const FEWEST = 3, MOST = 20, MOST_LETTERS = 40;
const OPENING = 2.2, OPENING_WORDS = 3.8, LEAST_EACH = 2.2, MOST_EACH = 6;
const BOOK_OPENING = 3.2, BOOK_WORDS = 4.4, BOOK_CLOSING = 5.2, TURNS = 1.55, RUNS = 1.5, SHUTS = 1.35, LOOKS = 0.62, LETTERS_ENDING = 7.8, RUNS_FOR = 2.4, LEAST_RUN = 3, MOST_RUN = 14, TITLE_STAYS = 2.3, DRAWS_BACK = 2.6;
export const CAPTION = 40;
const NEAR = 0.5;  // Seconds from a change of picture that count as at it, so no sliver of a picture is left.
export type GalleryStyle = GalleryLink['style'];
export type GalleryPlace = 'start' | 'here' | 'end';
export const GALLERY_STYLES: { id: GalleryStyle; label: string }[] = [{ id: 'lamps', label: 'Lamps' }, { id: 'moon', label: 'Moonlight' }, { id: 'rose', label: 'Rose' }];
export const BOOK_STYLES: { id: GalleryStyle; label: string }[] = [{ id: 'classic', label: 'Classic' }, { id: 'wedding', label: 'Wedding' }, { id: 'playful', label: 'Playful' }];
export const LETTER_STYLES: { id: GalleryStyle; label: string }[] = [{ id: 'red', label: 'Red' }, { id: 'gold', label: 'Gold' }, { id: 'silver', label: 'Silver' }];
export type GalleryKind = 'air' | 'book' | 'letters';
export const kindOf = (style: GalleryStyle): GalleryKind => (isBook(style) ? 'book' : LETTER_STYLES.some((one) => one.id === style) ? 'letters' : 'air');
export const mostIn = (kind: GalleryKind) => (kind === 'letters' ? MOST_LETTERS : MOST);
export const isBook = (style: GalleryStyle) => BOOK_STYLES.some((one) => one.id === style);
export const PACES: { id: string; label: string; each: number }[] = [{ id: 'quick', label: 'Quick', each: 2.6 }, { id: 'easy', label: 'Unhurried', each: 3.4 }, { id: 'long', label: 'Long', each: 4.8 }];

const ends = (photos: number, words: string, kind: GalleryKind) => (kind === 'letters' ? LETTERS_ENDING : kind === 'book' ? (words.trim() ? BOOK_WORDS : BOOK_OPENING) + BOOK_CLOSING : (words.trim() ? OPENING_WORDS : OPENING) + 3.6 + 0.2 * photos);
/** How long a gallery is, and how long each photo has in one of a given length. Many share a title's letters, so there `each` is only how unhurried the run past them is. */
export const galleryLength = (photos: number, words: string, each: number, kind: GalleryKind = 'air') => ends(photos, words, kind) + (kind === 'letters' ? RUNS_FOR : photos) * each;
export const eachIn = (photos: number, words: string, seconds: number, kind: GalleryKind = 'air') => (seconds - ends(photos, words, kind)) / (kind === 'letters' ? RUNS_FOR : photos);
/** When the pages of a book `seconds` long begin to turn, for how long each, and when they run back and it closes. */
export function bookTimes({ photos, words }: GalleryLink, seconds: number): { turns: number[]; lasts: number; back: number; closed: number } {
  const count = photos.length, each = eachIn(count, words, seconds, 'book'), begin = words.trim() ? BOOK_WORDS : BOOK_OPENING, back = begin + count * each - each * (1 - LOOKS) * 0.5 + 0.75;
  return { turns: Array.from({ length: Math.floor(count / 2) }, (_, sheet) => begin + (2 * sheet + LOOKS) * each - 0.1), lasts: Math.min(TURNS, each * 0.48), back, closed: back + RUNS - 0.25 + SHUTS };
}

/** When the camera is on its way back from the scenes, in one `seconds` long. */
const more = ({ hold, back }: Pick<GalleryLink, 'hold' | 'back'>) => (hold ?? TITLE_STAYS) - TITLE_STAYS + (back ?? DRAWS_BACK) - DRAWS_BACK;
export const pullsBack = (link: GalleryLink, seconds: number) => seconds - LETTERS_ENDING - more(link) + 1;

export type GalleryPlan = GalleryLink & { start: number; length: number; /** The gallery this one takes the place of. */ replaces: string | null };
export type NoGallery = 'few' | 'many' | 'short' | 'fixed' | 'words';

/** The photos in the video, in the order they are seen, each once. */
export function photosIn(timeline: Timeline, isPhoto: (id: number) => boolean): number[] {
  return [...new Set(mainLayer(timeline).items.flatMap((clip) => clip.gallery?.photos ?? [livingSource(clip)]))].filter(isPhoto);
}

/** Where it goes and how long it is, or why it can't be made. `replaces`: the gallery being changed. */
export function planGallery(timeline: Timeline, link: GalleryLink, each: number, place: GalleryPlace, now: number, replaces: string | null = null, /** The song's, on the timeline. */ beats: number[] = []): GalleryPlan | NoGallery {
  const { fps } = timeline.format, count = link.photos.length, frames = (seconds: number) => Math.floor(seconds * fps + 1e-6) / fps;
  if (count < FEWEST) return 'few';
  const kind = kindOf(link.style);
  if (count > mostIn(kind)) return 'many';
  if (kind === 'letters' && !link.words.trim()) return 'words';
  const words = link.words.trim().slice(0, 80), letters = kind === 'letters';
  // It reaches its scenes on the song's beats, and its title stays as long as it did.
  const run = (length: number) => length - LETTERS_ENDING - more(link), heard = (start: number, length: number) => beats.filter((beat) => beat >= start && beat <= start + run(length)).slice(0, 80).map((beat) => Math.round((beat - start) * 1000) / 1000);
  const plan = (start: number, length: number) => { const { beats: _, ...rest } = link, own = letters ? heard(start, length) : []; return { ...rest, words, start, length: Math.round(length * 1000) / 1000, replaces, ...(own.length > 1 ? { beats: own } : {}) }; };
  const fits = (length: number) => { if (letters) return run(length) >= LEAST_RUN && run(length) <= MOST_RUN; const own = eachIn(count, words, length, kind); return own >= LEAST_EACH && own <= MOST_EACH; };
  const wanted = Math.round((galleryLength(count, words, each, kind) + (letters ? more(link) : 0)) * fps) / fps, song = isSongVideo(timeline), was = findClip(timeline, replaces);
  if (was) {
    // With a song the pictures after it must not move, so the photos share the time it had.
    if (!song) return plan(was.start, wanted);
    return fits(clipLength(was)) ? plan(was.start, clipLength(was)) : 'fixed';
  }
  if (!song) { const items = mainLayer(timeline).items, at = place === 'start' ? 0 : place === 'end' ? items.length : insertIndex(timeline, now); return plan(items.slice(0, at).reduce((sum, clip) => sum + clipLength(clip), 0), wanted); }
  // Between two changes of picture where it can be, and quicker when the song ends too soon.
  const total = pictureEnd(timeline), cuts = [0, ...mainLayer(timeline).items.map((clip) => clip.start + clipLength(clip))];
  const snap = (at: number, least = -1) => cuts.filter((cut) => cut > least && Math.abs(cut - at) <= NEAR).sort((a, b) => Math.abs(a - at) - Math.abs(b - at))[0] ?? at;
  const start = place === 'start' ? 0 : place === 'end' ? snap(frames(Math.max(0, total - wanted))) : snap(frames(Math.min(Math.max(0, now), total)));
  const end = place === 'end' || start + wanted > total - NEAR ? total : snap(start + wanted, start), length = [end - start, Math.min(wanted, total - start)].find(fits);
  return length === undefined ? 'short' : plan(start, length);
}

const part = (clip: Clip, from: number, to: number, id: string): Clip | null => {
  // The clip alone on a track of its own, so that its camera moves are cut as any split cuts them.
  let alone: Timeline = { ...emptyTimeline({ width: 16, height: 16, fps: 30 }) };
  alone = { ...alone, layers: alone.layers.map((layer) => (layer.kind === 'video' ? { ...layer, items: [{ ...clip, start: 0 }] } : layer)) };
  const length = clipLength(clip), a = Math.max(0, from - clip.start), b = Math.min(length, to - clip.start);
  if (b - a < 0.05) return null;
  if (a > 0) { alone = splitClip(alone, a, id); const later = mainLayer(alone).items[1]; if (!later) return null; alone = { ...alone, layers: alone.layers.map((layer) => (layer.kind === 'video' ? { ...layer, items: [{ ...later, start: 0 }] } : layer)) }; }
  if (b < length) { alone = splitClip(alone, b - a, 'rest'); }
  const kept = mainLayer(alone).items[0];
  return { ...kept, id: a > 0 ? id : clip.id, start: Math.round((clip.start + a) * 1e6) / 1e6 };
};

/** What the clip keeps of it, and what this Mac is asked for. */
export const linkOf = ({ photos, words, style, captions, beats, hold, back, over, printed }: GalleryLink): GalleryLink => ({ photos, words, style, ...(kindOf(style) === 'letters' ? { ...(beats?.length ? { beats } : {}), ...(hold === undefined || hold === null ? {} : { hold }), ...(back === undefined || back === null ? {} : { back }), ...(over === undefined || over === null ? {} : { over }), ...(printed ? { printed } : {}) } : {}), ...(captions?.some((caption) => caption.trim()) ? { captions: photos.map((_, n) => (captions[n] ?? '').trim().slice(0, CAPTION)) } : {}) });

/** The made video in its place, as one change. */
export function layGallery(timeline: Timeline, plan: GalleryPlan, mediaId: number, newId: () => string): Timeline {
  const { start, length, replaces } = plan, link = linkOf(plan);
  const was = findClip(timeline, replaces);
  const NAMES: Record<GalleryKind, string> = { air: 'Memory gallery', book: 'Storybook', letters: 'Scenes in the letters' }, name = NAMES[kindOf(link.style)];
  if (was) return updateClip(timeline, was.id, { name: !was.name || Object.values(NAMES).includes(was.name) ? name : was.name, media_id: mediaId, in: 0, out: length, speed: 1, gallery: link });
  const clip: Clip = { ...newClip({ media_id: mediaId, media_type: 'video', duration: length }, newId()), start, muted: true, name, gallery: link };
  if (!isSongVideo(timeline)) {
    const items = mainLayer(timeline).items, index = items.filter((item) => item.start + clipLength(item) / 2 < start).length;
    return insertClip(timeline, clip, index);
  }
  // With a song, only the pictures of this stretch go; what was cut out of them, and the lights laid over them, go too.
  const end = start + length, main = mainLayer(timeline), light = (blend?: string) => Boolean(blend && blend !== 'normal');
  const outside = (item: Clip): Clip[] => {
    const till = item.start + clipLength(item);
    if (till <= start + 1e-3 || item.start >= end - 1e-3) return [item];
    return [part(item, item.start, start, newId()), part(item, end, till, newId())].filter((piece): piece is Clip => piece !== null);
  };
  const layers = timeline.layers.map((layer) => {
    if (layer.kind !== 'video') return layer;
    if (layer !== main) return { ...layer, items: layer.items.flatMap((item) => (item.cutout === 'remove' || light(layer.blend) ? outside(item) : [item])) };
    // It fades in and out of the dark by itself.
    const items = [...layer.items.flatMap(outside), clip].sort((a, b) => a.start - b.start), at = items.indexOf(clip);
    return { ...layer, items: items.map((item, n) => (n === at + 1 ? { ...item, transition_in: null } : item)) };
  });
  return { ...timeline, layers: layers.filter((layer) => layer.kind !== 'video' || layer === main || layer.items.length > 0 || timeline.layers.some((old) => old.id === layer.id && !old.items.length)) };
}
