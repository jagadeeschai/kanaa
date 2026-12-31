import test from 'node:test';
import assert from 'node:assert/strict';
import { bookTimes, eachIn, galleryLength, layGallery, linkOf, photosIn, planGallery } from '../src/timeline/gallery.ts';
import { clipLength, mainLayer } from '../src/timeline/model.ts';
import { soundCues } from '../src/timeline/effect-sounds.ts';

const transform = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const clip = (id, media_id, start, length, more = {}) => ({ id, media_id, start, in: 0, out: length, speed: 1, volume: 1, muted: false, fade_in: 0, fade_out: 0, transform, adjust: {}, ...more });
const format = { width: 1920, height: 1080, fps: 30 };
const plain = (items) => ({ version: 2, format, layers: [{ id: 'main', kind: 'video', magnetic: true, items }] });
const lyric = (id, start) => ({ id, start, length: 3, text: 'வா', style: 'shadow', position: 'bottom', color: '#fff', size: 44, transform });
const song = (items, over = []) => ({ ...plain(items), layers: [...plain(items).layers, { id: 'lyric-titles', kind: 'text', ripple: false, items: [lyric('one', 4), lyric('two', 31)] }, ...over,
  { id: 'song', kind: 'audio', ripple: false, items: [{ id: 's', asset_id: 'x', start: 0, in: 0, out: 80, speed: 1, volume: 1 }] }] });
const link = { photos: [1, 2, 3, 4], words: '', style: 'lamps' };
let n = 0;
const newId = () => `new-${n += 1}`;
const film = (timeline) => mainLayer(timeline).items.map((item) => [item.media_id, Math.round(item.start * 100) / 100, Math.round(clipLength(item) * 100) / 100]);

test('the photos of the video come in the order they are seen, each once', () => {
  const timeline = plain([clip('a', 50, 0, 5, { living: { original_media_id: 7 } }), clip('b', 3, 5, 5), clip('c', 7, 10, 5), clip('d', 90, 15, 5)]);
  assert.deepEqual(photosIn(timeline, (id) => id !== 90), [7, 3]);
});
test('without a song it goes in between the pictures, which all stay', () => {
  const timeline = plain([clip('a', 1, 0, 6), clip('b', 2, 6, 6)]), length = Math.round(galleryLength(4, '', 3.4) * 1000) / 1000;
  for (const [place, now, at] of [['start', 9, 0], ['here', 4, 1], ['here', 1, 0], ['end', 0, 2]]) {
    const plan = planGallery(timeline, link, 3.4, place, now), laid = layGallery(timeline, plan, 99, newId);
    assert.deepEqual(film(laid).map(([media]) => media), [1, 2].toSpliced(at, 0, 99), `${place} ${now}`);
    assert.equal(mainLayer(laid).items[at].start, plan.start);
    assert.ok(Math.abs(clipLength(mainLayer(laid).items[at]) - length) < 0.04);
    assert.deepEqual(mainLayer(laid).items[at].gallery, link);
  }
});
test('too few, too many', () => {
  const timeline = plain([]);
  assert.equal(planGallery(timeline, { ...link, photos: [1, 2] }, 3.4, 'here', 0), 'few');
  assert.equal(planGallery(timeline, { ...link, photos: Array.from({ length: 21 }, (_, k) => k + 1) }, 3.4, 'here', 0), 'many');
  assert.equal(typeof planGallery(timeline, link, 3.4, 'here', 0), 'object', 'an empty video can begin with one');
});
test('with a song it takes the place of the pictures there: nothing after it moves and no gap is left', () => {
  const keys = { ...transform, keyframes: { scale: [{ t: 0, v: 1, ease: 'linear' }, { t: 20, v: 2, ease: 'linear' }] } };
  const timeline = song([clip('a', 1, 0, 20, { transform: keys }), clip('b', 2, 20, 20, { transition_in: { kind: 'crossfade', duration: 1 } }), clip('c', 3, 40, 40)],
    [{ id: 'front', kind: 'video', items: [clip('a2', 1, 0, 20, { cutout: 'remove' })] }, { id: 'light', kind: 'video', blend: 'screen', items: [clip('l', 8, 12, 6)] }, { id: 'logo', kind: 'video', items: [clip('logo', 9, 0, 80)] }]);
  const plan = planGallery(timeline, link, 3.4, 'here', 10), laid = layGallery(timeline, plan, 99, newId), items = mainLayer(laid).items;
  assert.equal(plan.start, 10);
  for (let k = 1; k < items.length; k += 1) assert.ok(Math.abs(items[k - 1].start + clipLength(items[k - 1]) - items[k].start) < 1e-3, `no gap before ${k}`);
  assert.equal(items.at(-1).start + clipLength(items.at(-1)), 80);
  assert.deepEqual(laid.layers.find((layer) => layer.id === 'lyric-titles').items, timeline.layers.find((layer) => layer.id === 'lyric-titles').items);
  const front = laid.layers.find((layer) => layer.id === 'front').items;
  assert.deepEqual(front.map((item) => [item.start, clipLength(item)]), [[0, 10]], 'its cut-out goes from the stretch too');
  assert.equal(laid.layers.find((layer) => layer.id === 'light'), undefined);
  assert.equal(clipLength(laid.layers.find((layer) => layer.id === 'logo').items[0]), 80);
  const after = items[items.findIndex((item) => item.gallery) + 1];
  assert.equal(after.transition_in ?? null, null, 'the gallery fades by itself');
  assert.ok(Math.abs(items[0].transform.keyframes.scale.at(-1).v - 1.5) < 0.01, 'the camera move is cut, not squeezed');
});
test('it begins and ends on a change of picture that is near', () => {
  const timeline = song([clip('a', 1, 0, 20), clip('b', 2, 20, 20.5), clip('c', 3, 40.5, 39.5)]), plan = planGallery(timeline, link, 3.4, 'here', 20.3);
  assert.equal(plan.start, 20);
  assert.ok(Math.abs(plan.start + plan.length - 40.5) < 1e-3);
  assert.deepEqual(film(layGallery(timeline, plan, 99, newId))[1].slice(0, 2), [99, 20]);
});
test('near the end of the song the camera hurries a little, and says so when that is not enough', () => {
  const timeline = song([clip('a', 1, 0, 80)]), late = planGallery(timeline, link, 3.4, 'here', 63);
  assert.ok(Math.abs(late.start + late.length - 80) < 1e-3 && eachIn(4, '', late.length) < 3.4);
  assert.equal(planGallery(timeline, link, 3.4, 'here', 70), 'short');
  const end = planGallery(timeline, link, 3.4, 'end', 5);
  assert.ok(Math.abs(end.start + end.length - 80) < 1e-3 && Math.abs(eachIn(4, '', end.length) - 3.4) < 0.02);
});
test('changed later it stays where it is; with a song, as long as it was', () => {
  for (const timeline of [plain([clip('a', 1, 0, 6), clip('b', 2, 6, 6)]), song([clip('a', 1, 0, 40), clip('b', 2, 40, 40)])]) {
    const first = layGallery(timeline, planGallery(timeline, link, 3.4, 'here', 40), 99, newId), own = mainLayer(first).items.find((item) => item.gallery);
    const more = { ...link, photos: [1, 2, 3, 4, 5], words: 'நாம்', style: 'rose' }, plan = planGallery(first, more, 3.4, 'start', 0, own.id), next = layGallery(first, plan, 100, newId), now = mainLayer(next).items.find((item) => item.gallery);
    assert.deepEqual([now.id, now.media_id, now.start, now.gallery.words, mainLayer(next).items.length], [own.id, 100, own.start, 'நாம்', mainLayer(first).items.length]);
    const ends = (all) => { const last = mainLayer(all).items.at(-1); return last.start + clipLength(last); };
    if (timeline.layers.length > 1) { assert.ok(Math.abs(ends(next) - 80) < 1e-3); assert.equal(planGallery(first, { ...link, photos: Array.from({ length: 12 }, (_, k) => k + 1) }, 3.4, 'here', 0, own.id), 'fixed'); }
    else assert.ok(ends(next) > ends(first));
  }
});
test('a quiet night is heard under it', () => {
  const timeline = plain([]), laid = layGallery(timeline, planGallery(timeline, link, 3.4, 'here', 0), 99, newId), [cue] = soundCues(laid);
  assert.deepEqual([cue.kind, cue.start, cue.length], ['night', 0, clipLength(mainLayer(laid).items[0])]);
});
test('captions are kept in the order of the photos, and left out when there are none', () => {
  const laid = (captions) => mainLayer(layGallery(plain([]), planGallery(plain([]), { ...link, captions }, 3.4, 'here', 0), 99, newId)).items[0].gallery;
  assert.deepEqual(laid(['', ' கவின் ']).captions, ['', 'கவின்', '', '']);
  assert.deepEqual(laid(['', ' ']), link);
});
test('a storybook has a length of its own, and is heard turning its pages and closing', () => {
  const book = { ...link, style: 'classic' }, plan = planGallery(plain([]), book, 3, 'here', 0), laid = layGallery(plain([]), plan, 99, newId), own = mainLayer(laid).items[0];
  assert.equal(own.name, 'Storybook');
  assert.ok(Math.abs(clipLength(own) - galleryLength(4, '', 3, 'book')) < 0.04);
  const { turns, closed } = bookTimes(book, clipLength(own)), cues = soundCues(laid);
  assert.deepEqual(cues.map((cue) => cue.kind), ['page', 'page', 'shut']);
  assert.ok(Math.abs(cues[1].start - turns[1]) < 0.01);
  assert.ok(Math.abs(cues[2].start + cues[2].lands - closed) < 0.02);
  // Cut short, it is not heard doing what is no longer seen.
  const cut = { ...laid, layers: laid.layers.map((layer) => ({ ...layer, items: layer.items.map((item) => ({ ...item, out: turns[1] - 0.5 })) })) };
  assert.deepEqual(soundCues(cut, () => clipLength(own)).map((cue) => cue.kind), ['page']);
  // Changed into a gallery in the same place, it takes that name.
  const again = layGallery(laid, planGallery(laid, link, 3, 'here', 0, own.id), 100, newId);
  assert.equal(mainLayer(again).items[0].name, 'Memory gallery');
});
test('scenes in the letters: a title, up to forty photos, on the beat, and heard drawing back', () => {
  const letters = { photos: Array.from({ length: 30 }, (_, k) => k + 1), words: 'தமிழ்', style: 'red' }, timeline = song([clip('a', 1, 0, 40), clip('b', 2, 40, 40)]);
  assert.equal(planGallery(timeline, { ...letters, words: ' ' }, 3.4, 'end', 0), 'words');
  const beats = Array.from({ length: 160 }, (_, k) => k / 2), plan = planGallery(timeline, letters, 3.4, 'end', 0, null, beats);
  assert.ok(Math.abs(plan.start + plan.length - 80) < 1e-3);
  assert.ok(plan.beats.length > 10 && plan.beats.every((beat) => Math.abs((plan.start + beat) * 2 - Math.round((plan.start + beat) * 2)) < 0.01));
  const laid = layGallery(timeline, plan, 99, newId), own = mainLayer(laid).items.find((item) => item.media_id === 99);
  assert.deepEqual(own.gallery.beats, plan.beats);
  assert.deepEqual(soundCues(laid).map((cue) => cue.kind), ['flight']);
  assert.equal('printed' in own.gallery, false);
  assert.equal(linkOf({ ...letters, printed: true }).printed, true);
  assert.equal('printed' in linkOf({ ...letters, style: 'moon', printed: true }), false);
});
