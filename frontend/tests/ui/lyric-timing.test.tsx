import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { cancelRenderJob, getJobStatus, requestJson } from '../../src/api/client';
import { LyricTimingHost, openLyricTiming } from '../../src/editor/LyricTimingDialog';
import { EditorContext } from '../../src/editor/state/EditorContext';
import type { Timeline } from '../../src/timeline/model';

vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(async () => ({})), getJobStatus: vi.fn(), requestJson: vi.fn(), songUrl: (id: string) => `/song/${id}` }));
vi.mock('../../src/components/TallVersion', () => ({ phaseText: (text: string) => text }));
const line = (id: string, start: number) => ({ id, start, length: 3, text: `line ${id}`, style: 'shadow', position: 'bottom', color: '#ffffff', size: 40 });
const video = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [] }, { id: 'lyric-titles', kind: 'text', items: [line('a', 5), line('b', 10), line('c', 20)] },
  { id: 'song', kind: 'audio', items: [{ id: 's', asset_id: 'f'.repeat(32), name: 'song', start: 0, in: 0, out: 60, speed: 1, volume: 1 }] }] } as unknown as Timeline;
const heard = (start: number, sure = true) => ({ start, end: start + 2, words: [0, 1], clear: 0.9, sure });
const change = vi.fn();

function Editor({ projectId = 5, start = video }: { projectId?: number; start?: Timeline }) {
  const [timeline, setTimeline] = useState(start);
  return <EditorContext.Provider value={{ timeline, projectId, pause: vi.fn(), change: (next: Timeline) => { change(next); setTimeline(next); } } as never}><LyricTimingHost/></EditorContext.Provider>;
}
const answer = (lines: object[], shift = 0) => vi.mocked(getJobStatus).mockResolvedValue({ status: 'done', progress: 100, timing: { lines, shift, voice: true } } as never);
const listen = () => { act(() => openLyricTiming()); fireEvent.click(screen.getByRole('button', { name: 'Listen' })); };

describe('Fix my lyric timing', () => {
  beforeEach(() => { vi.mocked(requestJson).mockImplementation(async (url, init) => ((init as RequestInit | undefined)?.method === 'POST' ? { job_id: 'j1' } : { model: true, voice: true })); });
  afterEach(() => { vi.clearAllMocks(); });

  it('shows what would move, and moves it as one change only when asked', async () => {
    answer([heard(5.05), heard(11), heard(23, false)]);
    render(<Editor/>); listen();
    expect(await screen.findByText('These will move', undefined, { timeout: 3000 })).toBeTruthy();
    expect(screen.getByText('1 lines are already on time.')).toBeTruthy();
    expect(change).not.toHaveBeenCalled();
    expect((screen.getByRole('checkbox', { name: 'line b' }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByRole('checkbox', { name: 'line c' }) as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByRole('checkbox', { name: 'line c' }));
    fireEvent.click(screen.getByRole('button', { name: 'Move 2 lines' }));
    expect(change).toHaveBeenCalledTimes(1);
    expect(change.mock.calls[0][0].layers[1].items.map((item: { start: number }) => item.start)).toEqual([5, 11, 23]);
    expect(screen.getByText('2 lines moved. ⌘Z undoes them all.')).toBeTruthy();
  });

  it('suggests nothing when the song could not be followed', async () => {
    answer([heard(8, false), heard(11, false), heard(23, false)]);
    render(<Editor/>); listen();
    expect(await screen.findByText(/could not follow this song/, undefined, { timeout: 3000 })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^Move/ })).toBeNull();
  });

  it('says when the lyrics are already on time', async () => {
    answer([heard(5), heard(10), heard(20)]);
    render(<Editor/>); listen();
    expect(await screen.findByText('Your lyrics are already on time.', undefined, { timeout: 3000 })).toBeTruthy();
  });

  it('stops, and tells what went wrong, changing nothing', async () => {
    vi.mocked(getJobStatus).mockResolvedValue({ status: 'running', progress: 20, phase: 'Listening for each line' } as never);
    render(<Editor/>); listen();
    expect(await screen.findByText(/Listening for each line/, undefined, { timeout: 3000 })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(cancelRenderJob).toHaveBeenCalledWith('j1');
    expect(await screen.findByText('Stopped. Nothing was changed.', undefined, { timeout: 3000 })).toBeTruthy();
    vi.mocked(getJobStatus).mockResolvedValue({ status: 'failed', progress: 20, error: 'This song could not be read.' } as never);
    fireEvent.click(screen.getByRole('button', { name: 'Listen again' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe('This song could not be read.'), { timeout: 3000 });
    expect(change).not.toHaveBeenCalled();
  });

  it('asks for nothing without a song and lyrics, and says before a download', async () => {
    vi.mocked(requestJson).mockResolvedValue({ model: false, voice: true });
    const { unmount } = render(<Editor/>); act(() => openLyricTiming());
    expect(await screen.findByRole('button', { name: 'Download and listen' })).toBeTruthy();
    unmount();
    render(<Editor start={{ ...video, layers: video.layers.slice(0, 1) }}/>); act(() => openLyricTiming());
    expect(screen.getByText('This needs a video with a song and its lyrics.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /isten$/ })).toBeNull();
  });
});
