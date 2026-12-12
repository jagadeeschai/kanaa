import { type Clip, type TextItem, type Timeline } from './model.ts';
import { tokenTime, type Token } from './words.ts';

export const SCENE_STYLES = { 'warm-paper': 'Warm paper', whiteboard: 'Whiteboard', 'dark-band': 'Dark studio' } as const;
export type SceneStyle = keyof typeof SCENE_STYLES;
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
  const nodes = labels.map((label, i) => ({
    id: 'n' + i, label, x: (i + .5) / labels.length, y: .5, w: .63 / labels.length, h: .2,
    shape: 'round' as const, step: action === 'Reveal' ? beat : 0,
  }));
  return { id, start, length, text: labels.join(' · '), style: 'plain', position: 'center', color: '#ffffff', size: 46, scene_anchor: anchor,
    graphic: { kind: 'diagram', style, from: [.5, .5], to: [.5, .5], width: 1, height: 1, line_width: .005,
      diagram_nodes: nodes, step_times: beat ? [0, cue] : [0], spread_step: action === 'Move' ? beat : null,
      diagram_edges: action === 'Connect' ? nodes.slice(1).map((node, i) => ({ source: nodes[i].id, target: node.id, step: beat })) : [] } };
}

/** An authored scene has its own layer so retiming it cannot overlap another item on that layer. */
export function retimeSpokenScenes(next: Timeline): Timeline {
  const clips = next.layers.find(layer => layer.kind === 'video')?.items;
  if (!clips) return next;
  let changed = false;
  const layers = next.layers.map(layer => {
    if (layer.kind !== 'text' || layer.locked || layer.items.length !== 1) return layer;
    const item = layer.items[0], anchor = item.scene_anchor;
    if (!anchor || !item.graphic) return layer;
    const clip = clips.find(c => c.id === anchor.clip_id);
    if (!clip || clip.reverse || clip.ramp || clip.freeze != null || anchor.cue < clip.in || anchor.cue >= clip.out) return layer;
    const { start, length, cue } = sceneTiming(clip, anchor);
    const times = (item.graphic.step_times?.length ?? 0) > 1 ? [0, Math.max(.000001, cue)] : [0];
    if (item.start === start && item.length === length && times.every((t, i) => t === item.graphic!.step_times?.[i])) return layer;
    changed = true;
    return { ...layer, items: [{ ...item, start, length, graphic: { ...item.graphic, step_times: times } }] };
  });
  return changed ? { ...next, layers } : next;
}
