import test from 'node:test';
import assert from 'node:assert/strict';
import { selectedPassage, passageSounds, passageMusicGain } from '../src/timeline/passageMusic.ts';

test('selected words map from trimmed, sped-up speech to timeline time', () => {
  const spoken = { kind: 'video', id: 'main', items: [{ id: 'speech', start: 8, in: 3, speed: 2 }] };
  const music = { kind: 'audio', name: 'Music', items: [
    { id: 'score', name: 'Piano', start: 7, in: 0, out: 10, speed: 1, volume: .8 },
  ] };
  const timeline = { layers: [spoken, music, { ...music, name: 'Narration' }, { ...music, locked: true }] };
  const tokens = [
    { key: '1', text: 'Good', clipId: 'speech', from: 5, to: 5.5 },
    { key: '2', text: 'morning', clipId: 'speech', from: 5.5, to: 7 },
  ];
  const passage = selectedPassage(timeline, tokens, new Set(['1', '2']), null);
  assert.deepEqual(passage, { start: 9, end: 10, text: 'Good morning' });
  assert.deepEqual(passageSounds(timeline, passage).map(sound => sound.id), ['score']);
});

test('the music eases down into a passage and back up, as the export does', () => {
  const dips = [{ start: 2, end: 4 }];
  assert.equal(passageMusicGain(dips, 1.9), 1);
  assert.ok(Math.abs(passageMusicGain(dips, 2.04) - .75) < 1e-9);
  assert.equal(passageMusicGain(dips, 3), .5);
  assert.ok(Math.abs(passageMusicGain(dips, 3.96) - .75) < 1e-9);
  assert.equal(passageMusicGain(dips, 4.1), 1);
  assert.equal(passageMusicGain(undefined, 3), 1);
});
