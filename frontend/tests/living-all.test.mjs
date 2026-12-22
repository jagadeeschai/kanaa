import assert from 'node:assert/strict';
import test from 'node:test';
import { applyLivingAll, askedSeconds, HANDLE, LIVING_ALL_START, planLiving } from '../src/timeline/living-all.ts';
import { clipFrames, normalizeTimeline, sameTimeline, updateClip } from '../src/timeline/model.ts';

const transform = (more = {}) => ({ x: 0.5, y: 0.5, scale: 1.2, opacity: 1, rotation: 0, ...more });
const photo = (id, media_id, start, length, more = {}) => ({ id, media_id, start, in: 0, out: length, speed: 1, volume: 1, muted: true, fade_in: 0, fade_out: 0, transform: transform(), adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1, gamma: 1, temperature: 1, tint: 1, fade: 0 }, ...more });
const words = { id: 'lyrics', kind: 'text', items: [{ id: 'w1', start: 20, end: 23 }, { id: 'w2', start: 40.2, end: 44 }] };
// As the owner's lyric video: lengths off the frame grid, slow zooms.
const zoom = transform({ keyframes: { scale: [{ t: 0, v: 1.18 }, { t: 29.07, v: 1.3 }], opacity: [{ t: 0, v: 0 }, { t: 1, v: 1 }] } });
const timeline = (items, layers = [words]) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items }, ...layers] });
const song = timeline([photo('intro', 9, 0, 5.5), photo('a', 1, 5.5, 5), photo('b', 2, 10.5, 29.07, { transform: zoom, enter: { preset: 'fade' }, exit: { preset: 'fade' } }), photo('c', 3, 39.57, 48.58)]);
const pictures = (id) => id < 9;
const facts = (id) => ({ media_id: id, media_type: 'image', width: 1536, height: 1024 });
const beats = Array.from({ length: 200 }, (_, index) => index * 0.52);
const made = (plan, aim = null) => plan.filter((scene) => !scene.skip).map((scene, at) => ({ scene, made: scene.shots.map((_, index) => 100 + at * 20 + index), aim }));
let ids = 0;
const newId = () => `n${(ids += 1)}`;

test('long pictures become several shots on the beat, short ones stay whole, and videos are left out', () => {
  const plan = planLiving(song, pictures, beats, LIVING_ALL_START);
  assert.deepEqual(plan.map((scene) => [scene.clipId, scene.shots.length]), [['a', 1], ['b', 4], ['c', 6]]);
  const moves = plan.flatMap((scene) => scene.shots.map((shot) => shot.move));
  assert.ok(moves.every((move, index) => move !== moves[index - 1]));
  for (const scene of plan) for (const shot of scene.shots.slice(1)) assert.ok(beats.some((beat) => Math.abs(beat - shot.start) <= 1 / 60 + 1e-3));
  for (const shot of plan.flatMap((scene) => scene.shots)) assert.ok(shot.end - shot.start >= 4.5 && shot.end - shot.start <= 12);
});

test('nothing else moves, by not even a frame', () => {
  const plan = planLiving(song, pictures, beats, LIVING_ALL_START);
  const { timeline: next, done } = applyLivingAll(song, made(plan), LIVING_ALL_START, facts, newId);
  assert.equal(done, 3);
  assert.deepEqual(next.layers[1], song.layers[1]);
  const items = normalizeTimeline(next).layers[0].items;  // As it is after closing and opening the project.
  let frame = 0;
  for (const clip of items) { const [first, count] = clipFrames(clip, 30); assert.equal(first, frame); frame += count; }
  const [first, count] = clipFrames(song.layers[0].items.at(-1), 30);
  assert.equal(frame, first + count);
  for (const id of ['intro', 'a', 'b', 'c']) assert.equal(items.find((clip) => clip.id === id).start.toFixed(6), song.layers[0].items.find((clip) => clip.id === id).start.toFixed(6));
});

test('each shot has footage to spare at both ends, and the old zoom goes while a fade stays', () => {
  const plan = planLiving(song, pictures, beats, LIVING_ALL_START);
  const items = applyLivingAll(song, made(plan), LIVING_ALL_START, facts, newId).timeline.layers[0].items;
  const shots = items.filter((clip) => clip.living?.original_media_id === 2);
  shots.forEach((clip, index) => { assert.equal(clip.in, HANDLE); assert.ok(askedSeconds(plan[1].shots[index]) - clip.out > 0.5); });
  assert.deepEqual(Object.keys(shots[0].transform.keyframes), ['opacity']);
  assert.deepEqual(shots.map((clip) => Boolean(clip.enter)), [true, false, false, false]);
  assert.deepEqual(shots.map((clip) => Boolean(clip.exit)), [false, false, false, true]);
  assert.deepEqual(shots.map((clip) => clip.transition_in?.kind ?? null), [null, 'crossfade', 'crossfade', 'crossfade']);
});

test('a nearer shot goes to the people and never shows past the edge', () => {
  const plan = planLiving(song, pictures, beats, LIVING_ALL_START);
  for (const aim of [{ x: 0.3, y: 0.4 }, { x: 0.02, y: 0.98 }, null]) {
    const near = applyLivingAll(song, made(plan, aim), LIVING_ALL_START, facts, newId).timeline.layers[0].items.filter((clip) => clip.living?.original_media_id === 2)[1];
    const [w, h] = [(1080 * 1.5 * near.transform.scale) / 1920, near.transform.scale];
    assert.ok(near.transform.scale > 1.5);
    assert.ok(near.transform.x - w / 2 <= 1e-3 && near.transform.x + w / 2 >= 1 - 1e-3 && near.transform.y - h / 2 <= 1e-3 && near.transform.y + h / 2 >= 1 - 1e-3);
    if (aim?.x === 0.3) assert.ok(near.transform.x > 0.6);
  }
});

test('what should stay as it is says why, and a scene changed meanwhile is left alone', () => {
  const living = { original_media_id: 1, move: 'push-in', strength: 1, dust: 0, mist: 0 };
  const front = { id: 'front', kind: 'video', items: [photo('f', 2, 10.5, 29.07, { cutout: 'remove' })] };
  const mixed = timeline([photo('a', 50, 0, 8, { living }), photo('p', 4, 8, 6, { popout: {} }), photo('b', 2, 14, 20)], [front]);
  const plan = planLiving(mixed, pictures, [], LIVING_ALL_START);
  assert.deepEqual(plan.map((scene) => Boolean(scene.skip)), [true, true, true]);
  assert.equal(planLiving(mixed, pictures, [], { ...LIVING_ALL_START, redo: true })[0].shots.length, 1);
  const whole = planLiving(song, pictures, beats, LIVING_ALL_START);
  const edited = { ...song, layers: [{ ...song.layers[0], items: song.layers[0].items.filter((clip) => clip.id !== 'a') }, words] };
  assert.deepEqual((({ done, changed }) => [done, changed])(applyLivingAll(edited, made(whole), LIVING_ALL_START, facts, newId)), [2, 1]);
});

test('a save read back is not taken for a change made outside, which would break Undo', () => {
  const plan = planLiving(song, pictures, beats, LIVING_ALL_START);
  const next = applyLivingAll(song, made(plan), LIVING_ALL_START, facts, newId).timeline;
  assert.notDeepEqual(normalizeTimeline(next), next);  // The starts differ by less than a millionth...
  assert.ok(sameTimeline(JSON.parse(JSON.stringify(next)), next));  // ...which is not a change.
  assert.ok(!sameTimeline(updateClip(next, 'b', { muted: false }), next));
});
