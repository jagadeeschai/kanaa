import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { WordsPanel } from '../../src/editor/easy/WordsPanel';
import { SimpleContext } from '../../src/editor/layout';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import type { Timeline } from '../../src/timeline/model';

const line = (id: string, start: number) => ({ id, start, length: 3, text: 'வா வா', style: 'shadow', position: 'bottom', color: '#ffffff', size: 44 });
const timeline = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [{ id: 'a', media_id: 1, start: 0, in: 0, out: 10, speed: 1, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1 } }] },
  { id: 'lyric-titles', kind: 'text', items: [line('l1', 1)] }, { id: 'lyrics-answer', kind: 'text', items: [line('l2', 4)] },
  { id: 'other', kind: 'text', items: [line('title', 0)] }] } as unknown as Timeline;

function panel(id: string) {
  const change = vi.fn(), undo = vi.fn(), onChange = vi.fn();
  const text = timeline.layers.flatMap((layer) => layer.items as { id: string }[]).find((item) => item.id === id);
  document.body.innerHTML = '<div class="ed-stage"></div>';
  render(<SimpleContext.Provider value={true}><EditorContext.Provider value={{ timeline, change, undo, panels: { text: { text, onChange, onShow: vi.fn() } } } as unknown as EditorStore}><WordsPanel/></EditorContext.Provider></SimpleContext.Provider>);
  const texts = () => (change.mock.lastCall![0] as Timeline).layers.flatMap((layer) => (layer.kind === 'text' ? layer.items : []));
  return { change, undo, onChange, texts };
}

describe('The simple panel for words', () => {
  it('changes every lyric, says so, and undoes from the message', async () => {
    const { texts, undo } = panel('l1');
    await userEvent.click(screen.getByRole('button', { name: /Rise up/ }));
    expect(texts().map((item) => item.enter?.preset)).toEqual(['word-rise', 'word-rise', undefined]);
    expect(screen.getByRole('status').textContent).toContain('All 2 lyrics changed.');
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(undo).toHaveBeenCalledOnce();
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('changes only this one when asked', async () => {
    const { texts } = panel('l1');
    await userEvent.click(screen.getByRole('button', { name: 'Only this one' }));
    await userEvent.click(screen.getByRole('button', { name: 'Gold' }));
    expect(texts().map((item) => item.fill?.kind)).toEqual(['gold', undefined, undefined]);
  });

  it('a title has no choices about lyrics', () => {
    panel('title');
    expect(screen.queryByText('All lyrics')).toBeNull();
    expect(screen.queryByText('Light up as sung')).toBeNull();
    expect(screen.getByText('How it appears')).toBeTruthy();
  });

  it('never saves an empty line', () => {
    const { onChange } = panel('l1');
    const box = screen.getByRole('textbox');
    fireEvent.change(box, { target: { value: ' ' } });
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.blur(box);
    expect((box as HTMLTextAreaElement).value).toBe('வா வா');
  });

  it('cinematic depth is for every lyric at once, and another way in takes its place', async () => {
    const before = { transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, enter: null, exit: null, position: 'bottom', own: [] };
    const plain = timeline.layers;
    try {
      timeline.layers = plain.map((layer) => (layer.kind !== 'text' || layer.id === 'other' ? layer : { ...layer, items: layer.items.map((item) => ({ ...item, position: 'center', enter: { preset: 'fly-through', duration: 0.4 }, lyric_depth: { way: 'front', before } })) })) as Timeline['layers'];
      const { texts } = panel('l1');
      const depth = screen.getByRole('switch', { name: /Cinematic depth/ }) as HTMLInputElement;
      expect(depth.checked).toBe(true);
      await userEvent.click(screen.getByRole('button', { name: /Softly/ }));
      expect(texts().map((item) => [item.enter?.preset, item.lyric_depth ?? null, item.position])).toEqual([['fade', null, 'bottom'], ['fade', null, 'bottom'], [undefined, null, 'bottom']]);
      await userEvent.click(depth);
      expect(texts().map((item) => item.enter ?? null)).toEqual([null, null, null]);
      await userEvent.click(screen.getByRole('button', { name: 'Only this one' }));
      expect(screen.queryByRole('switch', { name: /Cinematic depth/ })).toBeNull();
    } finally { timeline.layers = plain; }
  });

  it('asks Kanaa to look at the pictures when it is turned on', async () => {
    const asked = vi.fn();
    window.addEventListener('kanaa:lyric-depth', asked);
    panel('l1');
    await userEvent.click(screen.getByRole('switch', { name: /Cinematic depth/ }));
    expect(asked).toHaveBeenCalledOnce();
    window.removeEventListener('kanaa:lyric-depth', asked);
  });
});
