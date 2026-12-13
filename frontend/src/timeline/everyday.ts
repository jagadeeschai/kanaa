import { fillScale, newClip, REST_TRANSFORM, type Clip, type Format, type GraphicIcon, type Timeline, type TextItem, type SourceFacts } from './model.ts';

/** Seven short vertical videos for everyday use. Each is named by its id, so the list can be reordered safely. */
export const templates = [
  { id: 'shop', name: 'Shop offer', tamil: 'கடைச் சலுகை', slots: ['Product'], fields: ['Shop', 'Product', 'Price', 'Offer ends', 'Order contact'], icons: ['bag', 'tag', 'mobile'] },
  { id: 'invitation', name: 'Event invitation', tamil: 'விழா அழைப்பு', slots: ['Invitation photo'], fields: ['Event', 'Names', 'Date and time', 'Venue', 'RSVP'], icons: ['mail', 'calendar', 'pin'] },
  { id: 'before-after', name: 'Before and after', tamil: 'முன்பும் பின்பும்', slots: ['Before', 'After'], fields: ['Project', 'Detail to notice', 'Contact'], icons: ['search', 'tick', 'mobile'] },
  { id: 'menu', name: 'Menu of the day', tamil: 'இன்றைய உணவு', slots: ['First dish', 'Second dish', 'Third dish'], fields: ['Kitchen', 'Dish 1', 'Price 1', 'Dish 2', 'Price 2', 'Dish 3', 'Price 3', 'Order deadline and contact'], icons: ['plate', 'plate', 'plate'] },
  { id: 'song', name: 'Song release teaser', tamil: 'பாடல் முன்னோட்டம்', slots: ['Cover art'], fields: ['Song', 'Artist', 'Lyric line', 'Release date', 'Listen on'], icons: ['record', 'headphones', 'calendar'] },
  { id: 'review', name: 'Customer review', tamil: 'வாடிக்கையாளர் கருத்து', slots: ['Customer or work', 'Finished result'], fields: ['Business', 'Quote', 'Customer', 'Result', 'Contact'], icons: ['quote', 'star', 'mobile'] },
  { id: 'match', name: 'Match-day result', tamil: 'போட்டி முடிவு', slots: ['Teams', 'Player photo'], fields: ['Teams', 'Score', 'Winning margin', 'Player of the match', 'Club'], icons: ['scoreboard', 'trophy', 'star'] },
] as const;
export type TemplateId = typeof templates[number]['id'];
export const template = (id: TemplateId) => templates.find(spec => spec.id === id)!;

export const looks = {
  'Warm paper': ['#fff0ce', '#532f20', '#ffce78'],
  'Bright storefront': ['#ffdc3e', '#182356', '#ffdc3e'],
  'Minimal white': ['#ffffff', '#142f2d', '#99f3da'],
};
export type Brief = { template: TemplateId; fields: string[]; media: number[]; logo?: number; look: keyof typeof looks; tamil: boolean;
  audio?: { asset_id: string; duration: number; name: string; beats: number[] }; cue: number; split: number; x: number; y: number };

export const seconds = (id: TemplateId) => (id === 'song' ? 20 : 15);

/** A problem with the brief: `label` and `values` let the page show it in Tamil (t(label, values)). */
export class BriefError extends Error {
  label: string;
  values: Record<string, string | number>;
  constructor(label: string, values: Record<string, string | number> = {}) {
    super(Object.entries(values).reduce((text, [name, value]) => text.split('{' + name + '}').join(String(value)), label));
    this.label = label;
    this.values = values;
  }
}

/* Words on a vertical frame. At Kanaa's text size s a capital is about 1.1·s pixels tall at 1080 wide, so 40 is the
   smallest that reads on a phone (Check the video asks for a capital of 2.2% of the height). A band of n lines is about
   37 + 2.28·s·n pixels tall. Lines are wrapped here, at the most even word break, rather than shrunk to fit. */
const LINE_WIDTH = 800;  // Kanaa wraps a band line itself past about 830 to 880 pixels; this stays under it.
const HEADLINE = { most: 64, least: 48, lines: 3 };
const DETAIL = { most: 44, least: 40, lines: 3 };
const QUOTE = { most: 52, least: 40, lines: 4 };

/** About how wide a line is in pixels at size s, measured from Kanaa's own drawing: Tamil letters are the widest. */
function width(line: string, size: number) {
  let units = 0;
  for (const ch of line) units += /[\u0B80-\u0BFF]/.test(ch) ? 1.05 : /[A-Z@₹%#&MW]/.test(ch) ? 0.95 : /[0-9]/.test(ch) ? 0.77 : 0.86;
  return units * size;
}

/** The words broken into `count` lines (or fewer, with fewer words) with the longest line as short as possible. */
function balance(words: string[], count: number): string[] {
  if (count <= 1 || words.length <= 1) return [words.join(' ')];
  let best = [words.join(' ')], longest = Infinity;
  for (let cut = 1; cut < words.length; cut++) {
    const lines = [words.slice(0, cut).join(' '), ...balance(words.slice(cut), count - 1)];
    const widest = Math.max(...lines.map(line => line.length));
    if (widest < longest) { longest = widest; best = lines; }
  }
  return best;
}

/** The largest size from `most` down to `least` at which the words fit in the fewest lines, wrapped. */
export function fitWords(text: string, rule: { most: number; least: number; lines: number }) {
  // Words joined by a separator such as · or | break after it first: "Order by 11 am ·" then "98400 12345".
  const pieces = text.trim().split(/(?<=\s[·|•–])\s+/);
  if (pieces.length > 1 && pieces.length <= rule.lines) {
    for (let size = rule.most; size >= rule.least; size -= 2) {
      if (pieces.every(row => width(row, size) <= LINE_WIDTH)) {
        const whole = text.trim();
        if (width(whole, size) <= LINE_WIDTH) return { text: whole, size, lines: 1 };
        return { text: pieces.join('\n'), size, lines: pieces.length };
      }
    }
  }
  // Elsewhere a separator stays at the end of its line, never starting the next.
  const words = text.trim().replace(/\s+([·|•–])\s+/g, '\u00A0$1 ').split(/[ \t\n]+/);
  for (let lines = 1; lines <= rule.lines; lines++) {
    const rows = balance(words, lines);
    for (let size = rule.most; size >= rule.least; size -= 2) {
      if (rows.every(row => width(row, size) <= LINE_WIDTH)) return { text: rows.join('\n'), size, lines: rows.length };
    }
  }
  const rows = balance(words, rule.lines);
  return { text: rows.join('\n'), size: rule.least, lines: rows.length };
}
const bandHeight = (size: number, lines: number) => (37 + 2.28 * size * lines) / 1920;
const round = (value: number) => Math.round(value * 1000) / 1000;

/** The scale at which a clip fills the vertical frame, cropping its sides or top rather than leaving bars. */
function filled(source: SourceFacts, format: Format) {
  return source.width && source.height ? round(fillScale({ width: source.width, height: source.height }, 0, format)) : 1;
}

export function buildEveryday(b: Brief, facts: (id: number) => SourceFacts): Timeline {
  const spec = template(b.template), f = b.fields, id = b.template;
  if (!spec || spec.fields.some((_, i) => !f[i]?.trim()) || spec.slots.some((_, i) => !b.media[i])) throw new BriefError('Fill every field and choose the pictures.');
  const format: Format = { width: 1080, height: 1920, fps: 30 };
  const [paper, ink, accent] = looks[b.look];
  const song = id === 'song', total = seconds(id);
  const beat = b.audio?.beats.find(t => t >= 5 && t <= 7);
  const middle = song ? beat ?? 5 : id === 'review' ? b.cue : 5;
  const end = song ? 14 : 10;
  const layers: Timeline['layers'] = [];
  function shot(media: number, clipId: string, start: number, length: number, fill = true): Clip {
    const source = facts(media);
    if (source.media_type === 'video' && (source.duration ?? 0) < length) throw new BriefError('Choose a photo, or a video at least {seconds} seconds long.', { seconds: length });
    const clip = { ...newClip(source, clipId), start, out: length, muted: !!b.audio || clipId === 'after' };
    if (fill) clip.transform = { ...clip.transform, scale: filled(source, format) };
    return clip;
  }
  const starts = id === 'menu' ? [0, 5, 10] : id === 'review' ? [0, middle] : id === 'match' ? [0, 10] : [0];
  const shots = starts.map((start, i) => shot(b.media[i], 'shot-' + i, start, (starts[i + 1] ?? total) - start));
  if (id === 'menu') shots.forEach(clip => { clip.enter = { preset: 'slide-up', duration: 0.45 }; });
  if (id === 'match') shots[1].enter = { preset: 'slide-left', duration: 0.5 };
  if (song) shots[0].adjust = { ...shots[0].adjust, brightness: 0.45, saturation: 0.8 };
  layers.push({ id: 'main', kind: 'video', name: 'Main', magnetic: true, items: shots });
  if (song) {
    // The cover art keeps its whole picture, over a darkened copy of itself that fills the frame.
    const cover = shot(b.media[0], 'cover-art', 0, total, false);
    cover.enter = { preset: 'slide-right', duration: 0.9 };
    cover.transform = { ...cover.transform, y: 0.4, keyframes: { scale: [{ t: 0, v: 0.82 }, { t: 1, v: 0.9, ease: 'easeOut' }, { t: total, v: 0.98 }] } };
    layers.push({ id: 'cover', kind: 'video', name: 'Cover art', items: [cover] });
  }
  if (id === 'before-after') layers.push({ id: 'result', kind: 'video', name: 'After', items: [shot(b.media[1], 'after', 0, total)] });
  if (b.logo) {
    const logo = shot(b.logo, 'brand', 0, total, false);
    logo.transform = { ...REST_TRANSFORM, x: 0.85, y: id === 'before-after' ? 0.23 : 0.1, scale: 0.13 };
    layers.push({ id: 'logo', kind: 'video', name: 'Logo', items: [logo] });
  }
  function title(itemId: string, text: string, start: number, length: number, y: number, size: number, preset: NonNullable<TextItem['enter']>['preset']): TextItem {
    return { id: itemId, text, start, length, size, position: 'center', style: 'band', band_color: paper, color: ink,
      transform: { ...REST_TRANSFORM, y: round(y) }, enter: { preset, duration: 0.45 } };
  }
  function add(name: string, items: TextItem[]) {
    layers.push({ id: 'track-' + layers.length, kind: 'text', name, items });
  }
  if (id === 'before-after') {
    add('Comparison', [{ ...title('divider', 'Compare', 0, total, 0.5, 36, 'fade'), enter: null,
      graphic: { kind: 'compare-divider', style: 'clean', from: [0.5, 0.5], to: [0.5, 0.5], width: 1, height: 1, line_width: 0.005,
        compare_clip: 'after', split_from: 1, split_to: b.split, split_delay: 1, split_move: 3, before_label: b.tamil ? 'முன்பு' : 'Before', after_label: b.tamil ? 'பின்பு' : 'After' } }]);
    add('Detail', [{ ...title('detail', 'Detail', 5, 5, 0.5, 36, 'write-on'), color: accent,
      graphic: { kind: 'circle', style: 'clean', from: [b.x, b.y], to: [b.x, b.y], width: 0.25, height: 0.15, line_width: 0.006 } }]);
  }
  // A headline and the detail under it for each part. No part repeats a field another part already showed.
  const cards: Record<TemplateId, [string, string][]> = {
    shop: [[f[1], f[0]], [f[2], f[3]], [f[4], '']],
    invitation: [[f[0], f[1]], [f[2], f[3]], [f[4], '']],
    'before-after': [[f[0], ''], [f[1], ''], [f[2], '']],
    menu: [[f[1], f[2]], [f[3], f[4]], [f[5], f[6]]],
    song: [[f[0], f[1]], [f[2], ''], [f[3], f[4]]],
    review: [['“' + f[1] + '”', f[2]], [f[3], ''], [f[4], f[0]]],
    match: [[f[0], ''], [f[1], f[2]], [f[3], f[4]]],
  };
  // The words sit in the lower part of the frame, each detail under its headline; on the menu the order line has the bottom.
  const order = id === 'menu' ? fitWords(f[7], DETAIL) : null;
  const orderTop = order ? 0.955 - bandHeight(order.size, order.lines) : 0;
  const bottom = order ? orderTop - 0.03 : 0.89;
  const times = [0, middle, end, total];
  const headlines: TextItem[] = [], details: TextItem[] = [], icons: TextItem[] = [];
  cards[id].forEach(([headline, detail], i) => {
    const start = times[i], length = times[i + 1] - start;
    const big = fitWords(headline, id === 'review' && i === 0 ? QUOTE : HEADLINE);
    const small = detail ? fitWords(detail, DETAIL) : null;
    const below = small ? bandHeight(small.size, small.lines) + 0.025 : 0;
    const card = title('headline-' + i, big.text, start, length, bottom - below - bandHeight(big.size, big.lines) / 2, big.size, i === 2 ? 'fade' : i ? 'pop' : 'slide-up');
    if ((id === 'shop' && i === 1) || (id === 'invitation' && i === 1) || (id === 'match' && i === 0)) {
      card.transform = { ...card.transform!, keyframes: { tilt_x: [{ t: 0, v: 76, ease: 'easeOut' }, { t: 0.55, v: 0, ease: 'linear' }] } };
    }
    if (id === 'match' && i === 0) card.enter = { preset: 'slide-down', duration: 0.5 };
    if (id === 'review' && i === 0) card.enter = { preset: 'slide-left', duration: 0.5 };
    if (song && i === 1) card.enter = { preset: 'pop', duration: 0.22 };
    headlines.push(card);
    if (small) {
      const line = title('detail-' + i, small.text, start + 0.45, length - 0.45, bottom - bandHeight(small.size, small.lines) / 2, small.size, 'fade');
      if (id === 'match' && i === 0) line.transform = { ...line.transform!, keyframes: { tilt_x: [{ t: 0, v: -78 }, { t: 0.45, v: 0, ease: 'easeOut' }] } };
      details.push({ ...line, band_color: ink, color: paper });
    }
    icons.push({ ...title('icon-' + i, spec.name, start, length, 0.5, 36, 'write-on'), color: accent,
      graphic: { kind: 'icon', icon: spec.icons[i] as GraphicIcon, icon_badge: true, style: 'clean', from: [0.5, 0.5], to: [0.5, song ? 0.08 : id === 'menu' ? 0.21 : 0.18], width: 0.17, height: 0.1, line_width: 0.005 } });
  });
  if (id === 'invitation') {
    icons[0].transform = { ...REST_TRANSFORM, keyframes: { y: [{ t: 0, v: 0.78 }, { t: 1, v: 0.5, ease: 'easeOut' }], tilt_x: [{ t: 0, v: 78 }, { t: 0.65, v: 0 }] } };
    icons[2].enter = { preset: 'bounce', duration: 0.6 };
  }
  add('Headlines', headlines); add('Details', details); add('Icons', icons);
  if (id === 'menu') {
    const kitchen = fitWords(f[0], { most: 48, least: 40, lines: 2 });
    add('Kitchen', [title('kitchen', kitchen.text, 0, total, 0.06 + bandHeight(kitchen.size, kitchen.lines) / 2, kitchen.size, 'fade')]);
    add('Order deadline', [{ ...title('order', order!.text, 0, total, orderTop + bandHeight(order!.size, order!.lines) / 2, order!.size, 'fade'), band_color: ink, color: paper }]);
  }
  if (b.audio) layers.push({ kind: 'audio', id: 'track', name: 'Music', items: [{ id: 'audio', asset_id: b.audio.asset_id, name: b.audio.name, start: 0, in: 0, out: Math.min(total, b.audio.duration), speed: 1, muted: false, volume: 1, fade_in: 0.15, fade_out: 0.6, duck: false }] });
  return { version: 2, format, layers };
}
