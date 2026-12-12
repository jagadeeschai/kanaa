import assert from 'node:assert/strict';
import test from 'node:test';
import { sceneFromAnchor, retimeSpokenScenes } from '../src/timeline/spokenScene.ts';
import { diagramState, diagramStates } from '../src/timeline/diagram.ts';

const clip = { id: 'voice', start: 2, in: 3, out: 10, speed: 2 };
const anchor = { clip_id: clip.id, from: 5, cue: 6, to: 6.5 };
for (const action of ['Reveal', 'Move', 'Connect']) {
  test(action + ' finishes inside a short phrase at double speed', () => {
    const item = sceneFromAnchor(clip, anchor, ['A', 'B'], 'warm-paper', action, 'scene');
    assert.deepEqual(item.graphic.step_times, [0, .5]);
    assert.equal(item.start, 3); assert.equal(item.length, .75);
    const table = diagramStates(item);
    assert.equal(table[diagramState(item, .499)][0], 0);
    assert.deepEqual(table[diagramState(item, .72)], [1, 9, -1]);
    const moved = retimeSpokenScenes({ layers: [{ kind: 'video', items: [{ ...clip, start: 4, speed: 1 }] },
      { kind: 'text', items: [item] }] }).layers[1].items[0];
    assert.equal(moved.start, 6); assert.equal(moved.length, 1.5);
    assert.deepEqual(moved.graphic.step_times, [0, 1]);
  });
}

test('scenes share one layer, and one that comes to overlap its neighbour moves to a layer of its own', async () => {
  const { placeScene } = await import('../src/timeline/spokenScene.ts');
  let ids = 0;
  const newId = () => 'L' + ++ids;
  const voice = { id: 'voice', start: 0, in: 0, out: 20, speed: 1 };
  const first = sceneFromAnchor(voice, { clip_id: 'voice', from: 1, cue: 1.5, to: 3 }, ['A'], 'cards', 'Reveal', 'one');
  const second = sceneFromAnchor(voice, { clip_id: 'voice', from: 5, cue: 5.5, to: 7 }, ['B'], 'cards', 'Reveal', 'two');
  let timeline = { layers: [{ kind: 'video', items: [voice] }] };
  timeline = placeScene(placeScene(timeline, first, newId), second, newId);
  assert.equal(timeline.layers.length, 2);
  assert.deepEqual(timeline.layers[1].items.map(item => item.id), ['one', 'two']);
  // The voice slowed to half speed: the second scene now starts at 10 s and the first ends at 6 s, still apart.
  const slow = retimeSpokenScenes({ ...timeline, layers: [{ kind: 'video', items: [{ ...voice, speed: .5 }] }, timeline.layers[1]] });
  assert.equal(slow.layers.length, 2);
  // A scene made longer than the gap: it overlaps, so it moves up to a layer of its own.
  const long = { ...first, scene_anchor: { ...first.scene_anchor, to: 6 } };
  const crowded = retimeSpokenScenes({ ...timeline, layers: [timeline.layers[0], { ...timeline.layers[1], items: [long, second] }] });
  assert.equal(crowded.layers.length, 3);
  for (const layer of crowded.layers.slice(1)) assert.equal(layer.items.length, 1);
});
