import test from 'node:test';
import assert from 'node:assert/strict';
import { buildStrip, momentOf, sceneAt, sceneSettle, soundAt, stripSounds } from '../src/timeline/story-strip.ts';

const clip = (id, start, length, extra = {}) => ({ id, media_id: 1, start, in: 0, out: length, speed: 1, ...extra });
const text = (id, start, length, words, extra = {}) => ({ id, start, length, text: words, ...extra });
const sound = (id, start, length, extra = {}) => ({ id, start, in: 0, out: length, speed: 1, volume: 1, muted: false, ...extra });
const film = (...layers) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', items: [clip('a', 0, 4), clip('b', 4, 8, { speed: 2 }), clip('c', 8, 5)] }, ...layers] });

test('scenes keep their real times, speed included', () => {
  const strip = buildStrip(film(), 13);
  assert.deepEqual(strip.scenes.map((s) => [s.id, s.start, s.length]), [['a', 0, 4], ['b', 4, 4], ['c', 8, 5]]);
  assert.equal(sceneAt(strip, 4).id, 'b');
  assert.equal(sceneAt(strip, 99).id, 'c');
});

test('lyrics on two layers read as one line, may cross a scene, and give way to the next', () => {
  const strip = buildStrip(film({ id: 'lyric-titles', kind: 'text', items: [text('l1', 1, 4, 'one\nline'), text('l3', 8, 2, 'three')] }, { id: 'lyrics-answer', kind: 'text', items: [text('l2', 4.5, 3, 'two')] }), 13);
  assert.deepEqual(strip.words.map((w) => [w.id, w.start, w.length, w.text]), [['l1', 1, 3.5, 'one line'], ['l2', 4.5, 3, 'two'], ['l3', 8, 2, 'three']]);
  assert.deepEqual(strip.words.map((w) => w.more.length), [0, 0, 0]);
});

test('a title fills free time; what overlaps the lyrics is listed with them, and nothing is lost', () => {
  const strip = buildStrip(film({ id: 'lyric-titles', kind: 'text', items: [text('l1', 5, 3, 'sung')] },
    { id: 'credits', kind: 'text', items: [text('title', 0, 4, 'Opening'), text('ticker', 0, 13, 'Credits run'), text('arrow', 6, 1, '', { graphic: { kind: 'arrow' } })] }), 13);
  assert.deepEqual(strip.words.map((w) => w.id), ['title', 'l1']);
  assert.deepEqual(strip.words[0].more, [{ id: 'ticker', label: 'Credits run' }]);
  assert.deepEqual(strip.words[1].more.map((m) => m.id), ['ticker', 'arrow']);
});

test('captions are shown when there are no lyrics; hidden layers are not', () => {
  const strip = buildStrip(film({ id: 'c', kind: 'captions', items: [{ id: 'cap', start: 2, length: 1, words: [{ w: 'Good', s: 0 }, { w: 'day', s: 0.4 }] }] }, { id: 'h', kind: 'text', hidden: true, items: [text('x', 9, 1, 'hidden')] }), 13);
  assert.deepEqual(strip.words.map((w) => w.text), ['Good day']);
});

test('opening an item goes past its entrance, and stays put when already on it', () => {
  assert.equal(momentOf({ start: 4, length: 5 }, 6, 0.8), 6);
  assert.equal(momentOf({ start: 4, length: 5 }, 1, 0.8), 4.8);
  assert.equal(momentOf({ start: 4, length: 0.4 }, 1, 0.8), 4.2);
  assert.equal(sceneSettle({ transition_in: { kind: 'crossfade', duration: 1 } }), 0.55);
});

test('tapping the sound opens the voice first, then the music under it; muted sounds are left out', () => {
  const t = film({ id: 'song', kind: 'audio', items: [sound('music', 0, 13), sound('off', 0, 13, { muted: true })] }, { id: 'v', kind: 'audio', volume: 0.5, items: [sound('voice', 2, 3)] });
  assert.equal(soundAt(t, 3, null), 'voice');
  assert.equal(soundAt(t, 3, 'voice'), 'music');
  assert.equal(soundAt(t, 3, 'music'), 'voice');
  assert.equal(soundAt(t, 20, null), null);
  assert.deepEqual(stripSounds(t).map((s) => [s.sound.id, s.volume]), [['music', 1], ['voice', 0.5]]);
});

test('a long graphic under a short title shows where it is free, once, and is still listed with the title', () => {
  const strip = buildStrip(film({ id: 'g', kind: 'text', items: [text('diagram', 1, 12, 'diagram', { graphic: { kind: 'diagram' } }), text('arrow', 0.5, 2, '', { graphic: { kind: 'arrow' } })] }, { id: 't', kind: 'text', items: [text('title', 0.4, 4, 'Opening')] }), 13);
  assert.deepEqual(strip.words.map((w) => [w.id, w.text, +w.start.toFixed(2), +w.length.toFixed(2)]), [['title', 'Opening', 0.4, 4], ['diagram', 'Diagram', 4.4, 8.6]]);
  assert.deepEqual(strip.words[0].more.map((m) => m.id), ['arrow', 'diagram']);
  assert.deepEqual(strip.words[1].more, []);
});
