import test from 'node:test';
import assert from 'node:assert/strict';
import { makeDepthPair, pairFor, frontChoices, spacePair, PAIR_GAPS } from '../src/timeline/depthPair.ts';
import { newClip, addText, emptyTimeline, mainLayer } from '../src/timeline/model.ts';

const format = { width: 1920, height: 1080, fps: 30 };
let counter = 0;
const newId = () => `t${++counter}`;

function stage() {
  counter = 0;
  let timeline = emptyTimeline(format);
  const clip = newClip({ media_id: 1, media_type: 'video', duration: 20 }, newId());
  timeline = { ...timeline, layers: [{ ...mainLayer(timeline), items: [clip] }] };
  timeline = addText(timeline, { id: 'back', text: 'பின் தலைப்பு', start: 4, length: 5, size: 60, style: 'shadow', position: 'center', color: '#ffffff', transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1 } });
  return timeline;
}

test('a pair is built in one action: back title, person layer, front title, spaced', () => {
  const next = makeDepthPair(stage(), 'back', null, 'முன் தலைப்பு', 'Comfortable', newId);
  const pair = pairFor(next, 'back');
  assert.ok(pair, 'pair exists');
  assert.equal(pair.back.items[0].id, 'back');
  assert.equal(pair.front.items[0].text, 'முன் தலைப்பு');
  assert.ok(pair.mask.items.length >= 1, 'person cut-out clips exist');
  for (const clip of pair.mask.items) {
    assert.equal(clip.cutout, 'remove');
    assert.equal(clip.muted, true);
    assert.equal(clip.depth_gap, 3, 'comfortable gap by default');
  }
  // The mask only covers the title's span on the main track.
  const back = pair.back.items[0];
  for (const clip of pair.mask.items) {
    assert.ok(clip.start >= back.start - 1e-6 && clip.start + (clip.out - clip.in) / clip.speed <= back.start + back.length + 1e-6);
  }
  // Back sits above centre, front below, with a gap between.
  assert.ok(back.transform.y < 0.5 && pair.front.items[0].transform.y > 0.5);
  assert.ok(pair.front.items[0].transform.y - back.transform.y > 0.05, 'a visible gap remains');
  // The original title layer no longer holds the back title (it moved to the pair layer).
  const holders = next.layers.filter(l => l.kind === 'text' && l.items.some(i => i.id === 'back'));
  assert.equal(holders.length, 1);
  assert.equal(holders[0].id, pair.back.id);
});

test('an existing overlapping title can be the front line', () => {
  let timeline = stage();
  timeline = addText(timeline, { id: 'front', text: 'Front', start: 5, length: 3, size: 40, style: 'shadow', position: 'center', color: '#ffffff', transform: { x: 0.5, y: 0.3, scale: 1, opacity: 1 } });
  assert.ok(frontChoices(timeline, timeline.layers.flatMap(l => l.kind === 'text' ? l.items : []).find(t => t.id === 'back')).some(t => t.id === 'front'));
  const next = makeDepthPair(timeline, 'back', 'front', '', 'Close', newId);
  const pair = pairFor(next, 'back');
  assert.equal(pair.front.items[0].id, 'front');
  assert.equal(pair.mask.items[0].depth_gap, 1, 'close gap');
});

test('spacing can be changed afterwards and applies to the person cut-out too', () => {
  const next = makeDepthPair(stage(), 'back', null, 'முன்', 'Comfortable', newId);
  const wide = spacePair(next, 'back', 'Wide');
  const pair = pairFor(wide, 'back');
  assert.equal(pair.mask.items[0].depth_gap, PAIR_GAPS.Wide === undefined ? 5 : 5);
  const gapWide = pair.front.items[0].transform.y - pair.back.items[0].transform.y;
  const gapBase = pairFor(next, 'back').front.items[0].transform.y - pairFor(next, 'back').back.items[0].transform.y;
  assert.ok(gapWide > gapBase, 'wide gap is wider than comfortable');
});

test('refuses a title with no clip under it', () => {
  let timeline = emptyTimeline(format);
  timeline = addText(timeline, { id: 'back', text: 'லே', start: 4, length: 5, size: 60, style: 'shadow', position: 'center', color: '#ffffff', transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1 } });
  assert.throws(() => makeDepthPair(timeline, 'back', null, 'முன்', 'Comfortable', newId), /over a clip/);
});

test('refuses to pair the same title twice', () => {
  const next = makeDepthPair(stage(), 'back', null, 'முன்', 'Comfortable', newId);
  assert.throws(() => makeDepthPair(next, 'back', null, 'முன்', 'Comfortable', newId), /editable title/);
});
