import { test } from 'node:test';
import assert from 'node:assert/strict';
import { shutterTaps, SHUTTER } from '../src/timeline/shutter.ts';

test('a still or slow item is drawn once', () => {
  assert.deepEqual(shutterTaps(() => [0.5, 0.5, 1], 1920, 1080), [0]);
  // 0.001 of the width a frame is about 1 pixel while the shutter is open: kept sharp.
  assert.deepEqual(shutterTaps((offset) => [0.5 + 0.001 * offset, 0.5, 1], 1920, 1080), [0]);
});

test('a fast slide is sampled about every 2 pixels across half a frame, centred on it', () => {
  // 20 px a frame: 10 px while the shutter is open, so 6 samples.
  const taps = shutterTaps((offset) => [0.5 + (20 / 1920) * offset, 0.5, 1], 1920, 1080);
  assert.equal(taps.length, 6);
  assert.ok(Math.abs(taps[0] + taps[taps.length - 1]) < 1e-9);
  assert.ok(taps.every((t) => Math.abs(t) < SHUTTER / 2));
});

test('growing counts as moving, and the samples stop at 16', () => {
  assert.ok(shutterTaps((offset) => [0.5, 0.5, 1 + 0.05 * offset], 1920, 1080).length > 1);
  assert.equal(shutterTaps((offset) => [0.5 + offset, 0.5, 1], 1920, 1080).length, 16);
});
