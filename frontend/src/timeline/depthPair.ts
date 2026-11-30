import { clipLength, findText, mainLayer, MAX_VIDEO_LAYERS, REST_TRANSFORM, TITLE_SPACE, type TextItem, type TextLayer, type Timeline, type VideoLayer } from './model.ts';
import { shiftKeys } from './keyframes.ts';
import { rampShare, splitRamp } from './ramp.ts';

export const PAIR_GAPS = { Close: .025, Comfortable: .055, Wide: .10 };
export type PairGap = keyof typeof PAIR_GAPS;
const BACK = 'depth-back-', FRONT = 'depth-front-';
const overlaps = (a: TextItem, b: TextItem) => a.start < b.start+b.length && b.start < a.start+a.length;

export function pairFor(timeline: Timeline, id: string) {
  const layer = findText(timeline, id)?.layer;
  if (!layer) return null;
  const prefix = [BACK, FRONT].find(value => (layer.id ?? '').startsWith(value));
  if (!prefix) return null;
  const key = layer.id.slice(prefix.length);
  const back = timeline.layers.find((l): l is TextLayer => l.kind === 'text' && l.id === BACK+key);
  const front = timeline.layers.find((l): l is TextLayer => l.kind === 'text' && l.id === FRONT+key);
  const mask = timeline.layers.find((l): l is VideoLayer => l.kind === 'video' && l.id === 'depth-person-'+key);
  return back?.items[0] && front?.items[0] && mask ? { back, front, mask } : null;
}

export function frontChoices(timeline: Timeline, title: TextItem) {
  return timeline.layers.flatMap(layer => layer.kind === 'text' && !layer.locked && !layer.hidden
    ? layer.items.filter(item => item.id !== title.id && !item.graphic && overlaps(item,title) && !pairFor(timeline,item.id)) : []);
}

function place(title: TextItem, y: number): TextItem {
  const transform = title.transform ?? REST_TRANSFORM;
  const keys = transform.keyframes;
  const keyframes = keys?.y ? { ...keys, y: keys.y.map(key => ({ ...key, v: key.v + y-transform.y })) } : keys;
  return { ...title, position: 'center', transform: { ...transform, y, keyframes } };
}

function spaced(timeline: Timeline, back: TextItem, front: TextItem, gap: PairGap) {
  const unit = timeline.format.width / (720*timeline.format.height);
  const extent = (t: TextItem) => (Math.max(20,t.size) + (t.subtitle ? t.subtitle_size ?? t.size*.55 : 0)) * (t.transform?.scale ?? 1) * unit * 1.25;
  const bh = extent(back), fh = extent(front);
  const spacing = Math.min(.84, (bh+fh)/2 + PAIR_GAPS[gap]);
  return [place(back, .5-spacing/2), place(front, .5+spacing/2)];
}

export function spacePair(timeline: Timeline, id: string, gap: PairGap): Timeline {
  const pair = pairFor(timeline,id);
  if (!pair || pair.back.locked || pair.front.locked || pair.mask.locked) return timeline;
  const [back, front] = spaced(timeline,pair.back.items[0],pair.front.items[0],gap);
  return { ...timeline, layers: timeline.layers.map(l => l === pair.back ? { ...l, items: [back,...l.items.slice(1)] } :
    l === pair.front ? { ...l, items: [front,...l.items.slice(1)] } : l === pair.mask ?
      { ...l, items: l.items.map(clip => ({ ...clip, depth_gap: TITLE_SPACE[gap === 'Comfortable' ? 'comfortable' : gap === 'Close' ? 'close' : 'wide'] })) } : l) };
}

export function makeDepthPair(timeline: Timeline, id: string, frontId: string | null, words: string, gap: PairGap, newId: () => string): Timeline {
  const found = findText(timeline,id);
  if (!found || found.layer.locked || found.layer.hidden || found.text.graphic || pairFor(timeline,id)) throw Error('Select an editable title.');
  const original = found.text;
  const other = frontId ? frontChoices(timeline,original).find(t => t.id === frontId) : null;
  if (frontId && !other) throw Error('Choose an overlapping foreground title.');
  if (!other && !words.trim()) throw Error('Enter the foreground words.');
  const above = timeline.layers[timeline.layers.indexOf(found.layer)+1];
  const oldMask = above?.kind === 'video' && above.name === 'Person' && found.layer.items.length === 1 && !above.locked ? above : null;
  if (!oldMask && timeline.layers.filter(l => l.kind === 'video').length >= MAX_VIDEO_LAYERS) throw Error('The person cut-out needs one free video layer.');
  let back = original;
  if (!other && words.trim() === original.subtitle?.trim()) back = { ...back, subtitle: null };
  const front: TextItem = other ?? { id: newId(), text: words.trim(), start: back.start, length: back.length,
    size: Math.max(20,original.subtitle_size ?? Math.round(back.size*.7)), color: original.subtitle_color ?? back.color,
    style: 'plain', position: 'center', font: back.font, tamil_font: back.tamil_font };
  const key = newId();
  const covers = mainLayer(timeline).items.filter(c => c.enabled !== false && c.start < back.start+back.length && c.start+clipLength(c) > back.start).map(c => {
    const start = Math.max(c.start,back.start), end = Math.min(c.start+clipLength(c),back.start+back.length);
    const by = start-c.start, length = clipLength(c);
    const a = by/length, b = Math.min(1,(end-c.start)/length);
    let ramp = c.ramp;
    const u = ramp?.length ? rampShare(ramp,a) : a;
    const v = ramp?.length ? rampShare(ramp,b) : b;
    if (ramp?.length && b < 1) ramp = splitRamp(ramp,b)[0];
    if (ramp?.length && a > 0) ramp = splitRamp(ramp,a/b)[1];
    const span = c.out-c.in;
    const from = c.reverse ? c.out-v*span : c.in+u*span;
    const to = c.reverse ? c.out-u*span : c.in+v*span;
    return { ...c, id: newId(), start, in: from, out: to, speed: (to-from)/(end-start), ramp, transform: shiftKeys(c.transform,-by),
      cutout: 'remove' as const, cutout_pick: null, shape_mask: null, focus_pull: null, bypass: c.bypass?.filter(effect => effect !== 'background'),
      muted: true, volume: 0, clean_voice: false, transition_in: null, enter: null, exit: null, fade_in: 0, fade_out: 0 };
  });
  if (!covers.length) throw Error('Place the back title over a clip on the main track.');
  const layers: Timeline['layers'] = [];
  for (const layer of timeline.layers) {
    if (layer === oldMask) continue;
    if (layer.kind !== 'text') { layers.push(layer); continue; }
    const items = layer.items.filter(t => t.id !== id && t.id !== front.id);
    if (items.length || items.length === layer.items.length) layers.push(items.length === layer.items.length ? layer : { ...layer, items });
    if (layer === found.layer) layers.push(
      { ...layer, id: BACK+key, name: 'Back title', items: [back] },
      { id: 'depth-person-'+key, kind: 'video', name: 'Person', items: covers },
      { ...(other ? findText(timeline,other.id)?.layer : {}), id: FRONT+key, kind: 'text', name: 'Front title', items: [front] });
  }
  return spacePair({ ...timeline,layers },id,gap);
}
