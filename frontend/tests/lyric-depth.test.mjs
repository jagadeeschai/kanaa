import test from 'node:test';
import assert from 'node:assert/strict';
import { deepLyrics, landDepth, removeDepth } from '../src/timeline/lyric-depth.ts';
import { MAX_VIDEO_LAYERS } from '../src/timeline/model.ts';
import { isBehindPerson } from '../src/timeline/simple-words.ts';
import { applyFeel } from '../src/timeline/simple-feel.ts';

const line = (id, start, length = 3) => ({ id, start, length, text: 'வா வா', style: 'shadow', position: 'bottom', color: '#fff7e8', size: 44, enter: { preset: 'particle-form', duration: 0.5 }, exit: null, own: ['color'],
  transform: { x: 0.7, y: 0.3, scale: 0.7, opacity: 1, rotation: 0, keyframes: { x: [{ t: 0, v: 0.5 }, { t: 0.5, v: 0.7 }] } } });
const clip = (id, start) => ({ id, media_id: 1, start, in: 1, out: 6, speed: 1, adjust: {}, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 } });
const song = () => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [clip('a', 0), clip('b', 5)] },
  { id: 'lyric-titles', kind: 'text', items: [line('l1', 1), line('l3', 6)] }, { id: 'lyrics-answer', kind: 'text', items: [line('l2', 3.5, 2)] }] });
const plan = (id, way, more = {}) => ({ id, way, x: 0.3, y: 0.4, scale: 0.7, arrive: 0.4, from_x: way === 'behind' ? 0.6 : null, until: null, ...more });
const get = (timeline, id) => timeline.layers.flatMap((layer) => layer.items).find((item) => item.id === id);
let n = 0; const newId = () => `new-${n += 1}`;

test('one line comes from behind somebody cut out in front of it, the next from the front', () => {
  const done = landDepth(song(), song(), [plan('l1', 'behind'), plan('l2', 'front')], newId);
  assert.deepEqual([done.behind, done.front, done.left], [1, 1, 0]);
  const [behind, front] = [get(done.timeline, 'l1'), get(done.timeline, 'l2')];
  assert.ok(isBehindPerson(done.timeline, behind) && !isBehindPerson(done.timeline, front));
  assert.equal(behind.transform.keyframes.x[0].v, 0.6);  // From the person to its place.
  assert.equal(behind.transform.keyframes.x.at(-1).v, 0.3);
  assert.ok(behind.transform.keyframes.scale[0].v < 0.1 && behind.transform.keyframes.scale[1].t === 0.4);
  assert.equal(front.enter.preset, 'fly-through');
  assert.equal(front.exit.preset, 'fly-through');
  for (const text of [behind, front]) assert.deepEqual([text.text, text.start, text.color, text.position], ['வா வா', get(song(), text.id).start, '#fff7e8', 'center']);
  assert.equal(deepLyrics(done.timeline).length, 2);
});

test('keys never go backwards on a very short line', () => {
  const short = song(); short.layers[2].items[0].length = 0.6;
  const text = get(landDepth(short, short, [plan('l2', 'behind', { arrive: 0.15 })], newId).timeline, 'l2');
  const times = text.transform.keyframes.scale.map((key) => key.t);
  assert.deepEqual(times, [...times].sort((a, b) => a - b));
  assert.ok(text.enter.duration + text.exit.duration <= 0.6);
});

test('the people in front go with their picture, not into the next one', () => {
  const { timeline } = landDepth(song(), song(), [plan('l2', 'behind', { until: 4.6, joins: 0.3 })], newId);
  const cover = timeline.layers.find((layer) => layer.name === 'Person').items;
  assert.deepEqual(cover.map((item) => [item.start, item.in, item.out]), [[3.5, 4.5, 5.6]]);
  assert.deepEqual(cover[0].enter, { preset: 'fade', duration: 0.3 });
});

test('off puts every line back, keeps what was changed since, and takes the people away', () => {
  const before = song();
  let { timeline } = landDepth(before, before, [plan('l1', 'behind'), plan('l2', 'front'), plan('l3', 'behind')], newId);
  assert.deepEqual(removeDepth(timeline, ['l1', 'l2', 'l3'], newId).layers.map((layer) => layer.id), before.layers.map((layer) => layer.id));
  timeline = { ...timeline, layers: timeline.layers.map((layer) => (layer.id !== 'lyric-titles' ? layer : { ...layer, items: layer.items.map((item) => ({ ...item, color: '#ff0000', own: [...item.own, 'size'] })) })) };
  const back = get(removeDepth(timeline, ['l1', 'l2', 'l3'], newId), 'l1'), was = get(before, 'l1');
  assert.deepEqual([back.transform, back.enter, back.exit, back.position, back.lyric_depth], [was.transform, was.enter, null, 'bottom', null]);
  assert.deepEqual([back.color, back.own], ['#ff0000', ['color', 'size']]);
});

test('doing it again starts from the lines as they were, not from the last time', () => {
  const first = landDepth(song(), song(), [plan('l1', 'behind')], newId).timeline;
  const second = landDepth(first, first, [plan('l1', 'front')], newId).timeline;
  assert.equal(get(second, 'l1').lyric_depth.before.enter.preset, 'particle-form');
  assert.ok(!second.layers.some((layer) => layer.name === 'Person'));
});

test('a line moved or rewritten while Kanaa looked is left alone, and so is one that is gone', () => {
  const now = song(); now.layers[1].items[0].start = 1.5; now.layers[1].items.pop();
  const done = landDepth(now, song(), [plan('l1', 'front'), plan('l3', 'front'), plan('l2', 'front')], newId);
  assert.deepEqual([done.front, done.left], [1, 2]);
  assert.equal(get(done.timeline, 'l1').lyric_depth, undefined);
});

test('with no layer to spare a line comes from the front instead', () => {
  const full = song();
  for (let i = 0; i < MAX_VIDEO_LAYERS; i += 1) full.layers.push({ id: `v${i}`, kind: 'video', items: [] });
  const done = landDepth(full, full, [plan('l1', 'behind')], newId);
  assert.deepEqual([done.behind, done.front], [0, 1]);
  assert.equal(get(done.timeline, 'l1').enter.preset, 'fly-through');
});

test('a feel chosen afterwards leaves the way these lyrics come', () => {
  const deep = landDepth(song(), song(), [plan('l1', 'behind'), plan('l2', 'front'), plan('l3', 'front')], newId).timeline;
  assert.deepEqual(deepLyrics(applyFeel(deep, 'calm').timeline).map((item) => item.enter), deepLyrics(deep).map((item) => item.enter));
});
