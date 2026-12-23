import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ExportDialog } from '../../src/editor/dialogs/ExportDialog';
import { SongPanel } from '../../src/editor/easy/SongPanel';
import { FeelPanel } from '../../src/editor/easy/FeelPanel';
import { SimpleContext } from '../../src/editor/layout';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import type { Timeline } from '../../src/timeline/model';

const clip = (id: string, media_id: number, start: number) => ({ id, media_id, start, in: 0, out: 10, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 } });
const line = (id: string, start: number) => ({ id, text: id, start, length: 3, transform: { x: 0.5, y: 0.8, scale: 1, opacity: 1, rotation: 0 } });
const timeline = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [clip('a', 1, 0), clip('b', 2, 10), clip('c', 3, 20)] },
  { id: 'lyric-titles', kind: 'text', items: [line('one', 1), line('two', 6)] },
  { id: 'song', kind: 'audio', items: [{ id: 's', asset_id: 'old', name: 'Old song', start: 0, in: 0, out: 30, speed: 1, volume: 1, muted: false, fade_in: 0, fade_out: 0, duck: false, source_length: 30 }] }] } as unknown as Timeline;
const tracks = [{ id: 't1', name: 'By the lake', artist: null, genre: null, seconds: 198, mood: 'romantic' }, { id: 't2', name: 'Drums', artist: null, genre: null, seconds: 60, mood: 'happy' }];

function show(what: React.ReactNode, leftTab: string, answers: Record<string, unknown> = {}) {
  const change = vi.fn(), calls: [string, unknown][] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push([url, init?.body ? JSON.parse(String(init.body)) : null]);
    const key = Object.keys(answers).find((part) => url.includes(part));
    return new Response(JSON.stringify(key ? answers[key] : {}), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  document.body.innerHTML = '<div class="ed-stage"></div>';
  const mediaById = new Map([1, 2, 3].map((id) => [id, { id, media_type: 'image' }]));
  render(<SimpleContext.Provider value={true}><EditorContext.Provider value={{ timeline, change, undo: vi.fn(), pause: vi.fn(), addMedia: vi.fn(), now: 0, projectId: 7, mediaById, panels: { left: { leftTab, timeline, library: tracks, libraryFolder: 'Music', listening: null, listen: vi.fn() } } } as unknown as EditorStore}>{what}</EditorContext.Provider></SimpleContext.Provider>);
  return { change, calls, last: () => change.mock.lastCall![0] as Timeline };
}
afterEach(() => vi.unstubAllGlobals());
const items = (value: Timeline, id: string) => value.layers.find((layer) => layer.id === id)!.items;

describe('Finish', () => {
  it('asks where it will be shown, makes it, then saves a copy to send', async () => {
    const { calls } = show(<ExportDialog timeline={timeline} projectId={7} projectName="Our day" withSound onNormalize={vi.fn()} onClose={vi.fn()} onOpen={vi.fn()}/>, '', { '/export': { job_id: 'j' }, '/status': { status: 'done', progress: 100, output_photo_id: 55 }, '/save-copy': { name: 'Our day.mp4' } });
    await userEvent.click(screen.getByRole('radio', { name: /Family and friends/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Make my video' }));
    expect((calls.find(([url]) => url.includes('/export'))![1] as Timeline).format).toMatchObject({ width: 1280, height: 720 });
    await userEvent.click(await screen.findByRole('button', { name: 'Show the file' }, { timeout: 3000 }));
    expect(calls.at(-1)![0]).toContain('/api/photos/55/save-copy');
    expect(await screen.findByText(/Saved in Downloads as Our day.mp4/)).toBeTruthy();
  });
  it('sends on WhatsApp or through the share menu, whichever this Mac has', async () => {
    const share = vi.fn(async () => null as string | null); window.kanaaMac = { share };
    try {
      const { calls } = show(<ExportDialog timeline={timeline} projectId={7} projectName="Our day" withSound onNormalize={vi.fn()} onClose={vi.fn()} onOpen={vi.fn()}/>, '', { '/export': { job_id: 'j' }, '/status': { status: 'done', progress: 100, output_photo_id: 55 }, '/send-ways': { whatsapp: true }, '/whatsapp': { opened: true } });
      await userEvent.click(screen.getByRole('button', { name: 'Make my video' }));
      await userEvent.click(await screen.findByRole('button', { name: 'Send on WhatsApp' }, { timeout: 3000 }));
      expect(calls.at(-1)![0]).toContain('/api/photos/55/whatsapp'); expect(await screen.findByText(/WhatsApp is opening with your video/)).toBeTruthy();
      await userEvent.click(screen.getByRole('button', { name: 'AirDrop, Mail and more' }));
      expect(share).toHaveBeenCalledWith(55, expect.objectContaining({ x: expect.any(Number) }));
      share.mockResolvedValueOnce('The video could not be prepared for sending.');
      await userEvent.click(screen.getByRole('button', { name: 'AirDrop, Mail and more' }));
      expect((await screen.findByRole('alert')).textContent).toContain('could not be prepared');
    } finally { delete window.kanaaMac; }
  });
  it('offers no sending where there is none', async () => {
    show(<ExportDialog timeline={timeline} projectId={7} projectName="Our day" withSound onNormalize={vi.fn()} onClose={vi.fn()} onOpen={vi.fn()}/>, '', { '/export': { job_id: 'j' }, '/status': { status: 'done', progress: 100, output_photo_id: 55 } });
    await userEvent.click(screen.getByRole('button', { name: 'Make my video' }));
    expect(await screen.findByRole('button', { name: 'Show the file' }, { timeout: 3000 })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /WhatsApp|AirDrop/ })).toBeNull();
  });
  it('makes a tall piece for a status without touching the project', async () => {
    const { calls, change } = show(<ExportDialog timeline={timeline} projectId={7} projectName="Our day" withSound onNormalize={vi.fn()} onClose={vi.fn()} onOpen={vi.fn()}/>, '', { '/export-short': { job_id: 'j' } });
    await userEvent.click(screen.getByRole('radio', { name: /Status, Reels or Shorts/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Make my video' }));
    expect(calls.find(([url]) => url.includes('/export-short'))![1]).toMatchObject({ start: 0, end: 30, look: true }); expect(change).not.toHaveBeenCalled();
  });
});

describe('Export in All tools', () => {
  it('says how big each size really is', async () => {
    show(<SimpleContext.Provider value={false}><ExportDialog timeline={timeline} projectId={7} projectName="Our day" withSound onNormalize={vi.fn()} onClose={vi.fn()} onOpen={vi.fn()}/></SimpleContext.Provider>, '');
    const size = () => screen.getByText(/long · about/).textContent;
    expect(size()).toContain('about 60 MB');
    await userEvent.click(screen.getByRole('button', { name: /720p/ })); expect(size()).toContain('about 34 MB');
    await userEvent.click(screen.getByRole('button', { name: /4K/ })); expect(size()).toContain('about 188 MB');
  });
});

describe('Song', () => {
  const pick = async () => { await userEvent.click(screen.getByRole('button', { name: 'Change the song' })); await userEvent.click(screen.getByRole('button', { name: 'Use: By the lake' })); await screen.findByRole('alertdialog'); };
  const answers = { '/use': { asset_id: 'new', duration: 198, name: 'By the lake' } };
  it('asks about the old lyrics before anything changes', async () => {
    const { change, last } = show(<SongPanel/>, 'audio', answers);
    await pick(); expect(change).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'Take the lyrics off' }));
    expect(items(last(), 'lyric-titles')).toHaveLength(0); expect(items(last(), 'song')).toMatchObject([{ asset_id: 'new', out: 30 }]);
  });
  it('keeps the old song when asked to', async () => {
    const { change } = show(<SongPanel/>, 'audio', answers);
    await pick(); await userEvent.click(screen.getByRole('button', { name: 'Keep my old song' }));
    expect(change).not.toHaveBeenCalled(); expect(screen.queryByRole('alertdialog')).toBeNull();
  });
  it('finds songs by mood', async () => {
    show(<SongPanel/>, 'audio'); await userEvent.click(screen.getByRole('button', { name: 'Change the song' }));
    await userEvent.click(screen.getByRole('button', { name: 'Happy' }));
    expect(screen.queryByText('By the lake')).toBeNull(); expect(screen.getByText('Drums')).toBeTruthy();
  });
});

describe('Feel', () => {
  it('changes the whole video at once and remembers the feel', async () => {
    const { last } = show(<FeelPanel/>, 'themes');
    await userEvent.click(screen.getByRole('button', { name: /Calm/ }));
    expect(last().feel).toBe('calm'); expect(items(last(), 'main').map((item) => (item as { transition_in?: { kind: string } }).transition_in?.kind)).toEqual([undefined, 'crossfade', 'crossfade']);
    expect(screen.getByRole('status').textContent).toContain('Your video now feels Calm.');
  });
});
