/**
 * Credits the way films and music videos set them, as templates: the song and its makers over the opening, one small block
 * in the corner while nobody sings, and an ending over the darkened scene, still or rolling, with people's photos or
 * line drawings, or one picture beside the names.
 *
 * Even by design: one light family for both scripts, one size for names, one for roles, equal gaps, and gold for the
 * film's own name alone. Each block is a single title (layouts `film` and `corner`, drawn by film_lines in
 * timeline_service.py), so a person types into it as plain lines: a role, then names, a blank line between credits.
 * Shared by the editor's Credits panel, the lyric video builder and the MCP tool (frontend/scripts/film-credits.mjs).
 */
import { clipLength, duration, mainLayer, MAX_VIDEO_LAYERS, type AdjustLayer, type BlurLayer, type Clip, type Format, type TextItem, type TextLayer, type Timeline, type TrackLayer, type VideoLayer } from './model.ts';
import { defocusBox } from './templates.ts';
import { newAdjust } from './adjust.ts';
import { DEFAULT_ADJUST, REST_TRANSFORM } from './model.ts';

/** `picture`: the person's photo in the library, before it is made round (portrait_service.py). */
export type CreditRole = { label: string; name: string; picture?: number | null };
export type CreditDetails = { title: string; roles: CreditRole[]; rights: string };
export type CreditKind = 'opening' | 'corner' | 'ending' | 'rolling' | 'people' | 'poster';
/** A picture ready to be placed: a person's cameo, or the one picture beside the names. */
export type ReadyPicture = { media_id: number; width: number; height: number };

export const CREDIT_TEMPLATES: { id: CreditKind; label: string; tip: string; needs?: 'people' | 'picture' }[] = [
  { id: 'opening', label: 'Opening credits', tip: 'The song and who made it, right after your record label and before the singing.' },
  { id: 'corner', label: 'Corner credit', tip: 'A small block at the lower left, once, while nobody sings.' },
  { id: 'ending', label: 'Film ending', tip: 'The scene goes dark and soft, and the names stay in the middle.' },
  { id: 'rolling', label: 'Rolling ending', tip: 'The names roll slowly up the darkened scene. Best for a long list.' },
  { id: 'people', label: 'People', tip: 'Up to three people, each with a round picture over their name.', needs: 'people' },
  { id: 'poster', label: 'Picture and names', tip: 'One picture on the left, the names on the right.', needs: 'picture' },
];

export const GOLD = '#e9c87c', INK = '#f5efe6';
const LAYER = 'credits-';
const DIM = 0.28;
const MAX_PEOPLE = 3;
const round = (value: number) => Math.round(value * 1000) / 1000;
const fade = (seconds: number) => ({ preset: 'fade' as const, duration: seconds });
const end = (item: { start: number; length: number }) => item.start + item.length;

// As FILM_LAYOUTS in timeline_service.py: each part's share of the title's size.
const SHARE = { title: 1, label: 0.42, name: 0.62, small: 0.33, gap: 0.62, air: 0.12 };
const TAMIL_LINE = 1.24, LATIN_LINE = 1.215;  // A line's height, in its own size (lyric_font_for's scales, and FILM_LATIN).
const LETTER = 0.00072;  // About a letter's width at size 1, as a share of the frame's width.
const isTamil = (text: string) => /[\u0b80-\u0bff]/.test(text);
const unitOf = (format: Format) => format.width / 720;

/** The block's height at size 1, in the letters' own units (a 720th of the frame's width). */
function tallness(text: string): number {
  let total = 0;
  text.split(/\n[ \t]*\n/).forEach((block, number) => {
    if (number) total += SHARE.gap * LATIN_LINE;
    const rows = block.split('\n');
    rows.forEach((row, at) => {
      const part = /^[℗©@]/.test(row) ? 'small' : !number && !at && rows.length === 1 ? 'title' : !at && rows.length > 1 ? 'label' : 'name';
      total += SHARE[part] * (isTamil(row) ? TAMIL_LINE : LATIN_LINE) + (at ? SHARE.air * LATIN_LINE : 0);
    });
  });
  return total;
}
const heightShare = (text: string, size: number, format: Format) => (tallness(text) * size * unitOf(format)) / format.height;

/** The largest size, up to `most`, at which the block stays inside this share of the frame's height and width. */
function sizeFor(text: string, format: Format, most: number, tall = 0.8, wide = 0.88): number {
  // A phone's frame is narrow, so the same share of its width is small in the hand.
  let size = Math.min(format.height > format.width ? most * 1.35 : most, (tall * format.height) / (tallness(text) * unitOf(format)));
  text.split(/\n[ \t]*\n/).forEach((block, number) => block.split('\n').forEach((row, at, rows) => {
    const share = !number && !at && rows.length === 1 ? 1.25 : /^[℗©@]/.test(row) ? SHARE.small * 1.2 : !at && rows.length > 1 ? 0.75 : SHARE.name;
    size = Math.min(size, wide / (row.length * LETTER * share));
  }));
  return Math.max(12, Math.floor(size));
}

export const clean = (details: CreditDetails): CreditDetails => ({ title: details.title.replace(/\s+/g, ' ').trim(), rights: details.rights.replace(/\s+/g, ' ').trim(),
  roles: details.roles.map((role) => ({ ...role, label: role.label.replace(/\s+/g, ' ').trim(), name: role.name.split('\n').map((row) => row.trim()).filter(Boolean).join('\n') })).filter((role) => role.name) });
const credit = (role: CreditRole) => (role.label ? `${role.label}\n${role.name}` : role.name);
const rightsLine = (rights: string) => (!rights ? '' : /^[℗©@]/.test(rights) ? rights : `℗ ${rights}`);
const blockOf = ({ title, roles, rights }: CreditDetails) => [title, ...roles.map(credit), rightsLine(rights)].filter(Boolean).join('\n\n');

/** A name by itself. Without a role its only line would be drawn as the film's title, so it takes a name's colour and size. */
const alone = (role: CreditRole, size: number, name = role.name) => (role.label ? { text: `${role.label}\n${name}`, size } : { text: name.replace(/\n/g, ' '), size: Math.max(12, Math.round(size * SHARE.name)), color: INK, tamil_font: 'Pavanam' });

type Words = Partial<TextItem> & { id: string; start: number; length: number; text: string; size: number };
function words({ id, start, length, ...rest }: Words): TextItem {
  return { id, start: round(start), length: round(length), style: 'plain', position: 'center', align: 'center', color: GOLD, subtitle_color: INK, font: 'Pavanam', tamil_font: 'Arima', layout: 'film',
    enter: fade(Math.min(1, length / 3)), exit: fade(Math.min(0.8, length / 3)), transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, ...rest } as TextItem;
}

const free = (items: { start: number }[], start: number, finish: number, lengthOf: (item: never) => number) =>
  items.every((item) => item.start + lengthOf(item as never) <= start + 1e-6 || finish <= item.start + 1e-6);

/** On the first credit layer with room then, or a new one on top. */
function layWords(timeline: Timeline, item: TextItem): Timeline {
  const at = timeline.layers.findIndex((layer) => layer.kind === 'text' && layer.id.startsWith(`${LAYER}film-`) && free(layer.items, item.start, end(item), (other: TextItem) => other.length));
  if (at >= 0) return { ...timeline, layers: timeline.layers.map((layer, index) => (index === at ? { ...layer, items: [...(layer as TextLayer).items, item].sort((a, b) => a.start - b.start) } as TextLayer : layer)) };
  const number = nextNumber(timeline, `${LAYER}film-`);
  return { ...timeline, layers: [...timeline.layers, { id: `${LAYER}film-${number}`, kind: 'text', name: number > 1 ? `Credits ${number}` : 'Credits', items: [item] }] };
}
const nextNumber = (timeline: Timeline, prefix: string) => { let number = 1; while (timeline.layers.some((layer) => layer.id === `${prefix}${number}`)) number += 1; return number; };

/** Over every picture on screen: after the last video, blur or adjustment layer. */
export const above = (layers: TrackLayer[]) => layers.reduce((last, layer, index) => (['video', 'blur', 'adjust'].includes(layer.kind) ? index : last), 0) + 1;
export const insert = (timeline: Timeline, at: number, layer: TrackLayer): Timeline => ({ ...timeline, layers: [...timeline.layers.slice(0, at), layer, ...timeline.layers.slice(at)] });

/** The scene goes dark and soft under the names. It stays dark to the very end when nothing follows. */
function darken(timeline: Timeline, id: string, start: number, finish: number): Timeline {
  const last = finish >= duration(timeline) - 0.05;
  const span = { ...newAdjust(`${id}-dim`, round(start), undefined, round(finish - start)), name: 'Darker scene', look: 'none' as const, dreamy_glow: null,
    adjust: { ...DEFAULT_ADJUST, brightness: DIM, saturation: 0.7 }, fade_in: 1.2, fade_out: last ? 0 : 0.8 };
  const soft = { ...defocusBox(`${id}-soft`, start, finish - start, 1.2, last ? 0.01 : 0.8), amount: 0.12 };
  const lay = (current: Timeline, kind: 'blur' | 'adjust', name: string, item: typeof span | typeof soft): Timeline => {
    const at = current.layers.findIndex((layer) => layer.id === `${LAYER}${kind}`);
    if (at >= 0) return { ...current, layers: current.layers.map((layer, index) => (index === at ? { ...layer, items: [...(layer as BlurLayer).items, item].sort((a, b) => a.start - b.start) } as BlurLayer : layer)) };
    // The cameos stay above the dark.
    const pictures = current.layers.findIndex((layer) => layer.id.startsWith(`${LAYER}pictures-`));
    return insert(current, pictures >= 0 ? pictures : above(current.layers), { id: `${LAYER}${kind}`, kind, name, items: [item] } as BlurLayer | AdjustLayer);
  };
  return lay(lay(timeline, 'blur', 'Softer scene', soft), 'adjust', 'Darker scene', span);
}

export const roomForPictures = (timeline: Timeline) => MAX_VIDEO_LAYERS - timeline.layers.filter((layer) => layer.kind === 'video').length;

function layPicture(timeline: Timeline, clip: Clip): Timeline {
  const at = timeline.layers.findIndex((layer) => layer.kind === 'video' && layer.id.startsWith(`${LAYER}pictures-`) && free(layer.items, clip.start, clip.start + clipLength(clip), (other: Clip) => clipLength(other)));
  if (at >= 0) return { ...timeline, layers: timeline.layers.map((layer, index) => (index === at ? { ...layer, items: [...(layer as VideoLayer).items, clip].sort((a, b) => a.start - b.start) } as VideoLayer : layer)) };
  const number = nextNumber(timeline, `${LAYER}pictures-`);
  return insert(timeline, above(timeline.layers), { id: `${LAYER}pictures-${number}`, kind: 'video', name: number > 1 ? `Credit pictures ${number}` : 'Credit pictures', items: [clip] });
}

/** A still picture in the middle of (x, y), growing very slightly while it shows. */
const still = (id: string, picture: ReadyPicture, start: number, length: number, x: number, y: number, scale: number): Clip => ({ id, media_id: picture.media_id, start: round(start), in: 0, out: round(length), speed: 1,
  volume: 0, muted: true, enabled: true, fade_in: 0, fade_out: 0, adjust: { ...DEFAULT_ADJUST }, enter: fade(Math.min(1, length / 3)), exit: fade(Math.min(0.8, length / 3)),
  transform: { x: round(x), y: round(y), scale: round(scale), opacity: 1, rotation: 0, keyframes: { scale: [{ t: 0, v: round(scale), ease: 'linear' }, { t: round(length), v: round(scale * 1.03), ease: 'linear' }] } } } as Clip);

// ---- When there is room --------------------------------------------------------------------------------------------

const isCredit = (id: string) => /^(credit-|opening-|closing-|opening-credit|closing-credit)/.test(id);
/** Every sung line, and captions, which are words being heard as well. */
function sung(timeline: Timeline): { start: number; length: number }[] {
  const lyric = (layer: TrackLayer) => layer.kind === 'text' && !layer.hidden && !layer.id.startsWith(LAYER) && (['lyric-titles', 'lyrics-answer'].includes(layer.id) || layer.items.some((item) => item.id.startsWith('lyric-line')));
  return timeline.layers.flatMap((layer): { start: number; length: number }[] => (lyric(layer) ? (layer as TextLayer).items.filter((item) => !isCredit(item.id) && !item.id.startsWith('house-') && !item.layout) : layer.kind === 'captions' && !layer.hidden ? layer.items : []))
    .map(({ start, length }) => ({ start, length })).sort((a, b) => a.start - b.start);
}

/** When the record label's intro is over. */
export const introEnd = (timeline: Timeline): number => mainLayer(timeline).items.filter((clip) => clip.id.startsWith('brand-intro') || clip.id.startsWith('signature')).reduce((latest, clip) => Math.max(latest, clip.start + clipLength(clip)), 0);
export type CreditTimes = { opening: [number, number] | null; corner: [number, number] | null; ending: [number, number] | null };
const LONGEST_END = 24, SHORTEST_END = 4.5;

/** Where each kind of credit can go without covering the singing. Null: there is no room for it. */
export function creditTimes(timeline: Timeline): CreditTimes {
  const total = duration(timeline), lines = sung(timeline);
  const intro = introEnd(timeline);
  const titles = timeline.layers.flatMap((layer) => (layer.kind === 'text' && !layer.hidden && !layer.id.startsWith(LAYER) ? layer.items : [])).filter((item) => !isCredit(item.id)).sort((a, b) => a.start - b.start);
  // The opening waits for anything already written there (the song's title card) and is gone before the first words.
  const first = lines[0]?.start ?? Math.min(total * 0.4, 20);
  let open = intro + 0.6;
  for (const item of titles) if (item.start < open + 2.6 && end(item) > open && item.start < first) open = end(item) + 0.2;
  const close = Math.min(first, ...titles.filter((item) => item.start >= open).map((item) => item.start)) - 0.4;
  const last = lines.length ? Math.max(...lines.map(end)) : null;
  const begin = last === null ? Math.max(total * 0.6, total - 12) : Math.max(last + 0.5, total - LONGEST_END);
  const gaps = lines.slice(1).map((line, index) => ({ from: Math.max(...lines.slice(0, index + 1).map(end)), to: line.start })).sort((a, b) => (b.to - b.from) - (a.to - a.from));
  const longest = gaps[0];
  return {
    opening: close - open >= 2.6 ? [round(open), round(close)] : null,
    corner: longest && longest.to - longest.from >= 6 ? [round(longest.from + 0.8), round(Math.min(longest.to - 0.6, longest.from + 8.8))] : !lines.length && total >= 16 ? [round(total * 0.35), round(total * 0.35 + 6)] : null,
    ending: total - begin >= SHORTEST_END ? [round(begin), round(total)] : null,
  };
}

// ---- The templates -------------------------------------------------------------------------------------------------

/** Where the person is across a picture (`x`, 0 to 1, as focus_service gives it), so words can stand on the other side.
 *  With each person's and face's box ([left, top, right, bottom], shares of the picture), they can also stand below them. */
export type Focus = { x: number | null; people?: number[][]; face_boxes?: number[][]; width?: number; height?: number };
const OPENING_MOST = 8, ROLE_SECONDS = 2;
// On a tall video the credits stay between these: Shorts and Reels lay their own words and buttons over the bottom.
const TALL_TOP = 0.1, TALL_BOTTOM = 0.84, TALL_MIDDLE = 0.7, AIR = 0.02;
const SMALLEST = 0.88;  // Of their full size, before they would rather cross someone's feet: small credits can't be read on a phone.

/** The highest and lowest these boxes of the picture reach on the frame, over the clip's whole move. */
function reach(boxes: number[][], clip: Clip, focus: Focus, format: Format): [number, number] {
  const fit = Math.min(format.width / focus.width!, format.height / focus.height!), down = (focus.height! * fit) / format.height;
  const keys = clip.transform?.keyframes ?? {}, ends = (name: 'y' | 'scale', rest: number) => { const all = keys[name]; return all?.length ? [all[0].v, all[all.length - 1].v] : [rest, rest]; };
  const ys = ends('y', clip.transform?.y ?? 0.5), scales = ends('scale', clip.transform?.scale ?? 1);
  const all = boxes.flatMap((box) => [0, 1].map((n) => [ys[n] + (box[1] - 0.5) * down * scales[n], ys[n] + (box[3] - 0.5) * down * scales[n]]));
  return [Math.min(...all.map(([top]) => top)), Math.max(...all.map(([, bottom]) => bottom))];
}

/** On a tall frame: below the person, or above them, a little smaller if it must be. When a person fills the frame,
 *  clear of their face at least. */
function tallPlace(text: string, format: Format, picture?: Clip, focus?: Focus | null): { y: number; size: number; clear: boolean } {
  const full = sizeFor(text, format, 42, 0.45, 0.86);
  if (picture && focus?.width && focus.height) for (const boxes of [focus.people ?? [], focus.face_boxes ?? []]) {
    if (!boxes.length) continue;
    const [top, bottom] = reach(boxes, picture, focus, format);
    for (const [from, to] of [[Math.max(TALL_TOP, bottom + AIR), TALL_BOTTOM], [TALL_TOP, Math.min(TALL_BOTTOM, top - AIR)]]) {
      const size = to - from > 0.05 ? Math.min(full, sizeFor(text, format, 42, to - from, 0.86)) : 0, half = heightShare(text, size, format) / 2;
      if (size >= full * SMALLEST && half * 2 <= to - from + 1e-6) return { clear: boxes === focus.people, size, y: round(Math.min(to - half, Math.max(from + half, TALL_MIDDLE))) };
    }
  }
  // Nowhere clear: as low as it may stand, so it crosses a chin or feet rather than eyes. With nobody there, its own place.
  const anyone = Boolean(focus?.people?.length || focus?.face_boxes?.length);
  return { clear: !anyone, size: full, y: anyone ? round(Math.max(TALL_MIDDLE, TALL_BOTTOM - heightShare(text, full, format) / 2)) : TALL_MIDDLE };
}

/** The picture the opening credits stand on: the first after the record label's intro. */
export const openingPicture = (timeline: Timeline): Clip | undefined => mainLayer(timeline).items.find((clip) => !/^(brand-intro|signature)/.test(clip.id));

/** Something other than the credits already says the song's name before then: a signature card, or a person's own title. */
const titled = (timeline: Timeline, start: number) => mainLayer(timeline).items.some((clip) => clip.id.startsWith('signature'))
  || timeline.layers.some((layer) => layer.kind === 'text' && !layer.hidden && !layer.id.startsWith(LAYER) && layer.items.some((item) => !isCredit(item.id) && item.start < start));

/** The song's name in gold over its makers, as one block on the clear side of the picture, straight after the record label. */
function openingCard(timeline: Timeline, details: CreditDetails, start: number, latest: number, focus?: Focus | null): Timeline {
  const { title, roles } = clean(details), { format } = timeline, picture = openingPicture(timeline);
  // A lyric video's own opening picture is darkened for the credits: they leave with it, before the song's first scene.
  const own = picture?.id === 'credit-opening-bg' && picture.start + clipLength(picture) - start >= 2.6 ? picture.start + clipLength(picture) : Infinity;
  const length = Math.min(latest, own, start + OPENING_MOST) - start;
  const most = Math.max(1, Math.min(3, Math.floor(length / ROLE_SECONDS))), saying = (count: number) => [title, ...roles.slice(0, count).map(credit)].filter(Boolean).join('\n\n');
  const wide = format.width > format.height * 1.2;
  const at = picture && focus?.x != null ? (picture.transform?.x ?? 0.5) + (focus.x - 0.5) * (picture.transform?.scale ?? 1) : null;
  // Two makers clear of the person before three across them: everyone is named at the end.
  const count = !wide && most > 2 && !tallPlace(saying(most), format, picture, focus).clear && tallPlace(saying(2), format, picture, focus).clear ? 2 : most;
  const text = saying(count), tall = wide ? null : tallPlace(text, format, picture, focus);
  const place = tall ? { x: 0.5, y: tall.y } : at === null ? { x: 0.5, y: 0.5 } : { x: at > 0.5 ? 0.255 : 0.745, y: 0.5 };
  return layWords(timeline, words({ id: 'credit-open-1', start, length, text, size: tall?.size ?? sizeFor(text, format, 42, 0.6, at !== null ? 0.43 : 0.86), style: 'shadow',
    enter: fade(Math.min(0.7, length / 4)), exit: fade(Math.min(0.5, length / 4)), transform: { ...place, scale: 1, opacity: 1, rotation: 0 } }));
}

export function addOpening(timeline: Timeline, details: CreditDetails, [start, finish]: [number, number], focus?: Focus | null): Timeline {
  const { title, roles } = clean(details);
  if (title && !titled(timeline, start)) return openingCard(timeline, details, start, finish, focus);
  // The name is said already: the makers follow it, one at a time, low on the picture.
  const shown = roles.slice(0, Math.max(1, Math.floor((finish - start) / 2.6)));
  const slot = Math.min(4.2, (finish - start) / Math.max(1, shown.length));
  return shown.reduce((next, role, n) => layWords(next, words({ id: `credit-open-${n + 1}`, start: start + slot * n, length: slot - 0.15, ...alone(role, sizeFor(credit(role), timeline.format, 46, 0.3)),
    position: 'bottom', style: 'shadow' })), timeline);
}

export function addCorner(timeline: Timeline, details: CreditDetails, [start, finish]: [number, number]): Timeline {
  const { title, roles } = clean(details);
  const text = [title, ...roles.slice(0, 3).map((role) => role.name.split('\n')[0])].filter(Boolean).join('\n');
  return layWords(timeline, words({ id: 'credit-corner-1', start, length: finish - start, text, layout: 'corner', size: sizeFor(text, timeline.format, 26, 0.3, 0.6), align: 'left', position: 'bottom', style: 'shadow' }));
}

const breathe = (length: number, x = 0.5, y = 0.5): TextItem['transform'] => ({ x, y, scale: 1, opacity: 1, rotation: 0, keyframes: { scale: [{ t: 0, v: 1, ease: 'linear' }, { t: round(length), v: 1.025, ease: 'linear' }] } });

/** Side by side on a wide frame, one under another on a tall one, as large as the row allows. `texts`: a role and a name each. */
function peoplePlaces(texts: string[], format: Format): { letters: number; places: { x: number; pictureY: number; scale: number; nameY: number }[] } {
  const across = format.width >= format.height, count = texts.length;
  const size = across ? [0.42, 0.36, 0.32][count - 1] : [0.36, 0.24, 0.17][count - 1];  // Of the frame's height.
  const letters = Math.min(...texts.map((text) => sizeFor(text, format, count === 1 ? 44 : 34, 0.24, columnFor(count, format))));  // One size for everyone.
  const fitted = across ? 1 : format.width / format.height;  // A square's height when fitted, of the frame.
  return { letters, places: texts.map((text, n) => {
    const place = n - (count - 1) / 2, tall = heightShare(text, letters, format), whole = size + 0.045 + tall;
    // Names of one or two lines hang from the same line under the pictures.
    const top = across ? 0.5 - (size + 0.045 + 0.13) / 2 : 0.5 + place * (0.9 / count) - whole / 2;
    return { x: across ? 0.5 + place * (count === 2 ? 0.42 : 0.3) : 0.5, pictureY: top + size / 2, scale: size / fitted, nameY: top + size + 0.045 + tall / 2 };
  }) };
}
const columnFor = (count: number, format: Format) => (format.width >= format.height ? [0.8, 0.42, 0.29][count - 1] : 0.84);

function people(timeline: Timeline, roles: CreditRole[], pictures: Map<number, ReadyPicture>, id: string, start: number, finish: number): Timeline {
  const shown = roles.filter((role) => role.picture && pictures.has(role.picture)).slice(0, Math.min(MAX_PEOPLE, roomForPictures(timeline) + timeline.layers.filter((layer) => layer.id.startsWith(`${LAYER}pictures-`)).length));
  const { format } = timeline, count = shown.length;
  let next = timeline;
  const names = shown.map((role) => role.name.split('\n').flatMap((row) => (row.length * LETTER * 30 * SHARE.name > columnFor(count, format) && row.includes(' ') ? halves(row) : [row])).join('\n'));
  const { letters, places } = peoplePlaces(shown.map((role, n) => `${role.label || 'x'}\n${names[n]}`), format);
  shown.forEach((role, n) => {
    const { x, pictureY, scale, nameY } = places[n], at = start + 0.3 * n;
    next = layPicture(next, still(`${id}-picture-${n + 1}`, pictures.get(role.picture!)!, at, finish - at, x, pictureY, scale));
    next = layWords(next, words({ id: `${id}-name-${n + 1}`, start: at + 0.4, length: finish - at - 0.4, ...alone(role, letters, names[n]), transform: { x: round(x), y: round(nameY), scale: 1, opacity: 1, rotation: 0 } }));
  });
  return next;
}
function halves(row: string): string[] {
  const spaces = [...row].flatMap((mark, at) => (mark === ' ' ? [at] : []));
  const at = spaces.sort((a, b) => Math.abs(a - row.length / 2) - Math.abs(b - row.length / 2))[0];
  return [row.slice(0, at), row.slice(at + 1)];
}

export function addPeople(timeline: Timeline, details: CreditDetails, pictures: Map<number, ReadyPicture>, [start, finish]: [number, number], id: string): Timeline {
  return people(darken(timeline, id, start, finish), clean(details).roles, pictures, id, start + 0.4, finish);
}

/** One picture beside the names, or over them on a tall frame. */
const posterBox = (format: Format) => (format.width >= format.height ? { x: 0.27, y: 0.5, w: 0.38, h: 0.68 } : { x: 0.5, y: 0.28, w: 0.82, h: 0.4 });
const posterWords = (text: string, format: Format) => (format.width >= format.height ? { size: sizeFor(text, format, 36, 0.72, 0.42), x: 0.71, y: 0.5 } : { size: sizeFor(text, format, 36, 0.4, 0.84), x: 0.5, y: 0.74 });

export function addPoster(timeline: Timeline, details: CreditDetails, picture: ReadyPicture, [start, finish]: [number, number], id: string): Timeline {
  const { format } = timeline, given = clean(details), text = blockOf(given), box = posterBox(format), { size, x, y } = posterWords(text, format);
  const fit = Math.min(format.width / picture.width, format.height / picture.height);
  const scale = Math.min((box.w * format.width) / (picture.width * fit), (box.h * format.height) / (picture.height * fit));
  const next = layPicture(darken(timeline, id, start, finish), still(`${id}-picture`, picture, start + 0.4, finish - start - 0.4, box.x, box.y, scale));
  return layWords(next, words({ id: `${id}-names`, start: start + 0.9, length: finish - start - 0.9, text, size, transform: { x, y, scale: 1, opacity: 1, rotation: 0 } }));
}

/** Names that roll up the frame at one speed: pieces no taller than the frame follow each other. */
function roll(timeline: Timeline, blocks: string[], start: number, finish: number): Timeline {
  const { format } = timeline;
  const size = sizeFor(blocks.join('\n\n'), format, 42, 99);
  const pieces: string[] = [];
  for (const block of blocks) {
    const joined = pieces.length ? `${pieces[pieces.length - 1]}\n\n${block}` : block;
    if (pieces.length && heightShare(joined, size, format) <= 0.8) pieces[pieces.length - 1] = joined; else pieces.push(block);
  }
  const talls = pieces.map((piece) => heightShare(piece, size, format)), gap = heightShare('x', size, format) * SHARE.gap;
  const whole = talls.reduce((sum, tall) => sum + tall, 0) + gap * (pieces.length - 1);
  const speed = Math.min(0.2, Math.max(0.07, (1.06 + whole) / (finish - start)));  // Frame heights a second, readable at any length.
  let ahead = 0, next = timeline;
  pieces.forEach((piece, n) => {
    const tall = talls[n] + 0.06, begin = start + ahead / speed, takes = Math.min((1 + tall) / speed, finish - begin);
    ahead += talls[n] + gap;
    if (takes < 1) return;
    next = layWords(next, words({ id: `credit-roll-${n + 1}`, start: begin, length: takes, text: piece, size, enter: null, exit: takes < (1 + tall) / speed - 0.05 ? fade(0.8) : null,
      transform: { x: 0.5, y: round(1 + tall / 2), scale: 1, opacity: 1, rotation: 0, keyframes: { y: [{ t: 0, v: round(1 + tall / 2), ease: 'linear' }, { t: round(takes), v: round(1 + tall / 2 - speed * takes), ease: 'linear' }] } } }));
  });
  return next;
}

/** The small corner logo fades out as the closing one comes, so the two never show together. */
const cornerLogoLeaves = (timeline: Timeline, at: number): Timeline => ({ ...timeline, layers: timeline.layers.map((layer) => (layer.kind !== 'video' ? layer
  : { ...layer, items: layer.items.map((clip) => (clip.id === 'brand-logo' && clip.start + 2 < at && clip.start + clipLength(clip) > at ? { ...clip, out: round(clip.in + (at - clip.start) * clip.speed), exit: fade(1) } : clip)) })) });

/** The ending: the people with their pictures, then every name, then the logo, as many of these as there is time for. */
export function addEnding(timeline: Timeline, given: CreditDetails, [start, finish]: [number, number], options: { rolling?: boolean; pictures?: Map<number, ReadyPicture> } = {}): Timeline {
  const details = clean(given), pictures = options.pictures ?? new Map<number, ReadyPicture>(), { format } = timeline;
  let next = darken(timeline, 'credit-end', start, finish);
  const from = start + 0.8, room = finish - from;
  const logoLayer = next.layers.find((layer): layer is VideoLayer => layer.kind === 'video' && layer.items.some((clip) => clip.id === 'closing-logo'));
  const logo = logoLayer?.items.find((clip) => clip.id === 'closing-logo');
  // The logo closes the film by itself; without the time for it, it leaves the ending to the names. Taken off its own
  // layer first, so that layer's place is free for a person's picture.
  if (logoLayer) next = { ...next, layers: next.layers.flatMap((layer) => (layer.id !== logoLayer.id ? [layer] : logoLayer.items.length > 1 ? [{ ...logoLayer, items: logoLayer.items.filter((clip) => clip.id !== 'closing-logo') }] : [])) };
  const faces = details.roles.some((role) => role.picture && pictures.has(role.picture));
  const showFaces = faces && room >= 4 + 4, showLogo = Boolean(logo) && room - (showFaces ? 4 : 0) >= 4 + 3;
  const parts = [showFaces ? 1 : 0, 1.5, showLogo ? 0.8 : 0], sum = parts.reduce((a, b) => a + b, 0);
  const [facesFor, namesFor] = parts.map((part) => (room * part) / sum);
  if (showFaces) next = people(next, details.roles, pictures, 'credit-end-people', from, from + facesFor - 0.2);
  const at = from + (showFaces ? facesFor : 0), until = at + namesFor;
  const names = showLogo ? { ...details, rights: '' } : details, text = blockOf(names);
  const size = sizeFor(text, format, 42);
  if (options.rolling || size < 24) next = roll(next, [names.title, ...names.roles.map(credit), rightsLine(names.rights)].filter(Boolean), at, until);
  else next = layWords(next, words({ id: 'credit-end-names', start: at, length: until - at - (showLogo ? 0.2 : 0), text, size, transform: breathe(until - at) }));
  if (logo) {
    if (showLogo && roomForPictures(next) + next.layers.filter((layer) => layer.id.startsWith(`${LAYER}pictures-`)).length > 0) {
      const length = finish - until;
      next = cornerLogoLeaves(next, until);
      next = layPicture(next, { ...logo, start: round(until), in: 0, out: round(length), enter: fade(1), exit: null, transform: { x: 0.5, y: 0.45, scale: logo.transform.scale, opacity: 1, rotation: 0 } });
      if (details.rights) next = layWords(next, words({ id: 'credit-end-rights', start: until + 0.5, length: length - 0.5, text: rightsLine(details.rights), size: Math.round(sizeFor(rightsLine(details.rights), format, 42) * 1.5), exit: null, transform: { x: 0.5, y: 0.72, scale: 1, opacity: 1, rotation: 0 } }));
    }
  }
  return next;
}

// ---- The same credits on a tall frame ------------------------------------------------------------------------------

/** The credits of a wide video whose frame has just been made tall (kanaa_mcp/tall_version.py): the same words, colours
 *  and times, at the size and place these templates give them there. A block somebody made larger or smaller stays so. */
export function turnCredits(timeline: Timeline, from: Format, focus?: Focus | null): Timeline {
  const { format } = timeline;
  const film = timeline.layers.flatMap((layer) => (layer.kind === 'text' && layer.id.startsWith(LAYER) ? layer.items.filter((item) => item.layout === 'film' || item.layout === 'corner') : []));
  // How far from the template's own size it was set by hand. Within a tenth is the template's own.
  const own = (item: TextItem, ...sizes: number[]) => { const nearest = sizes.map((size) => item.size / size).sort((a, b) => Math.abs(Math.log(a)) - Math.abs(Math.log(b)))[0]; return Math.abs(nearest - 1) < 0.1 ? 1 : nearest; };
  const set = (item: TextItem, size: number, place?: { x: number; y: number }): TextItem => {
    const { x: _x, y: _y, ...keyframes } = item.transform?.keyframes ?? {};
    return { ...item, size: Math.max(12, Math.min(100, Math.round(size))), transform: place ? { ...REST_TRANSFORM, ...item.transform, ...place, keyframes } : item.transform };
  };
  const same = (item: TextItem, most: number, tall: number, wide: number, tallWide = wide) => set(item, sizeFor(item.text, format, most, tall, tallWide) * own(item, sizeFor(item.text, from, most, tall, wide)));
  const turned = new Map<string, TextItem>(), clips = new Map<string, Clip>();
  const pictures = timeline.layers.flatMap((layer) => (layer.kind === 'video' ? layer.items : []));
  for (const item of film) {
    if (item.id === 'credit-open-1' && item.position === 'center') {
      const at = tallPlace(item.text, format, openingPicture(timeline), focus);
      turned.set(item.id, set(item, at.size * own(item, sizeFor(item.text, from, 42, 0.6, 0.43), sizeFor(item.text, from, 42, 0.6, 0.86)), { x: 0.5, y: at.y }));
    } else if (item.id.startsWith('credit-open-')) turned.set(item.id, same(item, 46, 0.3, 0.88));
    else if (item.layout === 'corner') turned.set(item.id, same(item, 26, 0.3, 0.6));
    else if (item.id === 'credit-end-rights') turned.set(item.id, set(item, sizeFor(item.text, format, 42) * 1.5 * own(item, sizeFor(item.text, from, 42) * 1.5)));
    else if (/-name-\d$/.test(item.id) || item.id.startsWith('credit-roll-')) continue;  // Together, below.
    else if (item.id.endsWith('-names') && pictures.some((clip) => clip.id === item.id.replace(/-names$/, '-picture'))) {
      const { size, x, y } = posterWords(item.text, format), clip = pictures.find((each) => each.id === item.id.replace(/-names$/, '-picture'))!, box = posterBox(format), was = posterBox(from);
      turned.set(item.id, set(item, size * own(item, posterWords(item.text, from).size), { x, y }));
      const grow = Math.min((box.w * format.width) / (was.w * from.width), (box.h * format.height) / (was.h * from.height));
      clips.set(clip.id, scaled(clip, clip.transform.scale * grow, box.x, box.y));
    } else turned.set(item.id, same(item, 42, 0.8, 0.88));
  }
  const cards = new Map<string, TextItem[]>();
  for (const item of film) { const card = /^(.*)-name-\d$/.exec(item.id)?.[1]; if (card) cards.set(card, [...(cards.get(card) ?? []), item]); }
  for (const [card, names] of cards) {
    // A name without a role is one line at a name's size: it is measured as if it had one.
    const texts = names.map((item) => (item.text.includes('\n') ? item.text : `x\n${item.text}`)), { letters, places } = peoplePlaces(texts, format);
    names.forEach((item, n) => {
      turned.set(item.id, set(item, item.text.includes('\n') ? letters : letters * SHARE.name, { x: round(places[n].x), y: round(places[n].nameY) }));
      const clip = pictures.find((each) => each.id === `${card}-picture-${n + 1}`);
      if (clip) clips.set(clip.id, scaled(clip, places[n].scale, places[n].x, places[n].pictureY));
    });
  }
  const rolled = film.filter((item) => item.id.startsWith('credit-roll-')).sort((a, b) => a.start - b.start);
  let next: Timeline = { ...timeline, layers: timeline.layers.map((layer) => (layer.kind === 'text' ? { ...layer, items: layer.items.filter((item) => !rolled.includes(item)).map((item) => turned.get(item.id) ?? item) }
    : layer.kind === 'video' ? { ...layer, items: layer.items.map((clip) => clips.get(clip.id) ?? clip) } : layer)) };
  if (rolled.length) {
    next = roll(next, rolled.map((item) => item.text), rolled[0].start, Math.max(...rolled.map(end)));
    const looks = rolled[0];
    next = { ...next, layers: next.layers.map((layer) => (layer.kind === 'text' ? { ...layer, items: layer.items.map((item) => (item.id.startsWith('credit-roll-') ? { ...item, color: looks.color, subtitle_color: looks.subtitle_color, font: looks.font, tamil_font: looks.tamil_font } : item)) } : layer)) };
  }
  return { ...next, layers: next.layers.filter((layer) => layer.kind !== 'text' || !layer.id.startsWith(LAYER) || layer.items.length) };
}
/** The clip at this size and place, its slow growth kept. */
function scaled(clip: Clip, scale: number, x: number, y: number): Clip {
  const keys = clip.transform.keyframes?.scale, first = keys?.[0]?.v ?? clip.transform.scale;
  return { ...clip, transform: { ...clip.transform, x: round(x), y: round(y), scale: round(scale), keyframes: keys?.length ? { scale: keys.map((key) => ({ ...key, v: round((key.v / first) * scale) })) } : {} } };
}

// ---- A whole video's credits ---------------------------------------------------------------------------------------

/** How many people one People card shows; `id` is the card's (credit-end-people for the ending's). */
export const peopleShown = (timeline: Timeline, id: string) => timeline.layers.flatMap((layer) => (layer.kind === 'video' ? layer.items : [])).filter((clip) => clip.id.startsWith(`${id}-picture-`)).length;
export const hasCredits = (timeline: Timeline) => timeline.layers.some((layer) => layer.id.startsWith(LAYER));

/** Credits of these kinds taken away (all of them without `ids`), old ticker and cards included, and layers left empty. */
export function removeCredits(timeline: Timeline, ids?: RegExp): Timeline {
  const ticker = timeline.layers.some((layer) => layer.id.startsWith(`${LAYER}ticker`));
  const goes = (id: string) => (ids ? ids.test(id) : true);
  let logo: Clip | null = null;
  const layers = timeline.layers.flatMap((layer): TrackLayer[] => {
    if (layer.id.startsWith(LAYER)) {
      const items = (layer.items as { id: string }[]).filter((item) => { if (item.id === 'closing-logo') { logo = goes('credit-end-logo') ? item as Clip : null; return !logo; } return !goes(item.id); });
      return items.length ? [{ ...layer, items } as TrackLayer] : [];
    }
    if (layer.kind === 'text' && !ids) {
      const items = layer.items.filter((item) => !['credit-song-lower', 'credit-song-end'].includes(item.id) && !/^closing-(\d|foot)/.test(item.id));
      return items.length || !layer.items.length ? [items.length === layer.items.length ? layer : { ...layer, items }] : [];
    }
    // The corner logo no longer has a ticker to rise out of the way of.
    if (ticker && !ids && layer.kind === 'video') return [{ ...layer, items: layer.items.map((clip) => { if (clip.id !== 'brand-logo' || !clip.transform.keyframes?.y) return clip; const { y: _y, ...keyframes } = clip.transform.keyframes; return { ...clip, transform: { ...clip.transform, keyframes } }; }) }];
    return [layer];
  });
  let next: Timeline = { ...timeline, layers };
  if (logo) next = insert(next, above(next.layers), { id: `${LAYER}logo`, kind: 'video', name: 'Brand', items: [logo] });
  return next;
}

const KIND_IDS: Record<'opening' | 'corner' | 'ending' | 'rolling', RegExp> = { opening: /^credit-open/, corner: /^credit-(corner|ticker|song-lower)/, ending: /^credit-(end|roll|portrait)/, rolling: /^credit-(end|roll|portrait)/ };

/** One of the timed kinds put in its place, instead of the one that was there. Null when there is no room for it. */
export function placeCredits(timeline: Timeline, kind: 'opening' | 'corner' | 'ending' | 'rolling', details: CreditDetails, pictures?: Map<number, ReadyPicture>, focus?: Focus | null): Timeline | null {
  const bare = removeCredits(timeline, KIND_IDS[kind]), times = creditTimes(bare);
  if (kind === 'opening') return times.opening && addOpening(bare, details, times.opening, focus);
  if (kind === 'corner') return times.corner && addCorner(bare, details, times.corner);
  return times.ending && addEnding(bare, details, times.ending, { rolling: kind === 'rolling', pictures });
}

export type WholeCredits = { timeline: Timeline; shown: CreditTimes };
/** Every part the video has room for: the song and its makers over the opening, one corner credit, the ending. Older credits go. */
export function filmCredits(timeline: Timeline, details: CreditDetails, options: { rolling?: boolean; opening?: boolean; pictures?: Map<number, ReadyPicture>; focus?: Focus | null } = {}): WholeCredits {
  let next = removeCredits(timeline);
  const times = creditTimes(next), shown = { ...times, opening: options.opening === false ? null : times.opening };
  if (shown.opening) next = addOpening(next, details, shown.opening, options.focus);
  if (shown.corner) next = addCorner(next, details, shown.corner);
  if (shown.ending) next = addEnding(next, details, shown.ending, options);
  return { timeline: next, shown };
}

/** The credits a video already has, in any of Kanaa's credit styles, to start from. */
export function readCredits(timeline: Timeline): CreditDetails | null {
  const items = timeline.layers.flatMap((layer) => (layer.kind === 'text' ? layer.items : []));
  const block = items.filter((item) => item.layout === 'film' || item.layout === 'credits').sort((a, b) => b.text.length - a.text.length)[0];
  const rolled = items.filter((item) => item.id.startsWith('credit-roll-')).sort((a, b) => a.start - b.start).map((item) => item.text).join('\n\n');
  const text = rolled || block?.text;
  if (text) {
    const blocks = text.split(/\n[ \t]*\n/).map((part) => part.split('\n').map((row) => row.trim()).filter((row) => row && row !== '\u00a0')).filter((part) => part.length);
    const own = blocks.flatMap((part) => part.filter((row) => /^[℗©]/.test(row))), late = items.find((item) => item.id === 'credit-end-rights' && item.layout === 'film');
    const titled = blocks.length > 0 && (blocks[0].length === 1 || block?.layout === 'credits');
    const roles = blocks.slice(titled ? 1 : 0).map((part) => part.filter((row) => !/^[℗©@]/.test(row))).filter((part) => part.length)
      .map((part) => (part.length > 1 ? { label: tidyLabel(part[0]), name: part.slice(1).join('\n') } : { label: '', name: part[0] }));
    if (roles.length) return { title: titled ? blocks[0][0] : '', roles, rights: own[0] ?? late?.text ?? '' };
  }
  const old = items.filter((item) => /^credit-(end|open)-\d$/.test(item.id) && item.subtitle), end = old.filter((item) => item.id.startsWith('credit-end')), from = end.length ? end : old;
  if (!from.length) return null;
  const rights = items.find((item) => item.id === 'credit-end-rights')?.subtitle;
  return { title: items.find((item) => item.id === 'credit-end-title' || item.id === 'credit-open-title')?.text ?? '', roles: from.map((item) => ({ label: tidyLabel(item.subtitle!), name: item.text })), rights: rights ? `℗ ${rights}` : '' };
}
/** "பாடல் வரிகள் · LYRICS" said both; a film says it once. */
const tidyLabel = (label: string) => label.split('·').map((part) => part.trim()).filter(Boolean).pop() ?? '';
