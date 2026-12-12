import test from 'node:test';
import assert from 'node:assert/strict';
import { compareIdeas, placeComparison } from '../src/timeline/compareIdeas.ts';

const source = { id: 'idea', text: 'Context', start: 1, length: 6, style: 'plain', position: 'center', color: '#fff', size: 40,
  graphic: { kind: 'diagram', style: 'cards', step_times: [0, 1], diagram_nodes: [{ id: 'n', label: 'river' }, { id: 'o', label: 'bank' }] } };
const clip = { id: 'voice', start: 0, in: 0, out: 10, speed: 1 };
const anchor = { clip_id: 'voice', from: 2, cue: 3, to: 4 };

test('the comparison lasts as long as the diagram, through its anchor', () => {
  const item = compareIdeas(source, { n: 'savings' }, clip, anchor, 'c');
  assert.equal(item.start, 2);
  assert.equal(item.length, 5);           // To the diagram's end at 7, not the passage's at 4.
  assert.equal(item.scene_anchor.to, 7);
  assert.deepEqual(item.graphic.step_times, [0, 1]);
  assert.equal(item.enter.preset, 'fade');
});

test('the diagram fades out under the comparison instead of being covered', () => {
  const timeline = { layers: [{ kind: 'video', items: [clip] }, { kind: 'text', id: 't', items: [source] }] };
  const item = compareIdeas(source, { n: 'savings' }, clip, anchor, 'c');
  const next = placeComparison(timeline, 'idea', item, 'layer');
  const [diagram] = next.layers[1].items;
  assert.ok(Math.abs(diagram.length - 1.3) < 1e-9);       // Until 0.3 s into the comparison.
  assert.deepEqual(diagram.exit, { preset: 'fade', duration: .3 });
  assert.equal(next.layers[2].items[0].id, 'c');
  assert.equal(timeline.layers[1].items[0], source);  // The original timeline is untouched, so one Undo restores it.
});

test('a diagram starting with the comparison is replaced by it', () => {
  const late = { ...source, start: 2 };
  const timeline = { layers: [{ kind: 'video', items: [clip] }, { kind: 'text', id: 't', items: [late] }] };
  const next = placeComparison(timeline, 'idea', compareIdeas(late, { n: 'x' }, clip, anchor, 'c'), 'layer');
  assert.deepEqual(next.layers[1].items, []);
});
