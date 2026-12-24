import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { EffectSoundsHost, EffectSoundsPart } from '../../src/editor/effect-sounds';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import { effectSounds } from '../../src/timeline/effect-sounds';
import type { Timeline } from '../../src/timeline/model';

const clip = (id: string, start: number, weather?: string, out = 8) => ({ id, media_id: 60, start, in: 0, out, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 },
  living: { original_media_id: 1, move: 'still', strength: 1, dust: 0, mist: 0, weather } });
const video = (weather = 'rain', out = 8) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [clip('one', 0, weather, out), clip('two', out, 'fireflies')] }] }) as unknown as Timeline;

function show(first: Timeline, fails = false) {
  const asked: any[] = [], playRange = vi.fn(), now = { timeline: first, steps: 0, set: (_: Timeline) => {} };
  vi.stubGlobal('fetch', vi.fn(async (_: string, init?: RequestInit) => {
    const { sounds } = JSON.parse(String(init!.body)); asked.push(sounds);
    return new Response(JSON.stringify(fails ? { detail: 'The disk is full.' } : { sounds: sounds.map(({ kind }: any) => ({ asset_id: kind.padEnd(32, '0'), duration: 9 })) }), { status: fails ? 500 : 200, headers: { 'Content-Type': 'application/json' } });
  }));
  function Page() {
    const [timeline, setTimeline] = useState(first);
    now.timeline = timeline; now.set = setTimeline;
    const value = { timeline, change: (next: Timeline) => { now.steps += 1; setTimeline(next); }, amend: setTimeline, projectId: 1, mediaById: new Map([[60, { id: 60, duration: 9.2 }]]), panels: { left: { engineRef: { current: { playRange } } } } } as unknown as EditorStore;
    return <EditorContext.Provider value={value}><EffectSoundsPart/><EffectSoundsHost/></EditorContext.Provider>;
  }
  render(<Page/>);
  return { asked, now, playRange };
}
afterEach(() => vi.unstubAllGlobals());

describe('Sounds of the effects', () => {
  it('are off until asked for, then come as one step, and one can be left out', async () => {
    const { asked, now, playRange } = show(video());
    expect(asked).toEqual([]);
    await userEvent.click(screen.getByRole('switch', { name: /Sounds of the effects/ }));
    await waitFor(() => expect(effectSounds(now.timeline).map((sound) => sound.name)).toEqual(['Rain', 'Night']));
    expect(now.steps).toBe(1);
    await userEvent.click(screen.getByRole('button', { name: 'Play Night at 0:08' }));
    expect(playRange).toHaveBeenCalledWith(7.7, 14);
    await userEvent.click(screen.getByRole('checkbox', { name: /Rain/ }));
    expect(effectSounds(now.timeline).map((sound) => sound.name)).toEqual(['Night']);
    now.set({ ...now.timeline, layers: now.timeline.layers.map((layer) => (layer.id === 'main' ? { ...layer, items: [clip('one', 0, 'rain'), clip('two', 8, 'petals')] } : layer)) } as Timeline);
    await waitFor(() => expect(effectSounds(now.timeline).map((sound) => sound.name)).toEqual(['Breeze']), { timeout: 3000 });
    expect(asked).toHaveLength(2);
    await userEvent.click(screen.getByRole('switch', { name: /Sounds of the effects/ }));
    expect(now.timeline.layers).toHaveLength(1);
  });

  it('say so when they could not be made, and leave the video as it is', async () => {
    const { now } = show(video('snow', 5), true)  /* A length not made above. */;
    await userEvent.click(screen.getByRole('switch', { name: /Sounds of the effects/ }));
    expect((await screen.findByRole('alert')).textContent).toContain('The disk is full.');
    expect(now.timeline.layers).toHaveLength(1);
  });
});
