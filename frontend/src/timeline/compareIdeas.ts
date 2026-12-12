import type { Clip, TextItem, Timeline } from './model.ts';
import { sceneTiming, type SceneAnchor } from './spokenScene.ts';

export function compareIdeas(source: TextItem, replacements: Record<string, string>, clip: Clip, anchor: SceneAnchor, id: string): TextItem {
  const graphic = source.graphic;
  if (graphic?.kind !== 'diagram' || !graphic.diagram_nodes?.length) throw new Error('Select a diagram first.');
  const changed: Record<string, string> = Object.create(null);
  for (const [key, value] of Object.entries(replacements)) {
    const node = graphic.diagram_nodes.find(n => n.id === key);
    if (!node || !value.trim() || value.trim().length > 60) throw new Error('Enter a label of 1–60 characters for each changed box.');
    if (node.label !== value.trim()) changed[key] = value.trim();
  }
  if (!Object.keys(changed).length) throw new Error('Change a label on the right to compare.');
  const { start, length, cue } = sceneTiming(clip, anchor);
  return { id, text: source.text, size: source.size, style: 'plain', position: 'center', color: source.color,
    start, length, scene_anchor: anchor, graphic: { ...graphic, width: 1, height: 1, to: [.5, .5],
      comparison_labels: changed, step_times: cue > 0 ? [0, cue] : [0] } };
}

/** Keep the source diagram intact and composite the reviewed comparison above it. */
export function placeComparison(timeline: Timeline, sourceId: string, item: TextItem, layerId: string): Timeline {
  const index = timeline.layers.findIndex(layer => layer.kind === 'text' && layer.items.some(text => text.id === sourceId));
  if (index < 0) return timeline;
  const layers = [...timeline.layers];
  const layer = layers[index];
  const original = layer.kind === 'text' && layer.items.find(text => text.id === sourceId);
  if (layer.kind === 'text' && original && Object.keys(original.graphic?.comparison_labels ?? {}).length && !layer.locked) {
    const others = layer.items.filter(text => text.id !== sourceId);
    if (!others.some(text => text.start < item.start + item.length && item.start < text.start + text.length)) {
      layers[index] = { ...layer, items: [...others, { ...item, id: sourceId }].sort((a, b) => a.start - b.start) };
      return { ...timeline, layers };
    }
    layers[index] = { ...layer, items: others };
  }
  layers.splice(index + 1, 0, { id: layerId, kind: 'text', name: 'Comparison', items: [item] });
  return { ...timeline, layers };
}
