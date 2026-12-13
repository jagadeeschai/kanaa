import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { cannotIntroduce, introducePerson } from '../src/timeline/introduce.ts';

const clip = (id, start, out) => ({ id, media_id: 7, start, in: 0, out, speed: 1, volume: 1, muted: false, enabled: true, fade_in: 0, fade_out: 0,
  transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1, gamma: 1, temperature: 1, tint: 1, fade: 0 } });
const timeline = () => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', name: 'Main', magnetic: true, items: [clip('a', 0, 6), clip('b', 6, 4)] }] });
const ids = ['still', 'after', 'colour-layer', 'colour', 'person-layer', 'person', 'name-layer', 'name'];
const intro = { person: 1, centre: [0.7, 0.5], name: 'Priya', role: 'The bride\'s sister', seconds: 3, style: 'grey' };

test('the moment holds, everyone else drains and comes back, and the name slides in away from the person', () => {
  const made = introducePerson(timeline(), 2, intro, ids);
  const main = made.layers[0].items;
  assert.deepEqual(main.map((c) => [c.id, c.start]), [['a', 0], ['still', 2], ['after', 5], ['b', 9]]);
  const still = main[1];
  assert.equal(still.freeze, 2);
  assert.equal(still.adjust.saturation, 0);
  assert.deepEqual(made.layers.map((layer) => layer.id), ['main', 'colour-layer', 'person-layer', 'name-layer']);
  const colour = made.layers[1].items[0];
  assert.deepEqual(colour.transform.keyframes.opacity.map((k) => [k.t, k.v]), [[0, 1], [0.4, 0], [2.6, 0], [3, 1]]);
  assert.equal(colour.adjust.saturation, 1);
  const person = made.layers[2].items[0];
  assert.deepEqual([person.cutout, person.cutout_pick, person.freeze, person.start], ['remove', { kind: 'people', ids: [1] }, 2, 2]);
  for (const c of [still, colour, person]) assert.deepEqual(c.transform.keyframes.scale.map((k) => k.v), [1, 1.06]);
  const title = made.layers[3].items[0];
  assert.deepEqual([title.text, title.subtitle, title.align, title.enter.preset], ['Priya', 'The bride\'s sister', 'left', 'slide-right']);
  assert.ok(title.start > 2 && title.start + title.length < 5);
});

test('it says why a moment cannot be introduced', () => {
  assert.match(cannotIntroduce(timeline(), 20, () => 'video'), /playhead/);
  assert.match(cannotIntroduce(timeline(), 2, () => 'image'), /videos/);
  const made = introducePerson(timeline(), 2, intro, ids);
  assert.match(cannotIntroduce(made, 3, () => 'video'), /still frame/);
});

test('the export accepts it and draws it on the GPU', () => {
  const made = introducePerson(timeline(), 2, { ...intro, style: 'dark' }, ids);
  execFileSync('../backend/.venv/bin/python', ['-c', `
import sys, json
sys.path.insert(0, '../backend')
from types import SimpleNamespace
from app.services.timeline_schema import Timeline
from app.services.gpu_render import unsupported
timeline = Timeline.model_validate(json.load(sys.stdin))
assert not unsupported(timeline, lambda _: SimpleNamespace(media_type='video', rotation=0, is_hdr=False, duration=20)), unsupported(timeline, lambda _: SimpleNamespace(media_type='video', rotation=0, is_hdr=False, duration=20))
`], { input: JSON.stringify(made) });
});
