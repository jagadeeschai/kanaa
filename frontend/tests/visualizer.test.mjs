import test from 'node:test';
import assert from 'node:assert/strict';
import { graphicState, graphicStateCount, graphicBox, visualizerStateCount } from '../src/timeline/graphics.ts';

const viz = (length = 4) => ({
  id: 'viz', start: 0, length, text: 'Music visualizer', style: 'plain', position: 'center', color: '#ffffff', size: 44,
  transform: { x: .5, y: .5, scale: 1, opacity: 1 },
  graphic: { kind: 'visualizer', style: 'clean', from: [.5, .5], to: [.5, .5], width: .6, height: .4, line_width: .006, values: [0, 1], viz_bars: 24, viz_mode: 'bars' },
});

test('visualizer states run across the whole item at 15 per second, capped at 300', () => {
  assert.equal(visualizerStateCount(viz(4)), 60);
  assert.equal(visualizerStateCount(viz(60)), 300);
  assert.equal(visualizerStateCount(viz(0.05)), 2);
  assert.equal(graphicStateCount(viz(4), 30), 60);
});

test('the state follows time linearly, matching the backend', () => {
  const item = viz(4);
  assert.equal(graphicState(item, 0, 30), 0);
  assert.equal(graphicState(item, 2, 30), 29); // 59 intervals over 4 s, as the backend
  assert.equal(graphicState(item, 99, 30), 59);
});

test('the visualizer follows its own box for Follow', () => {
  assert.deepEqual(graphicBox(viz().graphic, [0.1, -0.1]), [0.6, 0.4, 0.6, 0.4]);
});
