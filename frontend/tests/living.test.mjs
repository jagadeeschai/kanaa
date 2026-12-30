import assert from 'node:assert/strict';
import test from 'node:test';
import { extrasOf, livingChoice, livingSeconds, LIVING_START, removeLiving, setLiving, tapped, withWho } from '../src/timeline/living.ts';
import { asShot } from '../src/editor/hooks/usePreviewCompare.ts';

const REST = { x: 0.5, y: 0.5, scale: 1.4, opacity: 1, rotation: 0 };
const photo = (id, start, out, more = {}) => ({ id, media_id: 5, start, in: 0, out, speed: 1, volume: 1, muted: false, fade_in: 0, fade_out: 0, transform: REST, adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1, gamma: 1, temperature: 1, tint: 1, fade: 0 }, ...more });
const timeline = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [photo('a', 0, 4), photo('b', 4, 3)] }] };
const choice = { move: 'push-in', strength: 1.2, dust: 0.5, mist: 0 };

test('a photo becomes its living video, framed the same, and the track follows its new length', () => {
  const [a, b] = setLiving(timeline, 'a', 5, 90, 6, choice).layers[0].items;
  assert.deepEqual([a.media_id, a.in, a.out, a.transform.scale, b.start], [90, 0, 6, 1.4, 6]);
  assert.deepEqual(a.living, { original_media_id: 5, ...choice });
  assert.deepEqual(livingChoice(a), choice);
  assert.deepEqual(livingChoice(b), LIVING_START);
});

test('another move is made from the photo, and looks made from the old video go', () => {
  const made = setLiving(timeline, 'a', 5, 90, 6, choice);
  made.layers[0].items[0] = { ...made.layers[0].items[0], media_id: 95, night: { original_media_id: 90, original_in: 0, original_out: 6, mood: 'dark' } };
  const again = setLiving(made, 'a', 5, 91, 4, { ...choice, move: 'rise' }).layers[0].items[0];
  assert.deepEqual([again.media_id, again.living.original_media_id, again.living.move, again.night], [91, 5, 'rise', null]);
});

test('a clip that went, or shows another picture by then, is left alone', () => {
  assert.equal(setLiving(timeline, 'gone', 5, 90, 6, choice), timeline);
  assert.equal(setLiving(timeline, 'a', 6, 90, 6, choice), timeline);
});

test('back to the still photo keeps the length; comparing shows the photo', () => {
  const made = setLiving(timeline, 'a', 5, 90, 6, choice);
  const back = removeLiving(made, 'a').layers[0].items[0];
  assert.deepEqual([back.media_id, back.out, back.living], [5, 6, null]);
  const night = { ...made.layers[0].items[0], media_id: 95, night: { original_media_id: 90, original_in: 0, original_out: 6, mood: 'dark' } };
  assert.deepEqual([asShot(night).media_id, asShot(night).out, asShot(night).night], [5, 6, null]);
  assert.equal(asShot(night, (id) => id !== 5).media_id, 90);
  assert.equal(removeLiving(timeline, 'a'), timeline);
});

test('a length is kept to what can be made', () => {
  assert.equal(livingSeconds(photo('x', 0, 0.4)), 1);
  assert.equal(livingSeconds(photo('x', 0, 400)), 60);
});

test('the dust is for the people tapped, and a tap on a mark takes it off', () => {
  const one = tapped([], 0.21239, 0.5);
  assert.deepEqual(one, [[0.212, 0.5]]);
  assert.deepEqual(tapped(tapped(one, 0.8, 1.4), 0.22, 0.51), [[0.8, 1]]);
  const eight = Array.from({ length: 8 }, (_, n) => [n / 10, 0.1]);
  assert.equal(tapped(eight, 0.5, 0.9), eight);
  assert.deepEqual(extrasOf({ to_dust: 'away', who: one }), { to_dust: 'away', who: one });
  assert.deepEqual(extrasOf({ who: one }), {}, 'without dust or light there is nobody to choose');
  assert.equal('who' in withWho({ ...choice, who: one }, []), false);
});
