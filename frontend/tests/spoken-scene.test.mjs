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
