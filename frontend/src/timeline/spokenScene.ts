import { type Clip, type TextItem, type Timeline } from './model.ts';
import { tokenTime, type Token } from './words.ts';

export const SCENE_STYLES = { 'warm-paper': 'Warm paper', whiteboard: 'Whiteboard', 'dark-band': 'Dark studio', cards: 'Cards over the video' } as const;
export type SceneStyle = keyof typeof SCENE_STYLES;
const SCENE_COLOURS = ['#38bdf8', '#2dd4bf', '#a78bfa', '#f5c11b'];
export type SceneAction = 'Reveal' | 'Move' | 'Connect';
export type SceneAnchor = { clip_id: string; from: number; cue: number; to: number };

export function sceneTiming(clip: Clip, anchor: SceneAnchor) {
  const start = tokenTime(clip, Math.max(clip.in, anchor.from));
  const end = tokenTime(clip, Math.min(clip.out, anchor.to));
  const cue = Math.max(0, tokenTime(clip, anchor.cue) - start);
  return { start, length: end - start, cue };
}

export function spokenScene(clip: Clip, words: Token[], cueWord: Token, labels: string[], style: SceneStyle, action: SceneAction, id: string): TextItem {
  const anchor = { clip_id: clip.id, from: words[0].from, cue: cueWord.from, to: words[words.length - 1].to };
  return sceneFromAnchor(clip, anchor, labels, style, action, id);
}

export function sceneFromAnchor(clip: Clip, anchor: SceneAnchor, labels: string[], style: SceneStyle, action: SceneAction, id: string): TextItem {
  const { start, length, cue } = sceneTiming(clip, anchor);
  const beat = cue > 0 ? 1 : 0;
  // Large tiles across the middle, one text size for all (the longest label sets it, so no tile reads louder than
  // its neighbours), each in its own colour on the dark studio (the boards keep their own ink).
  const n = labels.length, w = Math.min(.3, .86 / n - .04);
  const longest = Math.max(...labels.map(label => label.length));
  const labelSize = Math.round(Math.max(34, Math.min(64, (w * 1920) / Math.max(8, longest * .62) * 1.6)));
  const nodes = labels.map((label, i) => ({
    id: 'n' + i, label, x: (i + .5) / n, y: .5, w, h: .34, label_size: labelSize,
    shape: style === 'cards' ? 'tile' as const : 'round' as const, step: action === 'Reveal' ? beat : 0,
    ...(style === 'dark-band' || style === 'cards' ? { color: SCENE_COLOURS[i % SCENE_COLOURS.length] } : {}),
  }));
  return { id, start, length, text: labels.join(' · '), style: 'plain', position: 'center', color: '#ffffff', size: 46, scene_anchor: anchor,
    graphic: { kind: 'diagram', style, from: [.5, .5], to: [.5, .5], width: 1, height: 1, line_width: .005,
      diagram_nodes: nodes, step_times: beat ? [0, cue] : [0], spread_step: action === 'Move' ? beat : null,
      diagram_edges: action === 'Connect' ? nodes.slice(1).map((node, i) => ({ source: nodes[i].id, target: node.id, step: beat })) : [] } };
}

export const SCENE_LAYER = 'Spoken scenes';
const overlaps = (a: TextItem, b: TextItem) => a.start < b.start + b.length - 1e-6 && b.start < a.start + a.length - 1e-6;

/** Puts a new scene on the Spoken scenes layer, or on a new one when it would overlap a scene already there. */
export function placeScene(timeline: Timeline, scene: TextItem, newId: () => string): Timeline {
  const at = timeline.layers.findIndex(layer => layer.kind === 'text' && layer.name === SCENE_LAYER && !layer.locked
    && !layer.items.some(item => overlaps(item, scene)));
  if (at >= 0) return { ...timeline, layers: timeline.layers.map((layer, i) => i !== at || layer.kind !== 'text' ? layer
    : { ...layer, items: [...layer.items, scene].sort((a, b) => a.start - b.start) }) };
  const layers = [...timeline.layers];
  const captions = layers.findIndex(layer => layer.kind === 'captions');
  layers.splice(captions < 0 ? layers.length : captions, 0, { kind: 'text', id: newId(), name: SCENE_LAYER, items: [scene] });
  return { ...timeline, layers };
}

/** Keeps every scene on the words it was made for after the clip is trimmed or moved, on whatever layer it is. A scene
 * that would then overlap its neighbour moves to a layer of its own just above, so nothing on a layer overlaps. */
export function retimeSpokenScenes(next: Timeline): Timeline {
  const clips = next.layers.find(layer => layer.kind === 'video')?.items;
  if (!clips) return next;
  let changed = false;
  const layers = next.layers.flatMap(layer => {
    if (layer.kind !== 'text' || layer.locked || !layer.items.some(item => item.scene_anchor)) return [layer];
    const items = layer.items.map(item => {
      const anchor = item.scene_anchor;
      if (!anchor || !item.graphic) return item;
      const clip = clips.find(c => c.id === anchor.clip_id);
      if (!clip || clip.reverse || clip.ramp || clip.freeze != null || anchor.cue < clip.in || anchor.cue >= clip.out) return item;
      const { start, length, cue } = sceneTiming(clip, anchor);
      const times = (item.graphic.step_times?.length ?? 0) > 1 ? [0, Math.max(.000001, cue)] : [0];
      if (item.start === start && item.length === length && times.every((t, i) => t === item.graphic!.step_times?.[i])) return item;
      changed = true;
      return { ...item, start, length, graphic: { ...item.graphic, step_times: times } };
    });
    const kept: TextItem[] = [], moved: TextItem[] = [];
    for (const item of [...items].sort((a, b) => a.start - b.start)) {
      if (item.scene_anchor && kept.some(other => overlaps(other, item))) moved.push(item); else kept.push(item);
    }
    const order = (list: TextItem[]) => items.filter(item => list.includes(item));
    return moved.length ? [{ ...layer, items: order(kept) }, ...moved.map(item => ({ ...layer, id: `${layer.id}-${item.id}`, name: SCENE_LAYER, items: [item] }))]
      : [{ ...layer, items }];
  });
  return changed ? { ...next, layers } : next;
}
