import test from 'node:test';
import assert from 'node:assert/strict';
import { addKey, hasKeyAt, isAnimated, keyTimes, moveKey, removeKey, setEase, shiftKeys, splitKeys, toggleAnimated, writeValue } from '../src/timeline/keyframes.ts';
import { valueAt } from '../src/timeline/evaluate.ts';
import { buildTokens, cutSource, cutTokens } from '../src/timeline/words.ts';
import { formatTime, parseTime, parseValue } from '../src/timeline/values.ts';
import { setSpeed, removeMedia, duplicateItem, cornerPlacement, isLocked, overlayLayers, reorderLayer, trackLayers, updateLayer, addOverlay, findClip, updateClip, addText, addGraphic, findText, moveItem, removeText, transitionHalf, trimText, addSound, audioLayers, detachAudio, fadeGain, findSound, moveSound, removeSound, splitSound, trimSound, clipAt, duration, emptyTimeline, exportFormat, fillScale, fittedSize, insertClip, mainLayer, moveClip, newClip, normalizeTimeline, removeClip, snap, splitClip, timecode, trimClip } from '../src/timeline/model.ts';
import { commit, redo, startHistory, undo } from '../src/timeline/history.ts';

const source = { media_id: 1, media_type: 'video', duration: 10, width: 1920, height: 1080 };
const start = () => [['a', 10], ['b', 10]].reduce((t, [id]) => insertClip(t, newClip(source, id)), emptyTimeline({ width: 1080, height: 1920, fps: 30 }));
const clips = (t) => mainLayer(t).items.map((c) => [c.id, c.start, c.in, c.out]);

test('clips pack end to end', () => { assert.deepEqual(clips(start()), [['a', 0, 0, 10], ['b', 10, 0, 10]]); assert.equal(duration(start()), 20); });
test('split keeps the picture continuous', () => {
  assert.deepEqual(clips(splitClip(start(), 4, 'c')), [['a', 0, 0, 4], ['c', 4, 4, 10], ['b', 10, 0, 10]]);
});
test('split respects speed', () => {
  let t = insertClip(emptyTimeline({ width: 100, height: 100, fps: 30 }), { ...newClip(source, 'a'), speed: 2 });
  t = splitClip(t, 2, 'b');
  assert.deepEqual(clips(t), [['a', 0, 0, 4], ['b', 2, 4, 10]]);
});
test('split at a clip edge does nothing', () => { const t = start(); assert.equal(splitClip(t, 10, 'c'), t); });
test('removing ripples later clips left', () => assert.deepEqual(clips(removeClip(start(), 'a')), [['b', 0, 0, 10]]));
test('moving reorders and repacks', () => assert.deepEqual(clips(moveClip(start(), 'b', 0)), [['b', 0, 0, 10], ['a', 10, 0, 10]]));
test('trim stays inside the source and keeps a minimum', () => {
  assert.equal(mainLayer(trimClip(start(), 'a', 'out', 99, source)).items[0].out, 10);
  assert.equal(mainLayer(trimClip(start(), 'a', 'in', 99, source)).items[0].in, 9.9);
  assert.equal(mainLayer(trimClip(start(), 'a', 'in', -5, source)).items[0].in, 0);
  assert.equal(mainLayer(trimClip(start(), 'a', 'out', 4, source)).items[1].start, 4);
});
test('photos can be held longer than their default', () => {
  const photo = { media_id: 2, media_type: 'image' };
  const t = insertClip(emptyTimeline({ width: 100, height: 100, fps: 30 }), newClip(photo, 'p'));
  assert.equal(mainLayer(trimClip(t, 'p', 'out', 30, photo)).items[0].out, 30);
});
test('clip at the very end is the last clip', () => assert.equal(clipAt(start(), 20).id, 'b'));
test('snap picks the nearest point within reach', () => { assert.equal(snap(9.9, [0, 10, 20], 0.2), 10); assert.equal(snap(9, [0, 10], 0.2), 9); });
test('a landscape clip fills a portrait frame', () => {
  const format = { width: 1080, height: 1920, fps: 30 };
  assert.deepEqual(fittedSize(source, 0, format), { width: 1080, height: 607.5 });
  assert.ok(Math.abs(fillScale(source, 0, format) - 1920 / 607.5) < 1e-9);
  assert.equal(fillScale(source, 90, format), 1);
});
test('export sizes stay even and keep the shape', () => {
  assert.deepEqual(exportFormat({ width: 1080, height: 1350, fps: 30 }, 2160), { width: 2160, height: 2700, fps: 30 });
  assert.deepEqual(exportFormat({ width: 1920, height: 1080, fps: 30 }, 720), { width: 1280, height: 720, fps: 30 });
});
test('timecode never shows sixty seconds', () => { assert.equal(timecode(59.999), '1:00.00'); assert.equal(timecode(1.5), '0:01.15'); });
test('undo and redo walk the edits', () => {
  let h = commit(commit(startHistory(0), 1), 2);
  h = undo(h); assert.equal(h.present, 1);
  h = undo(h); assert.equal(h.present, 0);
  assert.equal(undo(h).present, 0);
  h = redo(h); assert.equal(h.present, 1);
  assert.equal(commit(h, 9).future.length, 0);
});
test('one drag undoes as one step', () => {
  let h = startHistory(0);
  for (const v of [1, 2, 3]) h = commit(h, v, 'drag');
  assert.equal(undo(h).present, 0);
  h = commit(h, 4, 'other');
  assert.equal(undo(h).present, 3);
});

test('normalizeTimeline fills fields the server omits and repairs magnetic starts', () => {
  const sparse = { version: 2, format: { width: 1080, height: 1920, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [
    { id: 'a', media_id: 1, start: 0, in: 0, out: 8, adjust: {} }, { id: 'b', media_id: 2, start: null, in: 0, out: 6, speed: 2 }] }] };
  const [first, second] = normalizeTimeline(sparse).layers[0].items;
  assert.equal(first.speed, 1);
  assert.equal(first.transform.scale, 1);
  assert.equal(first.adjust.brightness, 1);
  assert.equal(first.enabled, true);
  assert.equal(second.start, 8);
});

const facts = { media_id: 1, media_type: 'video', duration: 10, width: 1920, height: 1080 };
const song = (id, start, length = 3, extra = {}) => ({ id, asset_id: 'a'.repeat(32), start, in: 0, out: length, speed: 1, volume: 1, muted: false, fade_in: 0, fade_out: 0, duck: false, name: id, source_length: 20, ...extra });
const withClip = () => insertClip(emptyTimeline({ width: 1080, height: 1920, fps: 30 }), newClip(facts, 'c'));

test('detachAudio mutes the picture and leaves the sound in the same place', () => {
  const next = detachAudio(withClip(), 'c', 's', 'l', 'Sound', 10);
  assert.equal(mainLayer(next).items[0].muted, true);
  const { sound } = findSound(next, 's');
  assert.deepEqual([sound.media_id, sound.start, sound.in, sound.out], [1, 0, 0, 10]);
  assert.equal(detachAudio(next, 'c', 't', 'm', 'Again'), next);
});

test('undoing a detach through history restores the clip sound', () => {
  let history = startHistory(withClip());
  history = commit(history, detachAudio(history.present, 'c', 's', 'l', 'Sound', 10), null);
  history = undo(history);
  assert.equal(mainLayer(history.present).items[0].muted, false);
  assert.equal(audioLayers(history.present).length, 0);
});

test('sounds that overlap go on a new track, and an empty track is removed', () => {
  let next = addSound(addSound(withClip(), song('a', 0), 'l1'), song('b', 1), 'l2');
  assert.equal(audioLayers(next).length, 2);
  next = addSound(next, song('c', 4), 'l3');
  assert.equal(audioLayers(next).length, 2);
  assert.equal(audioLayers(removeSound(next, 'b')).length, 1);
});

test('a moved sound stops at its neighbour and can change track', () => {
  let next = addSound(addSound(withClip(), song('a', 0), 'l1'), song('b', 5), 'l1');
  assert.equal(findSound(moveSound(next, 'a', 4), 'a').sound.start, 2);
  assert.equal(findSound(moveSound(next, 'a', -3), 'a').sound.start, 0);
  next = addSound(next, song('c', 1), 'l2');
  const moved = moveSound(next, 'c', 9, 'l1');
  assert.equal(findSound(moved, 'c').layer.id, 'l1');
});

test('moving a sound does not move its clip', () => {
  const next = detachAudio(withClip(), 'c', 's', 'l', 'Sound', 10);
  const moved = moveSound(next, 's', 2);
  assert.equal(mainLayer(moved).items[0].start, 0);
  assert.equal(findSound(moved, 's').sound.start, 2);
  assert.equal(duration(moved), 12);
});

test('trimming a sound respects its source and neighbours', () => {
  const next = addSound(addSound(withClip(), song('a', 2), 'l1'), song('b', 6), 'l1');
  const late = findSound(trimSound(next, 'a', 'in', 1), 'a').sound;
  assert.deepEqual([late.start, late.in], [3, 1]);
  assert.equal(findSound(trimSound(next, 'a', 'out', 15), 'a').sound.out, 4);
  assert.equal(findSound(trimSound(next, 'b', 'out', 50), 'b').sound.out, 20);
});

test('splitting a sound keeps each outer fade', () => {
  const next = addSound(withClip(), song('a', 1, 4, { fade_in: 1, fade_out: 1 }), 'l1');
  const split = splitSound(next, 'a', 3, 'b');
  const [first, second] = [findSound(split, 'a').sound, findSound(split, 'b').sound];
  assert.deepEqual([first.out, first.fade_in, first.fade_out], [2, 1, 0]);
  assert.deepEqual([second.start, second.in, second.fade_in, second.fade_out], [3, 2, 0, 1]);
});

test('fadeGain rises, holds and falls, and shares overlong fades', () => {
  const item = { fade_in: 1, fade_out: 2 };
  assert.equal(fadeGain(item, 0.5, 10), 0.5);
  assert.equal(fadeGain(item, 5, 10), 1);
  assert.equal(fadeGain(item, 9, 10), 0.5);
  assert.equal(fadeGain({ fade_in: 4, fade_out: 4 }, 1, 2), 1);
});

const title = (id, start, length = 3) => ({ id, start, length, text: 'தமிழ்', style: 'band', position: 'bottom', color: '#ffffff', size: 44 });

test('titles stack on a new track only when they overlap, and leave when empty', () => {
  let next = addText(addText(withClip(), title('a', 0), 'l1'), title('b', 1), 'l2');
  assert.equal(next.layers.filter((layer) => layer.kind === 'text').length, 2);
  next = addText(next, title('c', 5), 'l3');
  assert.equal(next.layers.filter((layer) => layer.kind === 'text').length, 2);
  assert.equal(removeText(removeText(next, 'a'), 'c').layers.filter((layer) => layer.kind === 'text').length, 1);
});

test('explainer graphics use named lanes below captions and reuse a free lane', () => {
  const base = { ...title('arrow', 0), graphic: { kind: 'arrow-straight', style: 'clean', from: [.2, .2], to: [.7, .6], width: .25, height: .18, line_width: .006 } };
  let next = addGraphic({ ...withClip(), layers: [...withClip().layers, { id: 'captions', kind: 'captions', style: 'outline', position: 'bottom', color: '#fff', highlight: null, size: 48, items: [] }] }, base, 'graphics-1');
  assert.deepEqual(next.layers.slice(-2).map((layer) => [layer.name, layer.kind]), [['Graphics', 'text'], [undefined, 'captions']]);
  next = addGraphic(next, { ...base, id: 'circle', start: 4 }, 'graphics-2');
  assert.equal(next.layers.filter((layer) => layer.name === 'Graphics').length, 1);
  next = addGraphic(next, { ...base, id: 'box', start: 1 }, 'graphics-3');
  assert.equal(next.layers.filter((layer) => layer.name === 'Graphics').length, 2);
});

test('text moves in time and trims against its neighbours, and stays off sound tracks', () => {
  let next = addText(addText(withClip(), title('a', 0), 'l1'), title('b', 4), 'l1');
  next = addSound(next, song('s', 0), 'l2');
  assert.equal(findText(moveItem(next, 'a', 3), 'a').text.start, 1);
  assert.equal(findText(moveItem(next, 'a', 0, 'l2'), 'a').layer.id, 'l1');
  assert.equal(findText(trimText(next, 'a', 'out', 9), 'a').text.length, 4);
  const late = findText(trimText(next, 'b', 'in', 5), 'b').text;
  assert.deepEqual([late.start, late.length], [5, 2]);
});

test('transitionHalf needs touching clips and fits inside both', () => {
  const a = { ...newClip(facts, 'a'), start: 0, out: 2 };
  const b = { ...newClip(facts, 'b'), start: 2, out: 2, transition_in: { kind: 'wipe', duration: 1 } };
  assert.equal(transitionHalf(a, b, 30), 15);
  assert.equal(transitionHalf(a, { ...b, start: 3 }, 30), 0);
  assert.equal(transitionHalf(a, { ...b, transition_in: { kind: 'wipe', duration: 2 }, out: 0.5 }, 30), 7);
  assert.equal(transitionHalf(a, { ...b, transition_in: null }, 30), 0);
  // Clips that meet in seconds meet in frames however their lengths round (32.885 + 10.693 = 43.578), as the export.
  const c = { ...newClip(facts, 'c'), start: 32.885, in: 0, out: 10.693 };
  const d = { ...newClip(facts, 'd'), start: 43.578, in: 0, out: 10.692, transition_in: { kind: 'cross-blur', duration: 0.8 } };
  assert.equal(transitionHalf(c, d, 30), 12);
  // 20.825 + 3.025 is a hair under 23.85, halfway between two frames: still one cut, as in the export.
  assert.equal(transitionHalf({ ...c, start: 20.825, in: 0, out: 3.025 }, { ...d, start: 23.85, in: 0, out: 11.25 }, 30), 12);
});

const still = () => ({ x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 });
const moving = () => {
  let t = toggleAnimated(still(), 'position', 0);
  t = writeValue(writeValue(t, 'x', 2, 0.9), 'y', 2, 0.1);
  return t;
};

test('the stopwatch keeps the value on, and keeps the value at the playhead off', () => {
  const on = toggleAnimated({ ...still(), scale: 2 }, 'scale', 1);
  assert.deepEqual(on.keyframes.scale.map((key) => [key.t, key.v]), [[1, 2]]);
  const twoKeys = writeValue(on, 'scale', 3, 4);
  const off = toggleAnimated(twoKeys, 'scale', 2);
  assert.equal(isAnimated(off, 'scale'), false);
  assert.equal(off.scale, valueAt(twoKeys, 'scale', 2));
});

test('editing writes a key only when animated, and position keys both axes', () => {
  assert.equal(writeValue(still(), 'x', 2, 0.1).x, 0.1);
  const path = moving();
  assert.deepEqual(keyTimes(path, 'position'), [0, 2]);
  assert.deepEqual(path.keyframes.y.map((key) => key.v), [0.5, 0.1]);
});

test('a second edit near a key changes it instead of adding one', () => {
  const again = writeValue(moving(), 'x', 2.01, 0.2);
  assert.equal(again.keyframes.x.length, 2);
  assert.equal(again.keyframes.x[1].v, 0.2);
});

test('removing the last key leaves the value it had', () => {
  const removed = removeKey(removeKey(moving(), 'position', 0), 'position', 2);
  assert.equal(isAnimated(removed, 'position'), false);
  assert.equal(removed.x, 0.9);
});

test('adding a key mid curve does not change the motion much, and ease applies to the control', () => {
  const added = addKey(setEase(moving(), 'position', 'linear'), 'position', 1);
  assert.ok(hasKeyAt(added, 'position', 1));
  assert.ok(Math.abs(valueAt(added, 'x', 1.5) - 0.8) < 1e-9);
  assert.deepEqual([...new Set(setEase(moving(), 'position', 'easeOut').keyframes.y.map((key) => key.ease))], ['easeOut']);
});

test('moveKey changes both axes of one key', () => {
  const moved = moveKey(moving(), 2, 0.3, 0.7);
  assert.deepEqual([valueAt(moved, 'x', 2), valueAt(moved, 'y', 2)], [0.3, 0.7]);
});

test('splitKeys keeps the motion on both sides of the cut', () => {
  const path = setEase(moving(), 'position', 'linear');
  const [first, second] = splitKeys(path, 1);
  assert.ok(Math.abs(valueAt(first, 'x', 0.5) - valueAt(path, 'x', 0.5)) < 1e-9);
  assert.ok(Math.abs(valueAt(second, 'x', 0.5) - valueAt(path, 'x', 1.5)) < 1e-9);
});

test('shiftKeys never leaves a key before the start', () => {
  const later = shiftKeys(setEase(moving(), 'position', 'linear'), -1);
  assert.equal(later.keyframes.x[0].t, 0);
  assert.ok(Math.abs(later.keyframes.x[0].v - 0.7) < 1e-9);
});

test('split and trim keep a clip animated on the same footage', () => {
  const clip = { ...newClip(facts, 'c'), transform: setEase(moving(), 'position', 'linear') };
  const base = insertClip(emptyTimeline({ width: 1080, height: 1920, fps: 30 }), clip);
  const cut = splitClip(base, 1, 'd');
  assert.ok(Math.abs(valueAt(findClip(cut, 'd').transform, 'x', 0) - 0.7) < 1e-9);
  const trimmed = trimClip(base, 'c', 'in', 1, facts);
  assert.ok(Math.abs(valueAt(findClip(trimmed, 'c').transform, 'x', 0) - 0.7) < 1e-9);
});

test('a split clip enters once and exits once', () => {
  const clip = { ...newClip(facts, 'c'), enter: { preset: 'fade', duration: 1 }, exit: { preset: 'zoom', duration: 1 } };
  const cut = splitClip(insertClip(emptyTimeline({ width: 1080, height: 1920, fps: 30 }), clip), 5, 'd');
  assert.deepEqual([findClip(cut, 'c').exit, findClip(cut, 'd').enter], [null, null]);
  assert.equal(findClip(cut, 'c').enter.preset, 'fade');
  assert.equal(findClip(cut, 'd').exit.preset, 'zoom');
});

test('overlays sit above the main track, below text, and never pull the main track', () => {
  const logo = (id, start) => ({ ...newClip(facts, id), start, out: 2 });
  let next = addText(withClip(), title('t', 0), 'words');
  next = addOverlay(next, logo('o', 3), 'over');
  assert.deepEqual(next.layers.map((layer) => layer.id), [mainLayer(next).id, 'over', 'words']);
  assert.equal(findClip(next, 'o').start, 3);
  assert.equal(mainLayer(next).items[0].start, 0);
  assert.equal(addOverlay(next, logo('p', 6), 'x').layers.length, 3);
  assert.equal(addOverlay(next, logo('q', 4), 'x').layers.length, 4);
  const moved = moveItem(next, 'o', 7);
  assert.equal(findClip(moved, 'o').start, 7);
  assert.equal(removeClip(next, 'o').layers.length, 2);
  assert.equal(updateClip(next, 'o', { volume: 0.5 }).layers[1].items[0].volume, 0.5);
});

const stacked = () => {
  const logo = (id, start) => ({ ...newClip(facts, id), start, out: 2 });
  return addOverlay(addOverlay(addOverlay(withClip(), logo('a', 0), 'one'), logo('b', 0), 'two'), logo('c', 0), 'three');
};

test('forward moves an overlay nearer the viewer, and the ends stay put', () => {
  const start = stacked();
  assert.deepEqual(overlayLayers(reorderLayer(start, 'one', 'forward')).map((layer) => layer.id), ['two', 'one', 'three']);
  assert.equal(reorderLayer(start, 'three', 'forward'), start);
  assert.equal(reorderLayer(start, 'one', 'back'), start);
  assert.equal(reorderLayer(start, mainLayer(start).id, 'forward'), start);
});

test('the frontmost overlay gets the top row, under text and above sound', () => {
  const next = addSound(addText(stacked(), title('t', 0), 'words'), song('s', 0), 'tune');
  assert.deepEqual(trackLayers(next).map((layer) => layer.id), ['words', 'three', 'two', 'one', 'tune']);
});

test('locks are per layer', () => {
  const next = updateLayer(stacked(), 'two', { locked: true });
  assert.equal(isLocked(next, 'b'), true);
  assert.equal(isLocked(next, 'a'), false);
});

test('the ninth video layer is refused in words', () => {
  const logo = (id) => ({ ...newClip(facts, id), start: 0, out: 2 });
  let full = addOverlay(addOverlay(stacked(), logo('d'), 'four'), logo('e'), 'five');
  full = addOverlay(addOverlay(full, logo('f'), 'six'), logo('g'), 'seven');
  assert.throws(() => addOverlay(full, logo('i'), 'nine'), /up to 8/);
});

test('a corner tucks the picture in with an even margin', () => {
  const format = { width: 1920, height: 1080, fps: 30 };
  const spot = cornerPlacement({ width: 1920, height: 1080 }, 0, format, 0.3, 'bottom-right');
  const gapRight = (1 - spot.x) * 1920 - 288; const gapBottom = (1 - spot.y) * 1080 - 162;
  assert.ok(Math.abs(gapRight - gapBottom) < 1e-6);
  assert.ok(gapRight > 0);
});

test('a duplicate lands right after the original, and the main track makes room', () => {
  const two = insertClip(withClip(), newClip(facts, 'second'));
  const copied = duplicateItem(two, 'c', 'copy', 'l');
  assert.deepEqual(mainLayer(copied).items.map((clip) => clip.id), ['c', 'copy', 'second']);
  assert.equal(findClip(copied, 'second').start, 20);
  const copy = findSound(duplicateItem(addSound(withClip(), song('s', 1), 'l1'), 's', 'twin', 'l2'), 'twin');
  assert.equal(copy.sound.start, 4);
  assert.equal(findText(duplicateItem(addText(withClip(), title('t', 1), 'l1'), 't', 'twin', 'l2'), 'twin').text.start, 4);
});

test('a duplicated clip does not repeat its opening transition', () => {
  const base = insertClip(withClip(), { ...newClip(facts, 'b'), transition_in: { kind: 'wipe', duration: 1 } });
  assert.equal(findClip(duplicateItem(base, 'b', 'copy', 'l'), 'copy').transition_in, null);
});

test('removing media clears it from every track, and keeps everything else', () => {
  let next = insertClip(withClip(), { ...newClip({ ...facts, media_id: 2 }, 'other') });
  next = addOverlay(next, { ...newClip(facts, 'logo'), start: 0, out: 2 }, 'over');
  next = detachAudio(next, 'other', 'voice', 'tune', 'Voice', 10);
  next = addSound(next, { ...song('s', 0), media_id: 1, asset_id: undefined }, 'more');
  const cleared = removeMedia(next, 1);
  assert.deepEqual(mainLayer(cleared).items.map((clip) => [clip.id, clip.start]), [['other', 0]]);
  assert.equal(findClip(cleared, 'logo'), null);
  assert.equal(findSound(cleared, 's'), null);
  assert.equal(findSound(cleared, 'voice').sound.media_id, 2);
});

test('typed values accept units and commas, snap to the step, and stay in range', () => {
  assert.equal(parseValue('150%', 100, 0, 2, 0.01), 1.5);
  assert.equal(parseValue(' 1,5 s ', 1, 0, 5, 0.1), 1.5);
  assert.equal(parseValue('1.5x', 1, 0.25, 4, 0.05), 1.5);
  assert.equal(parseValue('−45°', 1, -360, 360, 1), -45);
  assert.equal(parseValue('900', 100, 0, 2, 0.01), 2);
  assert.equal(parseValue('hello', 100, 0, 2, 0.01), null);
  assert.equal(parseValue('', 100, 0, 2, 0.01), null);
});

test('typed times read seconds or minutes, seconds and frames', () => {
  assert.equal(parseTime('2.5', 30), 2.5);
  assert.equal(parseTime('2.5s', 30), 2.5);
  assert.equal(parseTime('1:02.15', 30), 62.5);
  assert.equal(parseTime('0:03', 30), 3);
  assert.equal(parseTime('nope', 30), null);
  assert.equal(formatTime(62.5, 30), '1:02.15');
  assert.equal(parseTime(formatTime(7.2, 25), 25), 7.2);
});

test('speed keeps motion on the same footage and stops at a neighbour', () => {
  const clip = { ...newClip(facts, 'k'), transform: { ...moving() } };
  const base = insertClip(emptyTimeline({ width: 1080, height: 1920, fps: 30 }), clip);
  assert.equal(findClip(setSpeed(base, 'k', 2), 'k').transform.keyframes.x[1].t, 1);
  const next = addSound(addSound(withClip(), song('a', 0, 4), 'l1'), song('b', 4), 'l1');
  assert.equal(findSound(setSpeed(next, 'a', 0.25), 'a').sound.speed, 1);
  assert.equal(findSound(setSpeed(next, 'a', 2), 'a').sound.speed, 2);
});

const talking = () => insertClip(emptyTimeline({ width: 1080, height: 1920, fps: 30 }), { ...newClip({ ...facts, duration: 12 }, 'c') });
const speech = [{ w: 'one', s: 1, e: 1.5 }, { w: 'two', s: 1.6, e: 2 }, { w: 'three', s: 4, e: 4.5 }, { w: 'four', s: 4.6, e: 5 }];
const tokensOf = (timeline) => buildTokens(mainLayer(timeline).items, () => speech);
const pick = (tokens, ...texts) => new Set(tokens.filter((token) => texts.includes(token.text)).map((token) => token.key));
let ids = 0; const id = () => `new${(ids += 1)}`;

test('tokens hold words in order, with long pauses between them', () => {
  const tokens = tokensOf(talking());
  assert.deepEqual(tokens.map((token) => token.text ?? 'pause'), ['pause', 'one', 'two', 'pause', 'three', 'four', 'pause']);
  assert.equal(tokens[3].from, 2);
  assert.equal(tokens[3].to, 4);
});

test('cutting a word from the middle closes the gap and keeps the rest of the speech', () => {
  const start = talking();
  const cut = cutTokens(start, tokensOf(start), pick(tokensOf(start), 'two'), id);
  assert.deepEqual(tokensOf(cut).filter((token) => token.text).map((token) => token.text), ['one', 'three', 'four']);
  const clips = mainLayer(cut).items;
  assert.equal(clips.length, 2);
  assert.ok(Math.abs(clips[0].out - 1.56) < 1e-6);
  assert.ok(Math.abs(clips[1].in - 2.04) < 1e-6);
  assert.equal(clips[1].start, clips[0].out);
});

test('neighbouring words make one cut, and a cut never eats the next word', () => {
  const start = talking();
  const cut = cutTokens(start, tokensOf(start), pick(tokensOf(start), 'three', 'four'), id);
  assert.equal(mainLayer(cut).items.length, 2);
  const one = cutTokens(start, tokensOf(start), pick(tokensOf(start), 'one'), id);
  assert.ok(tokensOf(one).some((token) => token.text === 'two' && token.from === 1.6));
});

test('cutting several separate words happens in one change, from the end backward', () => {
  const start = talking();
  const cut = cutTokens(start, tokensOf(start), pick(tokensOf(start), 'one', 'four'), id);
  assert.deepEqual(tokensOf(cut).filter((token) => token.text).map((token) => token.text), ['two', 'three']);
  assert.equal(mainLayer(cut).items.length, 3);
});

test('a pause shortens and keeps a small breath', () => {
  const start = talking();
  const tokens = tokensOf(start);
  const cut = cutTokens(start, tokens, new Set([tokens[3].key]), id);
  const clips = mainLayer(cut).items;
  assert.ok(Math.abs(clips[0].out - 2.15) < 1e-6);
  assert.ok(Math.abs(clips[1].in - 3.85) < 1e-6);
});

test('a cut at either end trims, and cutting everything removes the clip', () => {
  const start = talking();
  assert.equal(mainLayer(cutSource(start, 'c', 0, 3, 'n')).items[0].in, 3);
  assert.equal(mainLayer(cutSource(start, 'c', 9, 12, 'n')).items[0].out, 9);
  assert.equal(mainLayer(cutSource(start, 'c', 0, 12, 'n')).items.length, 0);
});

test('word times follow speed and trimmed clips', () => {
  const clip = { ...newClip({ ...facts, duration: 12 }, 'c'), speed: 2, in: 1, start: 3 };
  const tokens = buildTokens([clip], () => speech);
  assert.equal(tokens.filter((token) => token.text)[0].from, 1);
  assert.equal(tokens.some((token) => token.text === 'gone'), false);
});

test('a title rides the skyline only with Sky only in front of it (as on_skyline in title3d.py)', async () => {
  const { onSkyline, putBehindLand, groundRiseBehind } = await import('../src/timeline/model.ts');
  const withTitle = (() => { const t = start(); return addText(t, { id: 'title', start: 1, length: 3, text: 'Happy Pongal', style: 'outline', position: 'center', color: '#ffd400', size: 40 }, 'words'); })();
  const titleId = withTitle.layers.flatMap((layer) => (layer.kind === 'text' ? layer.items : []))[0].id;
  assert.equal(onSkyline(withTitle, titleId), false);
  const sky = putBehindLand(withTitle, titleId, ['cover', 'cover-layer']);
  assert.equal(onSkyline(sky, titleId), true);
  assert.equal(onSkyline(groundRiseBehind(sky, titleId, 'person', ['p', 'pl']), titleId), false, 'People in front instead');
  const off = { ...sky, layers: sky.layers.map((layer) => (layer.name === 'Land' ? { ...layer, items: layer.items.map((clip) => ({ ...clip, bypass: ['background'] })) } : layer)) };
  assert.equal(onSkyline(off, titleId), false, 'the cover switched off');
});
