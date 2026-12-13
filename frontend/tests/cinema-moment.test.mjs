import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { cinemaBarHeight, cinemaMoment, adjustLayers } from '../src/timeline/adjust.ts';

const clip = (id, start, out) => ({ id, media_id: 7, start, in: 0, out, speed: 1, volume: 1, muted: false, enabled: true, fade_in: 0, fade_out: 0,
  transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1, gamma: 1, temperature: 1, tint: 1, fade: 0 } });
const timeline = (width = 1920, height = 1080) => ({ version: 2, format: { width, height, fps: 30 }, layers: [
  { id: 'main', kind: 'video', name: 'Main', magnetic: true, items: [clip('a', 0, 4), clip('b', 4, 3)] },
  { id: 'words', kind: 'text', name: 'Text', items: [] }] });

test('a cinema moment covers the clip, its bars sliding in at its start and out at its end, under the titles', () => {
  const made = cinemaMoment(timeline(), timeline().layers[0].items[1], ['span', 'layer']);
  assert.deepEqual(made.layers.map((layer) => layer.id), ['main', 'layer', 'words']);
  const span = adjustLayers(made)[0].items[0];
  assert.deepEqual([span.start, span.length, span.fade_in, span.fade_out, span.cinema_bars, span.name], [4, 3, 0.8, 0.8, true, 'Cinema moment']);
  const full = cinemaBarHeight(span, 5.5, made.format);
  assert.equal(full, 138);  // 2.39 bars on 1080p.
  assert.equal(cinemaBarHeight(span, 3.9, made.format), 0);
  assert.equal(cinemaBarHeight(span, 4.4, made.format), 69);  // Halfway in.
  assert.ok(cinemaBarHeight(span, 4.1, made.format) < 69 * 0.4);  // Eased.
  assert.equal(cinemaBarHeight(span, 6.99, made.format) <= 2, true);
  assert.equal(cinemaBarHeight(span, 5.5, made.format, 540), 69);  // A half-size preview canvas: half the bars.
});

test('upright videos get no bars, as the finish', () => {
  const made = cinemaMoment(timeline(1080, 1920), timeline().layers[0].items[0], ['span', 'layer']);
  assert.equal(cinemaBarHeight(adjustLayers(made)[0].items[0], 2, made.format), 0);
});

test('the preview bars are the export bars, frame for frame, and the export takes it on the GPU', () => {
  const made = cinemaMoment(timeline(), timeline().layers[0].items[0], ['span', 'layer']);
  const span = adjustLayers(made)[0].items[0];
  const preview = Array.from({ length: 120 }, (_, k) => cinemaBarHeight(span, k / 30, made.format));
  const out = execFileSync('../backend/.venv/bin/python', ['-c', `
import sys, json
sys.path.insert(0, '../backend')
from types import SimpleNamespace
from app.services.timeline_schema import Timeline
from app.services.adjust_layer import bar_height
from app.services.gpu_render import unsupported
timeline = Timeline.model_validate(json.load(sys.stdin))
facts = lambda _: SimpleNamespace(media_type='video', rotation=0, is_hdr=False, duration=20)
assert not unsupported(timeline, facts), unsupported(timeline, facts)
span = timeline.layers[1].items[0]
print(json.dumps([bar_height(span, k / 30, 1920, 1080) for k in range(120)]))
`], { input: JSON.stringify(made) }).toString();
  assert.deepEqual(JSON.parse(out), preview);
});
