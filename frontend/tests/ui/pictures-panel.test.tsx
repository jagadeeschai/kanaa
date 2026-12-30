import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PicturesPanel } from '../../src/editor/easy/PicturesPanel';
import { SimpleContext } from '../../src/editor/layout';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import { mainLayer, type Timeline } from '../../src/timeline/model';

const clip = (id: string, media_id: number, start: number, more = {}) => ({ id, media_id, start, in: 0, out: 5, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0,
  transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 }, ...more });
const timeline = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [clip('a', 1, 0), clip('b', 2, 5), clip('c', 3, 10)] },
  { id: 'song', kind: 'audio', items: [{ id: 's', media_id: 9, start: 0, in: 0, out: 15, speed: 1 }] }] } as unknown as Timeline;
const media = [1, 2, 3, 4].map((id) => ({ id, filename: `scene ${id}.png`, media_type: 'image', width: 1920, height: 1080 }));
const orders: CustomEvent[] = [];
const listen = (event: Event) => orders.push(event as CustomEvent);
afterEach(() => { window.removeEventListener('kanaa:living', listen); orders.length = 0; });

function panel(id: string) {
  const change = vi.fn(), undo = vi.fn();
  document.body.innerHTML = '<div class="ed-stage"></div>';
  window.addEventListener('kanaa:living', listen);
  const bindings = { clip: mainLayer(timeline).items.find((item) => item.id === id), backgrounds: [...media, { ...media[0], id: 5, filename: 'scene 1 (living picture).mp4', absolute_path: '/media/living-1a.mp4', media_type: 'video' }], onShow: vi.fn() };
  render(<SimpleContext.Provider value={true}><EditorContext.Provider value={{ timeline, change, undo, addMedia: vi.fn(), pause: vi.fn(), mediaById: new Map(media.map((item) => [item.id, item])), panels: { clip: bindings } } as unknown as EditorStore}><PicturesPanel/></EditorContext.Provider></SimpleContext.Provider>);
  return { change, undo, pictures: () => mainLayer(change.mock.lastCall![0] as Timeline).items };
}

describe('The simple panel for pictures', () => {
  it('puts another picture in the same place, offering only real pictures', async () => {
    const { pictures } = panel('b');
    await userEvent.click(screen.getByRole('button', { name: 'Change picture' }));
    expect(screen.queryByRole('button', { name: /living picture/ })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'scene 4.png' }));
    expect(pictures().map((item) => [item.media_id, item.start])).toEqual([[1, 0], [4, 5], [3, 10]]);
  });

  it('asks for a camera move from this picture, a little longer than it shows', async () => {
    panel('b');
    await userEvent.click(screen.getByRole('button', { name: 'Move closer' }));
    expect(orders[0].detail).toMatchObject({ clipId: 'b', picture: 2, seconds: 6.2, shot: true, choice: { move: 'push-in' } });
  });

  it('asks whom the dust is for only when there is some', () => {
    panel('b');
    expect(screen.queryByAltText('The picture: tap the people you mean')).toBeNull();
  });

  it('changes how all pictures arrive, and says so with Undo', async () => {
    const { pictures, undo } = panel('b');
    await userEvent.click(screen.getByRole('button', { name: 'All pictures' }));
    await userEvent.click(screen.getByRole('button', { name: 'Melt' }));
    expect(pictures().map((item) => item.transition_in?.kind)).toEqual([undefined, 'crossfade', 'crossfade']);
    const said = screen.getByRole('status');
    expect(said.textContent).toContain('All 2 pictures changed.');
    await userEvent.click(within(said).getByRole('button', { name: 'Undo' }));
    expect(undo).toHaveBeenCalledOnce();
  });

  it('colours only this one unless asked', async () => {
    const { pictures } = panel('b');
    await userEvent.click(screen.getByRole('button', { name: 'Warm' }));
    expect(pictures().map((item) => item.look)).toEqual([undefined, 'warm', undefined]);
  });

  it('stays longer by taking time from the next picture', () => {
    const { pictures } = panel('b');
    fireEvent.change(screen.getByRole('slider'), { target: { value: '7' } });
    expect(pictures().map((item) => item.start)).toEqual([0, 5, 12]);
  });

  it('lets it rain in this picture, its camera standing still as before', async () => {
    const { change } = panel('b');
    await userEvent.click(screen.getByRole('button', { name: 'Rain' }));
    expect(orders[0].detail).toMatchObject({ clipId: 'b', picture: 2, choice: { move: 'still', weather: 'rain', weather_amount: 0.6 } });
    expect(change).not.toHaveBeenCalled();
  });

  it('lets it rain in every picture as one piece of work', async () => {
    const asked: CustomEvent[] = [], hear = (event: Event) => asked.push(event as CustomEvent);
    window.addEventListener('kanaa:feel-moves', hear);
    panel('b');
    await userEvent.click(screen.getByRole('button', { name: 'All pictures' }));
    await userEvent.click(screen.getByRole('button', { name: 'Falling petals' }));
    window.removeEventListener('kanaa:feel-moves', hear);
    expect(orders).toHaveLength(0);
    expect(asked[0].detail).toMatchObject({ why: 'weather', moves: [{ clipId: 'a' }, { clipId: 'b' }, { clipId: 'c' }] });
  });

  it('the first picture has nothing to arrive from', () => {
    panel('a');
    expect(screen.queryByText('How it arrives')).toBeNull();
  });
});
