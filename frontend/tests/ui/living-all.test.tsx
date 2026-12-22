import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { cancelRenderJob, listPhotos, requestJson, waitForJob } from '../../src/api/client';
import type { Photo } from '../../src/types/photo';
import { LivingAllHost, openLivingAll } from '../../src/editor/LivingAllDialog';
import { loadRestOfLibrary } from '../../src/editor/hooks/useUsedMedia';
import { EditorContext } from '../../src/editor/state/EditorContext';
import type { Timeline } from '../../src/timeline/model';

vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(async () => ({})), getFocus: vi.fn(async () => ({ x: 0.4, y: 0.4, faces: 1 })), getPhoto: vi.fn(async (id: number) => ({ id, filename: `made ${id}`, media_type: 'video', duration: 20 })),
  getSongBeats: vi.fn(), listPhotos: vi.fn(), photoThumbUrl: (id: number) => `/thumb/${id}`, requestJson: vi.fn(), waitForJob: vi.fn() }));
const photo = (id: number) => ({ id, filename: `AI scene ${id}.png`, media_type: 'image', width: 1536, height: 1024 }) as unknown as Photo;
const clip = (id: string, media_id: number, start: number, out: number) => ({ id, media_id, start, in: 0, out, speed: 1, volume: 1, muted: true, fade_in: 0, fade_out: 0, transform: { x: 0.5, y: 0.5, scale: 1.2, opacity: 1, rotation: 0 }, adjust: { rotation: 0 } });
const video = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [clip('a', 1, 0, 6), clip('b', 2, 6, 24)] }] } as unknown as Timeline;
const change = vi.fn();

function Editor() {
  const [timeline, setTimeline] = useState(video);
  const [media, setMedia] = useState(new Map([[1, photo(1)], [2, photo(2)]]));
  const store = { timeline, projectId: 5, mediaById: media, change: (next: Timeline) => { change(next); setTimeline(next); }, addMedia: (item: Photo) => setMedia((now) => new Map(now).set(item.id, item)) };
  return <EditorContext.Provider value={store as never}><LivingAllHost/></EditorContext.Provider>;
}
const open = () => { render(<Editor/>); act(() => openLivingAll()); };

describe('Bring all photos to life', () => {
  afterEach(() => { change.mockReset(); vi.mocked(requestJson).mockReset(); vi.mocked(waitForJob).mockReset(); });

  it('shows the plan first, then makes every shot and changes the video once', async () => {
    let made = 100;
    vi.mocked(requestJson).mockImplementation(async () => ({ output_photo_id: (made += 1) }));
    open();
    expect(screen.getByText(/4 shots/)).toBeTruthy();
    expect(change).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Bring them to life' }));
    await waitFor(() => expect(screen.getByText(/2 pictures came to life/)).toBeTruthy());
    expect(change).toHaveBeenCalledTimes(1);
    expect(change.mock.calls[0][0].layers[0].items.map((item: { media_id: number }) => item.media_id)).toEqual([101, 102, 103, 104]);
  });

  it('leaves out an unticked picture, and one that could not be made', async () => {
    vi.mocked(requestJson).mockRejectedValue(new Error('This picture is missing.'));
    open();
    fireEvent.click(screen.getByRole('checkbox', { name: 'AI scene 2.png' }));
    expect(screen.getByText(/1 shots/)).toBeTruthy();
    fireEvent.click(screen.getByRole('checkbox', { name: 'AI scene 1.png' }));
    expect(screen.getByText('Nothing here is left to bring to life.')).toBeTruthy();
    fireEvent.click(screen.getByRole('checkbox', { name: 'AI scene 1.png' }));
    fireEvent.click(screen.getByRole('button', { name: 'Bring them to life' }));
    await waitFor(() => expect(screen.getByText('This picture is missing.')).toBeTruthy());
    expect(requestJson).toHaveBeenCalledTimes(1);
    expect(change).not.toHaveBeenCalled();
  });

  it('stops when asked, leaving the video as it was', async () => {
    let fail = (_: Error) => {};
    vi.mocked(requestJson).mockResolvedValue({ job_id: 'j1' });
    vi.mocked(waitForJob).mockImplementation(() => new Promise((_, reject) => { fail = reject; }));
    open();
    fireEvent.click(screen.getByRole('button', { name: 'Bring them to life' }));
    await waitFor(() => expect(waitForJob).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(cancelRenderJob).toHaveBeenCalledWith('j1');
    await act(async () => fail(new Error('Cancelled.')));
    await waitFor(() => expect(screen.getByText(/^Stopped/)).toBeTruthy());
    expect(change).not.toHaveBeenCalled();
  });
});

describe('The media library', () => {
  it('loads what is older than the first page, once each', async () => {
    vi.mocked(listPhotos).mockImplementation(async ({ offset }: Record<string, string | number | undefined> = {}) => ({ photos: offset === 500 ? [photo(2), photo(3)] : [photo(4)], total: 1001 }) as never);
    let media = [photo(1), photo(2)];
    await loadRestOfLibrary(1001, (next) => { media = typeof next === 'function' ? next(media) : next; }, () => false);
    expect(media.map((item) => item.id)).toEqual([1, 2, 3, 4]);
    expect(vi.mocked(listPhotos).mock.calls.map(([filter]) => filter?.offset)).toEqual([500, 1000]);
  });
});
