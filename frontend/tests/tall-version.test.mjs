import assert from 'node:assert/strict';
import test from 'node:test';
import { canBeTall, pictureOf, worthALook } from '../src/timeline/tall-version.ts';

const film = (width = 1920, height = 1080, words = [{ id: 'lyric-line-1' }], layer = 'words') => ({ format: { width, height, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [{ id: 'brand-intro', media_id: 1 }, { id: 'lyric-scene-1', media_id: 2 }] }, { id: layer, kind: 'text', items: words }] });

test('only a wide video with pictures and lyrics can be made tall', () => {
  assert.equal(canBeTall(film()), true);
  assert.equal(canBeTall(film(1920, 1080, [{ id: 'mine' }], 'lyric-titles')), true, 'lyrics typed on their own layer');
  assert.equal(canBeTall(film(1080, 1920)), false);
  assert.equal(canBeTall(film(1080, 1080)), false);
  assert.equal(canBeTall(film(1920, 1080, [{ id: 'title-1' }])), false);
  assert.equal(canBeTall({ ...film(), layers: film().layers.slice(1) }), false);
});

test('the video is shown by its first scene, not its intro', () => {
  assert.equal(pictureOf(film()), 2);
  assert.equal(pictureOf({ ...film(), layers: [] }), null);
});

test('only what did not come along as it was is worth a look', () => {
  assert.deepEqual(worthALook({ shots: 9, framed: 8, lines: 52, moved: 52, plain: 0, let_go: 0, kept_whole: 0, graphics: 0, lights_out: 0 }), []);
  assert.deepEqual(worthALook({ plain: 1, lights_out: 4 }).map((note) => [note.count, note.text.includes('{count}')]), [[1, false], [4, true]]);
});
