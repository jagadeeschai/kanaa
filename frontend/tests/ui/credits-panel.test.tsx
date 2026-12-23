import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CreditsPanel } from '../../src/editor/CreditsPanel';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import type { Timeline } from '../../src/timeline/model';
import type { Photo } from '../../src/types/photo';

const asked = vi.fn();
vi.mock('../../src/api/client', () => ({ photoThumbUrl: (id: number) => `/thumb/${id}`, uploadMedia: vi.fn(),
  requestJson: vi.fn(async (url: string, init: RequestInit) => { asked(url, JSON.parse(String(init.body))); return { id: 99, width: 960, height: 960 }; }) }));
const timeline = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [{ id: 'a', media_id: 1, start: 0, in: 0, out: 60, speed: 1, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1 } }] },
  { id: 'lyric-titles', kind: 'text', items: [{ id: 'lyric-line-1', start: 12, length: 4, text: 'வா', size: 40 }, { id: 'lyric-line-2', start: 30, length: 4, text: 'வா', size: 40 }] }] } as unknown as Timeline;
const photo = { id: 5, filename: 'poet.jpg', media_type: 'image', width: 800, height: 1000 } as Photo;
let project = 0;

function panel() {
  const change = vi.fn(), addMedia = vi.fn();
  render(<EditorContext.Provider value={{ timeline, change, addMedia, seek: vi.fn(), now: 20, projectId: ++project } as unknown as EditorStore}><CreditsPanel pictures={[photo]} projectName="Vennilave"/></EditorContext.Provider>);
  return { change, addMedia, ids: () => (change.mock.lastCall![0] as Timeline).layers.flatMap((layer) => (layer.items as { id: string }[]).map((item) => item.id)) };
}

describe('The Credits panel', () => {
  beforeEach(() => { localStorage.clear(); asked.mockClear(); });

  it('needs a name, then puts the whole set in the video and remembers the names', async () => {
    const { ids } = panel();
    expect((screen.getByRole('button', { name: 'Add credits' }) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByRole('textbox', { name: 'Name 1' }), 'Poet');
    await userEvent.click(screen.getByRole('button', { name: 'Add credits' }));
    expect(screen.getByRole('status').textContent).toBe('Credits are in the whole video.');
    expect(ids()).toEqual(expect.arrayContaining(['credit-open-1', 'credit-corner-1', 'credit-end-names']));
    expect(JSON.parse(localStorage.getItem('kanaa.credits')!).roles[0].name).toBe('Poet');
  });

  it('makes a person’s picture a line drawing and adds the People card at the playhead', async () => {
    const { change, ids } = panel();
    await userEvent.type(screen.getByRole('textbox', { name: 'Name 1' }), 'Poet');
    expect((screen.getByRole('button', { name: 'People' }) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Add a picture: Poet' }));
    await userEvent.click(screen.getByRole('button', { name: 'Use poet.jpg' }));
    await userEvent.click(screen.getByRole('button', { name: 'Drawings' }));
    await userEvent.click(screen.getByRole('button', { name: 'People' }));
    await waitFor(() => expect(change).toHaveBeenCalledOnce());
    expect(asked).toHaveBeenCalledWith('/api/photos/5/portrait', { style: 'drawing', frame: 'round' });
    expect(ids().some((id) => /^credit-people-.*-picture-1$/.test(id))).toBe(true);
  });

  it('asks for a picture before adding Picture and names', async () => {
    const { change, ids } = panel();
    await userEvent.type(screen.getByRole('textbox', { name: 'Name 1' }), 'Poet');
    await userEvent.click(screen.getByRole('button', { name: 'Picture and names' }));
    expect(change).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'Use poet.jpg' }));
    await waitFor(() => expect(change).toHaveBeenCalledOnce());
    expect(asked).not.toHaveBeenCalled();
    expect(ids().some((id) => /^credit-poster-.*-names$/.test(id))).toBe(true);
  });
});
