import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { bakeCamera, cameraPreset, depthName } from '../src/timeline/camera.ts';
import { playingTimeline } from '../src/timeline/effects.ts';

// Written by tools/camera_fixture.py from camera.py's bake: the preview must move every layer as the export does.
const cases = JSON.parse(readFileSync(new URL('./camera-cases.json', import.meta.url), 'utf8'));

const near = (actual, expected, where) => {
  if (typeof expected === 'number') { assert.ok(Math.abs(actual - expected) < 2.5e-6, `${where}: ${actual} != ${expected}`); return; }
  if (Array.isArray(expected)) { assert.equal(actual.length, expected.length, `${where}: length`); expected.forEach((value, i) => near(actual[i], value, `${where}[${i}]`)); return; }
  if (expected && typeof expected === 'object') { for (const [key, value] of Object.entries(expected)) near(actual?.[key], value, `${where}.${key}`); return; }
  assert.equal(actual, expected, where);
};

test('bakes every layer as camera.py does', () => {
  cases.forEach(({ timeline, baked }, number) => {
    const ours = bakeCamera(timeline);
    assert.equal(ours.camera, null);
    for (const layer of ours.layers) layer.items.forEach((item, index) => {
      const expected = baked[layer.id][index];
      const transform = item.transform ?? {};
      for (const [key, value] of Object.entries(expected)) {
        if (key !== 'keyframes') { near(transform[key], value, `case ${number} ${item.id}.${key}`); continue; }
        for (const [prop, keys] of Object.entries(value)) near(transform.keyframes[prop].map((k) => ({ t: k.t, v: k.v, ease: k.ease ?? 'linear' })), keys.map((k) => ({ t: k.t, v: k.v, ease: k.ease ?? 'linear' })), `case ${number} ${item.id}.${prop}`);
        assert.deepEqual(Object.keys(transform.keyframes ?? {}).sort(), Object.keys(value).sort(), `case ${number} ${item.id} keyed`);
      }
    });
  });
});

test('the timeline as it plays has the camera made into moves', () => {
  const played = playingTimeline(cases[0].timeline);
  assert.equal(played.camera, null);
  assert.ok(played.layers[0].items[0].transform.keyframes.scale.length >= 2);
});

test('one-click moves match camera.py', () => {
  assert.deepEqual(cameraPreset('drift', 20, [1, 6, 12.5]).keyframes.x.map((k) => [k.t, k.v > 0]), [[0, false], [6, true], [12.5, false], [20, true]]);
  assert.equal(cameraPreset('off', 20), null);
  assert.equal(cameraPreset('push', 10).keyframes.zoom[1].v, 1.12);
});

test('depth names', () => {
  assert.equal(depthName(undefined), 'main');
  assert.equal(depthName(2.2), 'back');
  assert.equal(depthName(0.5), 'near');
});
