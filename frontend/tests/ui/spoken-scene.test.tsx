import { expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import { SpokenScene } from '../../src/editor/panels/tabs/SpokenScene';

it('reviews a spoken scene before committing one editable layer', async () => {
  const clip = { id: 'voice', start: 0, in: 1, out: 5, speed: 1 };
  const tokens = ['A', 'B'].map((text, i) => ({ key: text, text, clipId: clip.id, from: 1 + i, to: 2 + i }));
  const timeline = { format: { width: 640, height: 360, fps: 24 }, layers: [{ id: 'main', kind: 'video', items: [clip] }] };
  const change = vi.fn(), setSelectedId = vi.fn();
  const left = { timeline, tokens, mainClips: [clip], wordSelection: new Set(['A', 'B']), change, newId: () => crypto.randomUUID(),
    engineRef: { current: null }, timelineRef: { current: timeline }, setSelectedId };
  const fetchPreview = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(new Uint8Array([1, 2])));
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:preview');
  render(<EditorContext.Provider value={{ timeline, panels: { left } } as unknown as EditorStore}><SpokenScene/></EditorContext.Provider>);
  fireEvent.click(screen.getByRole('button', { name: 'Animate selected words' }));
  const apply = screen.getByRole('button', { name: 'Apply' }) as HTMLButtonElement;
  await waitFor(() => expect(apply.disabled).toBe(false), { timeout: 5000 });
  expect(fetchPreview.mock.calls[0][0]).toBe('/api/spoken-scene/preview');
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(apply);
  expect(change).toHaveBeenCalledTimes(1);
  const scene = change.mock.calls[0][0].layers[1].items[0];
  expect(scene.graphic.style).toBe('warm-paper');
  expect(scene.scene_anchor).toEqual({ clip_id: 'voice', from: 1, cue: 1, to: 3 });
  expect(setSelectedId).toHaveBeenCalledWith(scene.id);
});
