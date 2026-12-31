import test from 'node:test';
import assert from 'node:assert/strict';
import { allLyrics, changeWords, entranceOf, flowerOf, isBehindPerson, LETTERS, lettersOf, placeOf, setBehindPerson, setEntrance, setLetters, setPlace, setSungLight } from '../src/timeline/simple-words.ts';

const move = (x, y) => ({ x, y, scale: 0.68, opacity: 1, rotation: 0, keyframes: { x: [{ t: 0, v: 0.5 }, { t: 0.534, v: x }], y: [{ t: 0, v: 0.5 }, { t: 0.534, v: y }] } });
const line = (id, start, length = 4, more = {}) => ({ id, start, length, text: 'வா வா வெண்ணிலவே', style: 'shadow', position: 'bottom', color: '#fff7e8', size: 44, enter: { preset: 'particle-form', duration: 0.5 }, transform: move(0.72, 0.32), own: ['transform'], ...more });
const clip = (id, start) => ({ id, media_id: 1, start, in: 0, out: 5, speed: 1, adjust: {}, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 } });
const song = (extra = []) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [clip('a', 0), clip('b', 5), clip('c', 10)] },
  { id: 'lyric-titles', kind: 'text', style: { enter: { preset: 'particle-form', duration: 0.5 }, size: 44 }, items: [line('l1', 1), line('l3', 8)] },
  { id: 'lyrics-answer', kind: 'text', items: [line('l2', 4), line('l4', 12, 1.2)] }, ...extra] });
const ids = ['l1', 'l2', 'l3', 'l4'];
const get = (timeline, id) => timeline.layers.flatMap((layer) => layer.items).find((item) => item.id === id);
let n = 0; const newId = () => `new-${n += 1}`;

test('all lyrics are both layers, in time order', () => {
  assert.deepEqual(allLyrics(song()).map((item) => item.id), ids);
});

test('an entrance reaches every line, fits short ones, and stops the old way in', () => {
  const next = setEntrance(song(), ids, 'rise');
  for (const id of ids) {
    const text = get(next, id);
    assert.equal(entranceOf(text), 'rise');
    assert.equal(text.exit.preset, 'fade');
    assert.deepEqual([text.transform.x, text.transform.y, text.transform.keyframes], [0.72, 0.32, {}]);
  }
  assert.equal(get(next, 'l1').enter.duration, 0.8);
  assert.equal(get(next, 'l4').enter.duration, 0.4);
  assert.equal(next.layers[1].style.enter.preset, 'word-rise');  // Lines added later match.
});

test('only one line changes when only one is asked for, and it keeps its choice', () => {
  const next = setEntrance(song(), ['l1'], 'mist');
  assert.equal(entranceOf(get(next, 'l1')), 'mist');
  assert.equal(entranceOf(get(next, 'l3')), null);
  assert.ok(get(next, 'l1').own.includes('enter'));
  assert.equal(next.layers[1].style.enter.preset, 'particle-form');
});

test('a move that goes on through the line is kept', () => {
  const start = song();
  start.layers[1].items[0].transform.keyframes.y = [{ t: 0, v: 0.5 }, { t: 3.5, v: 0.3 }];
  assert.equal(get(setEntrance(start, ['l1'], 'softly'), 'l1').transform.keyframes.y.length, 2);
});

test('every letter style is recognised again, and leaves nothing of the last one', () => {
  let next = song();
  for (const { id } of [...LETTERS, LETTERS[0]]) { next = setLetters(next, ids, id); assert.ok(ids.every((line) => lettersOf(get(next, line)) === id), id); }
  assert.deepEqual([get(next, 'l1').fill, get(next, 'l1').depth, get(next, 'l1').band_color], [null, null, null]);
});

test('a place is where the words really go, whatever moved them before', () => {
  assert.equal(placeOf(get(song(), 'l1')), null);  // To one side.
  for (const place of ['top', 'center', 'bottom']) {
    const text = get(setPlace(song(), ids, place), 'l2');
    assert.equal(placeOf(text), place);
    assert.deepEqual(text.transform.keyframes, {});
    assert.equal(text.transform.scale, 0.68);
  }
  // The words' lower edge keeps the 8% margin at any size.
  assert.ok(Math.abs(get(setPlace(song(), ids, 'bottom'), 'l1').transform.y + 0.42 * 0.68 - 0.92) < 0.001);
});

test('at the bottom, lines stay clear of credits running there', () => {
  const ticker = { id: 't', kind: 'text', items: [{ ...line('credit', 2, 3), position: 'center', transform: { x: 1.4, y: 0.94, scale: 1, opacity: 1, rotation: 0 } }] };
  const plain = get(setPlace(song(), ids, 'bottom'), 'l3').transform.y, raised = get(setPlace(song([ticker]), ids, 'bottom'), 'l3').transform.y;
  assert.ok(plain - raised > 0.05);
});

test('behind the person covers every picture the line is on, and only while it shows', () => {
  const next = setBehindPerson(song(), 'l2', true, newId);
  const cover = next.layers[3];
  assert.equal(cover.name, 'Person');
  assert.deepEqual(cover.items.map((item) => [item.start, item.in, item.out, item.cutout]), [[4, 4, 5, 'remove'], [5, 0, 3, 'remove']]);
  assert.ok(isBehindPerson(next, get(next, 'l2')) && !isBehindPerson(next, get(next, 'l4')));
  assert.equal(next.layers[0].items.length, 3);  // The pictures themselves are not cut.
  const both = setBehindPerson(next, 'l4', true, newId);
  assert.equal(both.layers.length, next.layers.length);
  const off = setBehindPerson(both, 'l2', false, newId);
  assert.ok(!isBehindPerson(off, get(off, 'l2')) && isBehindPerson(off, get(off, 'l4')));
  assert.equal(setBehindPerson(off, 'l4', false, newId).layers.length, song().layers.length);
});

test('lighting up as sung goes on and off for every line', () => {
  const on = setSungLight(song(), ids, true);
  assert.ok(ids.every((id) => get(on, id).karaoke.words.length === 3));
  assert.ok(ids.every((id) => !get(setSungLight(on, ids, false), id).karaoke));
});

test('gold letters stay gold while words light up, and go back to gold leaf after', () => {
  const on = setSungLight(setLetters(song(), ids, 'gold'), ids, true);
  assert.deepEqual([get(on, 'l1').fill, lettersOf(get(on, 'l1')), get(on, 'l1').karaoke.color], [null, 'gold', '#ffffff']);
  assert.equal(lettersOf(get(setLetters(on, ids, 'rose'), 'l2')), 'rose');
  assert.equal(get(setSungLight(on, ids, false), 'l1').fill.kind, 'gold');
});

test('a line out of broken glass breaks again as it leaves', () => {
  const text = get(setEntrance(song(), ids, 'glass'), 'l1');
  assert.deepEqual([entranceOf(text), text.enter.preset, text.exit.preset], ['glass', 'shatter', 'shatter']);
});

test('a line written in light gets half its time for the pen, and goes softly', () => {
  const timeline = { layers: [{ id: 'words', kind: 'text', role: 'lyrics', items: [{ id: 'a', start: 0, length: 3, text: 'வா', size: 40, color: '#ffffff', style: 'shadow', position: 'bottom' }, { id: 'b', start: 4, length: 9, text: 'வா', size: 40, color: '#ffffff', style: 'shadow', position: 'bottom' }] }] };
  const [short, long] = setEntrance(timeline, ['a', 'b'], 'light').layers[0].items;
  assert.deepEqual([entranceOf(short), short.enter, short.exit.preset], ['light', { preset: 'light-write', duration: 1.5 }, 'fade']);
  assert.equal(long.enter.duration, 2);
});

test('liquid gold goes softly, and flowers blow away as they came', () => {
  const gold = get(setEntrance(song(), ids, 'gold'), 'l1'), flowers = get(setEntrance(song(), ids, 'flowers', 'jasmine'), 'l1');
  assert.deepEqual([entranceOf(gold), gold.enter.preset, gold.exit.preset], ['gold', 'molten-gold', 'fade']);
  assert.deepEqual([entranceOf(flowers), flowerOf(flowers), flowers.enter.preset, flowers.exit.preset], ['flowers', 'jasmine', 'jasmine', 'jasmine']);
  assert.equal(flowerOf(gold), null);
  assert.equal(entranceOf(get(setEntrance(song(), ids, 'lightning'), 'l1')), 'lightning');
  assert.equal(flowerOf(get(setEntrance(song(), ids, 'flowers'), 'l1')), 'marigold');
});

test('painted wood gives every line its board, the words their paints, and keeps colours chosen before', () => {
  const next = setEntrance(song(), ids, 'wood'), line = get(next, 'l1');
  assert.deepEqual([line.enter.preset, line.exit, entranceOf(line)], ['wood', { preset: 'wood', duration: 0.3 }, 'wood']);
  assert.ok(line.word_colors.length > 3);
  const own = changeWords(next, ids, () => ({ word_colors: ['#ff0000'] }));
  assert.deepEqual(get(setEntrance(own, ids, 'wood'), 'l1').word_colors, ['#ff0000']);
});
