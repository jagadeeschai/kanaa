import { expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import { CompareIdeas } from '../../src/editor/inspectors/CompareIdeas';
import { startHistory, commit, undo } from '../../src/timeline/history';
import type { TextItem, Timeline } from '../../src/timeline/model';

it('auditions the selected passage before committing the editable comparison once', async () => {
  const source = { id: 'idea', text: 'Context', start: 1, length: 2, graphic: { kind: 'diagram', style: 'warm-paper',
    diagram_nodes: [{ id: 'n', label: 'river' }, { id: 'other', label: 'bank' }] } } as TextItem;
  const clip = { id: 'voice', start: 0, in: 0, out: 4, speed: 1 };
  const timeline = { format: { width: 640, height: 360, fps: 24 }, layers: [
    { kind: 'video', items: [clip] }, { kind: 'text', id: 'original', items: [source] },
  ] } as Timeline;
  let history = startHistory(timeline);
  const change = vi.fn(next => { history = commit(history, next); });
  const engine = { currentTime: 0, playRange: vi.fn(), seek: vi.fn(), pause: vi.fn() };
  const left = { timeline, mainClips: [clip], wordSelection: new Set(), newId: () => crypto.randomUUID(), change,
    tokens: ['the', 'context'].map((text, i) => ({ text, key: text, clipId: 'voice', from: 1+i, to: 2+i })),
    engineRef: { current: engine }, timelineRef: { current: timeline }, setSelectedId: vi.fn() };
  const fetchPreview = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(new Uint8Array([1])));
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:comparison');
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
  render(<EditorContext.Provider value={{ timeline, panels: { left } } as unknown as EditorStore}><CompareIdeas source={source}/></EditorContext.Provider>);
  fireEvent.click(screen.getByRole('button', { name: 'Compare labels side by side' }));
  fireEvent.change(screen.getByLabelText('Right side · river'), { target: { value: 'savings' } });
  const apply = screen.getByRole('button', { name: 'Apply' }) as HTMLButtonElement;
  await waitFor(() => expect(apply.disabled).toBe(false), { timeout: 5000 });
  const draft = JSON.parse(String(fetchPreview.mock.calls[0][1]?.body)).text;
  expect(draft.graphic.comparison_labels).toEqual({ n: 'savings' });
  expect(draft.graphic.step_times).toEqual([0, 1]);
  fireEvent.click(screen.getByRole('button', { name: 'Preview with voice' }));
  await waitFor(() => expect(engine.playRange).toHaveBeenCalledWith(1, 3));
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(apply);
  expect(change).toHaveBeenCalledTimes(1);
  expect(history.present.layers[2].name).toBe('Comparison');
  expect(undo(history).present).toBe(timeline);
});
