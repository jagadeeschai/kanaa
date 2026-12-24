import assert from 'node:assert/strict';
import test from 'node:test';
import { forget, hearingOf, linesToCheck, settleLine, tapped } from '../src/timeline/check-lines.ts';

const REST = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0, keyframes: {} };
const line = (id, start, ask = false, length = 3) => ({ id, start, length, text: `வரி ${id}`, style: 'shadow', position: 'bottom', color: '#ffffff', size: 40, own: ask ? ['size', 'ask:timing'] : ['size'] });
const film = (lines, song = {}) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', magnetic: true, items: [{ id: 's', media_id: 1, start: 0, in: 0, out: 100, speed: 1, transform: REST }] },
  { id: 'lyric-titles', kind: 'text', items: lines },
  { id: 'song', kind: 'audio', items: [{ id: 'a', asset_id: 'f'.repeat(32), name: 'song', start: 10, in: 0, out: 60, speed: 1, volume: 1, ...song }] }] });
const starts = (timeline) => timeline.layers[1].items.map((item) => item.start);
const id = () => 'new';

test('only the lines with a note are asked about, and only with a song to hear', () => {
  const timeline = film([line('a', 12), line('b', 20, true), line('c', 30)]);
  assert.deepEqual(linesToCheck(timeline).map((each) => each.id), ['b']);
  assert.deepEqual(linesToCheck({ ...timeline, layers: timeline.layers.slice(0, 2) }), []);
});

test('it is heard from the line before, or a few seconds ahead, until the next one that is sure', () => {
  const timeline = film([line('a', 18), line('b', 20, true), line('c', 30, true)]);
  const near = hearingOf(timeline, 'b'), far = hearingOf(timeline, 'c');
  assert.deepEqual([near.from, near.until, near.before.id, near.after.id], [18, 60, 'a', 'c']);
  assert.deepEqual([far.earliest, far.from, far.until, far.after], [20, 26, 70, null]);
  assert.equal(hearingOf(film([line('a', 18), line('b', 20, true), line('c', 30, true), line('d', 38)]), 'b').until, 39.5);
  assert.equal(hearingOf(film([line('a', 10.5, true)]), 'a').from, 10);
});

test('a tap moves the line a touch earlier than the finger, and its note goes', () => {
  const next = settleLine(film([line('a', 12), line('b', 20, true), line('c', 30)]), 'b', 22.12, id);
  assert.deepEqual(starts(next), [12, 22, 30]);
  assert.deepEqual(next.layers[1].items[1].own, ['size']);
  assert.deepEqual(linesToCheck(next), []);
});

test('a line that is right stays where it is', () => {
  const next = settleLine(film([line('a', 12), line('b', 20, true)]), 'b', null, id);
  assert.deepEqual([starts(next), linesToCheck(next).length], [[12, 20], 0]);
});

test('it never passes a neighbour that is right, and those waiting to be checked make room', () => {
  const timeline = film([line('a', 12), line('b', 20, true, 1), line('c', 22, true, 1), line('d', 30)]);
  assert.deepEqual(tapped(timeline, 'b', 5), [{ id: 'b', at: 12.4 }]);
  assert.deepEqual(tapped(timeline, 'b', 40), [{ id: 'b', at: 29.2 }, { id: 'c', at: 29.6 }]);
  const next = settleLine(timeline, 'b', 24.12, id);
  assert.deepEqual(starts(next), [12, 24, 24.4, 30]);
  assert.deepEqual(linesToCheck(next).map((each) => each.id), ['c']);
});

test('notes can be taken away without moving anything', () => {
  const timeline = film([line('a', 12, true), line('b', 20, true)]);
  assert.deepEqual([linesToCheck(forget(timeline, ['a'])).length, starts(forget(timeline, ['a']))], [1, [12, 20]]);
});
