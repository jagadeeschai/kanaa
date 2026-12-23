import test from 'node:test';
import assert from 'node:assert/strict';
import { applyFeel, feelMoves, FEELS, landMoves, markMine, movesTake } from '../src/timeline/simple-feel.ts';
import { changeSong, songEndsEarly, songOf, songVolume } from '../src/timeline/simple-song.ts';
import { fileSize, sizeText, showings, statusRange } from '../src/timeline/simple-finish.ts';
import { entranceOf, setEntrance } from '../src/timeline/simple-words.ts';
import { applyLayerStyles, mainLayer } from '../src/timeline/model.ts';

let n = 0; const newId = () => `n${n++}`;
const clip = (id, media_id, start, more = {}) => ({ id, media_id, start, in: 0, out: 5, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 }, ...more });
const line = (id, start, text = id) => ({ id, text, start, length: 3, enter: { preset: 'particle-form', duration: 0.5 }, exit: null, transform: { x: 0.5, y: 0.8, scale: 1, opacity: 1, rotation: 0 } });
const sound = (id, more = {}) => ({ id, asset_id: 'old', start: 0, in: 0, out: 25, speed: 1, volume: 0.8, muted: false, fade_in: 0, fade_out: 0, duck: false, name: 'Old song', source_length: 40, ...more });
const film = (sounds = [sound('s')], format = { width: 1920, height: 1080, fps: 30 }) => ({ version: 2, format, layers: [
  { id: 'main', kind: 'video', magnetic: true, items: [clip('a', 1, 0), clip('b', 1, 5), clip('c', 2, 10), clip('d', 3, 15), clip('e', 4, 20)] },
  { id: 'lyric-titles', kind: 'text', style: { enter: { preset: 'particle-form', duration: 0.5 } }, items: [line('l1', 1), line('l2', 5), line('l3', 9), line('l4', 13), line('l5', 17)] },
  { id: 'song', kind: 'audio', name: 'Song', items: sounds }] });
const texts = (timeline) => timeline.layers.find((layer) => layer.id === 'lyric-titles').items;
const arrivals = (timeline) => mainLayer(timeline).items.map((item) => item.transition_in?.kind ?? null);

test('a feel moves the words and the pictures, and shots of one picture melt into each other', () => {
  const { timeline, kept } = applyFeel(film(), 'romantic');
  assert.equal(timeline.feel, 'romantic'); assert.equal(kept, 0);
  assert.ok(applyLayerStyles(timeline).layers[1].items.every((text) => entranceOf(text) === 'mist'));
  assert.deepEqual(arrivals(timeline), [null, 'cross-blur', 'light-wipe', 'light-wipe', 'light-wipe']);
});

test('what was set for one item alone stays through every feel', () => {
  let timeline = markMine(setEntrance(film(), ['l2'], 'far'), ['l2'], 'mine:enter', true);
  timeline = markMine({ ...timeline, layers: timeline.layers.map((layer) => (layer.id === 'main' ? { ...layer, items: layer.items.map((item) => (item.id === 'd' ? { ...item, transition_in: { kind: 'flash', duration: 0.4 } } : item)) } : layer)) }, ['d'], 'mine:transition_in', true);
  for (const { id, words } of FEELS) {
    const result = applyFeel(timeline, id); timeline = applyLayerStyles(result.timeline);
    assert.equal(result.kept, 2, id);
    assert.deepEqual(texts(timeline).map(entranceOf), [words, 'far', words, words, words], id);
    assert.equal(arrivals(timeline)[3], 'flash');
  }
});

test('once a video has a feel, one item changed in All tools counts as the person’s, all of them changed do not', () => {
  const calm = applyLayerStyles(applyFeel(film(), 'calm').timeline);
  const one = applyFeel(setEntrance(calm, ['l4'], 'rise'), 'grand');
  assert.equal(one.kept, 1); assert.equal(entranceOf(texts(one.timeline)[3]), 'rise');
  const all = applyFeel(setEntrance(calm, ['l1', 'l2', 'l3', 'l4', 'l5'], 'words'), 'grand');
  assert.equal(all.kept, 0); assert.ok(texts(applyLayerStyles(all.timeline)).every((text) => entranceOf(text) === 'far'));
});

test('choosing for the whole video takes the mark off again', () => {
  const marked = markMine(film(), ['l1', 'a'], 'mine:enter', true);
  assert.deepEqual(marked.layers.flatMap((layer) => layer.items).filter((item) => item.own?.length).map((item) => item.id), ['a', 'l1']);
  assert.ok(markMine(marked, ['l1', 'a'], 'mine:enter', false).layers.flatMap((layer) => layer.items).every((item) => !item.own?.length));
});

test('the camera moves go to pictures only, in turn, and land in one step', () => {
  const timeline = applyFeel(markMine(film(), ['c'], 'mine:living', true), 'lively').timeline;
  const moves = feelMoves(timeline, 'lively', (id) => id !== 3);
  assert.deepEqual(moves.map((move) => [move.clipId, move.choice.move]), [['a', 'drift-right'], ['b', 'push-in'], ['e', 'orbit-left']]);
  assert.ok(movesTake(timeline, moves) >= 1);
  // While they were being made, b got another picture.
  const now = { ...timeline, layers: timeline.layers.map((layer) => (layer.id === 'main' ? { ...layer, items: layer.items.map((item) => (item.id === 'b' ? { ...item, media_id: 9 } : item)) } : layer)) };
  const { timeline: landed, done } = landMoves(now, timeline, moves.map((move, index) => ({ move, id: 100 + index, seconds: 6.2 })), newId);
  assert.equal(done, 2);
  assert.deepEqual(mainLayer(landed).items.map((item) => item.media_id), [100, 9, 2, 3, 102]);
  assert.deepEqual(mainLayer(landed).items.map((item) => item.start), [0, 5, 10, 15, 20]);
  assert.equal(feelMoves(landed, 'lively', (id) => id !== 3 && id !== 9).length, 0, 'nothing left to make');
});

test('a picture already brought to life counts as one, even when its original is not loaded', () => {
  const timeline = film(); mainLayer(timeline).items[2].living = { original_media_id: 77, move: 'push-in', strength: 1, dust: 0.2, mist: 0 };
  assert.deepEqual(feelMoves(timeline, 'calm', () => false).map((move) => [move.clipId, move.picture, move.choice.dust]), [['c', 77, 0.2]]);
});

test('another song takes the old one’s place and loudness, and the pictures stay', () => {
  const before = film([sound('s', { start: 2, out: 20 }), sound('s2', { start: 20, in: 4, out: 9 })]);
  const after = changeSong(before, { asset_id: 'new', duration: 200, name: 'New song' }, 'keep', newId);
  const songs = after.layers.find((layer) => layer.id === 'song').items;
  assert.equal(songs.length, 1);
  assert.deepEqual([songs[0].asset_id, songs[0].start, songs[0].out, songs[0].volume, songs[0].duck], ['new', 2, 23, 0.8, false]);
  assert.deepEqual(mainLayer(after).items, mainLayer(before).items); assert.equal(texts(after).length, 5);
});

test('a different song takes the lyrics off but leaves titles', () => {
  const before = film(); before.layers.push({ id: 'titles', kind: 'text', items: [line('title', 0, 'Our day')] });
  const after = changeSong(before, { asset_id: 'new', duration: 12, name: 'Short' }, 'remove', newId);
  assert.equal(texts(after).length, 0); assert.equal(after.layers.find((layer) => layer.id === 'titles').items.length, 1);
  assert.equal(songEndsEarly(after), 13);
});

test('a video without music gets a song; whooshes and narration are not the song', () => {
  const none = film([]); none.layers = none.layers.filter((layer) => layer.kind !== 'audio');
  assert.equal(songOf(none), null);
  assert.equal(songOf(changeSong(none, { asset_id: 'new', duration: 90, name: 'New' }, 'keep', newId)).out, 25);
  const spoken = { ...none, layers: [...none.layers, { id: 'v', kind: 'audio', name: 'Narration', items: [sound('v')] }, { id: 'w', kind: 'audio', name: 'Music 2', items: [sound('w', { out: 1, name: 'Whoosh' })] }] };
  assert.equal(songOf(spoken), null);
  assert.equal(songOf(songVolume(film(), 0.3)).volume, 0.3);
});

test('where it will be shown decides what is made', () => {
  assert.deepEqual(showings(film()).map((item) => [item.id, item.quality]), [['big', 1080], ['send', 720], ['status', 1080]]);
  assert.deepEqual(showings(film(undefined, { width: 1080, height: 1920, fps: 30 })).map((item) => item.id), ['big', 'send']);
  assert.equal(showings(film(undefined, { width: 3840, height: 2160, fps: 30 }))[0].quality, 2160);
  // The rates the exporters are given (gpu_export.py): 9, 16 and 50 megabits a second. A real 261.1 s export at 1080p was 523 MB.
  assert.deepEqual([720, 1080, 2160].map((quality) => fileSize(261.1, quality)), [294, 522, 1632]);
  assert.ok(fileSize(100, 1080, false) < fileSize(100, 1080)); assert.ok(fileSize(100, 2160, false) > fileSize(100, 1080, false));
  assert.deepEqual([sizeText(522), sizeText(1632)], ['522 MB', '1.6 GB']);
  assert.deepEqual(statusRange(film(), 0), { range: [0, 25], chorus: false });
});
