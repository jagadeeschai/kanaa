import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { getAISettings, requestJson, uploadVideoAudio } from '../../src/api/client';
import { openSeveralSongs, SeveralSongsHost } from '../../src/components/SeveralSongs';

vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(), getAISettings: vi.fn(), getJobStatus: vi.fn(), requestJson: vi.fn(), uploadMedia: vi.fn(), uploadVideoAudio: vi.fn(),
  listMediaFolders: vi.fn(async () => ({ folders: [] })), listPhotos: vi.fn(async (filter: { folder?: string }) => ({ photos: filter.folder === 'Brand' ? [] : [11, 12].map((id) => ({ id, filename: `photo ${id}` })) })), photoThumbUrl: (id: number) => `/thumb/${id}` }));
const words = Array.from({ length: 8 }, (_, n) => `[00:${10 + n * 5}.00]line ${n}`).join('\n');
const room = { free: 40e9, spare: 5e9, a_second: 7.5e6 };
const scene = (n: number) => ({ start: n * 20, visual: `scene ${n}`, media_id: 70 + n, drawn: true, lines: [`words ${n}`] });
const song = (id: string, more = {}) => ({ id, name: id, seconds: 108, state: 'waiting', step: null, note: null, unsure: 0, project_id: null, progress: 0, phase: null, missing: 0, scenes: [], ...more });
let batch: any = null;
let asked: [string, any][] = [];
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const file = (name: string, text = 'x') => { const made = new File([text], name); made.text = async () => text; return made; };
const last = (url: string) => asked.filter(([each]) => each === url).pop()?.[1];
async function toPictures(files = [file('Nila.mp3'), file('Mazhai.mp3'), file('Mazhai.lrc', words), file('Nila.lrc', words)]) {
  render(<SeveralSongsHost onOpen={vi.fn()}/>);
  act(() => openSeveralSongs(files));
  await waitFor(() => expect((screen.getByRole('button', { name: 'Next' }) as HTMLButtonElement).disabled).toBe(false));
  click('Next');
  await screen.findByText('How do they feel?');
}

describe('Several songs', () => {
  beforeEach(() => {
    localStorage.clear(); batch = null; asked = [];
    vi.mocked(getAISettings).mockResolvedValue({ configured: true, local: false, text_configured: false, model: 'pretend' } as never);
    let n = 0;
    vi.mocked(uploadVideoAudio).mockImplementation(async () => ({ asset_id: String(n++).repeat(32), duration: 108 }));
    vi.mocked(requestJson).mockImplementation(async (url, init) => {
      if (init?.method) asked.push([url, init.body ? JSON.parse(init.body as string) : init.method]);
      if (init?.method === 'DELETE') batch = null;
      if (url === '/api/song-batch' && init?.method === 'POST') batch = { id: 'b', state: 'working', ai: true, songs: [song('Nila', { state: 'working', step: 'listen', progress: 40 }), song('Mazhai')] };
      if (url === '/api/song-styles') return { saved: [{ id: 's1', name: 'Quiet evening', media_id: null, style: { mood: 'calm', words: { letters: {}, enter: [], glide: null, karaoke: null }, pictures: {}, lights: null, whole: {} } }], videos: [] };
      return url === '/api/song-batch' ? { batch, room } : { id: 9 };
    });
  });
  afterEach(() => { vi.clearAllMocks(); });

  it('takes songs and words together, counts every picture, and starts them all', async () => {
    await toPictures();
    fireEvent.change(screen.getByLabelText('Sung by', { selector: '.songs-different details:nth-child(2) input' }), { target: { value: 'Priya' } });
    fireEvent.click(await screen.findByRole('button', { name: /^Quiet evening/ }));
    click('Next');
    expect(await screen.findByText('8 pictures will be made and paid for on your AI account (pretend).')).toBeTruthy();
    expect(screen.getByText('They need about 2 GB on this Mac. 40 GB is free.')).toBeTruthy();
    click('Make 8 pictures');
    expect(await screen.findByText('0 of 2 ready')).toBeTruthy();
    const sent = last('/api/song-batch');
    expect(sent.songs.map((each: any) => [each.name, each.cues.length, each.credits, each.like, each.feel])).toEqual([['Nila', 8, {}, { style_id: 's1' }, 'calm'], ['Mazhai', 8, { singers: 'Priya' }, { style_id: 's1' }, 'calm']]);
    expect([sent.pictures_to_make, sent.ai, sent.build.look]).toEqual([8, true, 'calm']);
  });

  it('waits for the words, and does not start what will not fit', async () => {
    render(<SeveralSongsHost onOpen={vi.fn()}/>);
    act(() => openSeveralSongs([file('Nila.mp3'), file('else.lrc', words), file('more.lrc', words)]));
    expect(await screen.findByText(/No song has the same name as: else.lrc, more.lrc/)).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Next' }) as HTMLButtonElement).disabled).toBe(true);
    click('The words: Nila');
    fireEvent.change(screen.getByLabelText('The words of Nila'), { target: { value: 'one\ntwo' } });
    room.free = 5.5e9;
    act(() => openSeveralSongs());
    click('Next'); click('Next');
    expect(await screen.findByText(/only 5 GB is free/)).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Make 2 pictures' }) as HTMLButtonElement).disabled).toBe(true);
    room.free = 40e9;
  });

  it('wants photos for every song when they are the person’s own', async () => {
    await toPictures();
    click('Next');
    fireEvent.click(screen.getByLabelText(/My photos/));
    fireEvent.click(await screen.findByRole('button', { name: 'photo 11' }));
    expect((screen.getByRole('button', { name: 'Make 2 videos' }) as HTMLButtonElement).disabled).toBe(true);
    click('Mazhai');
    fireEvent.click(await screen.findByRole('button', { name: 'photo 12' }));
    click('Make 2 videos');
    await screen.findByText('0 of 2 ready');
    expect([last('/api/song-batch').pictures_to_make, last('/api/song-batch').songs.map((each: any) => each.photos)]).toEqual([0, [[11], [12]]]);
  });

  it('looks at the songs one after another, and makes only what was turned down', async () => {
    batch = { id: 'b', state: 'look', ai: true, songs: [song('Nila', { state: 'ready', scenes: [scene(0), scene(1)] }), song('Mazhai', { state: 'ready', scenes: [scene(2)] }), song('Kadal', { state: 'failed', note: 'No.' })] };
    render(<SeveralSongsHost onOpen={vi.fn()}/>);
    fireEvent.click(await screen.findByRole('button', { name: 'Look at them' }));
    expect(await screen.findByText('Not ready yet: Kadal.')).toBeTruthy();
    fireEvent.click(screen.getAllByRole('button', { name: 'Make again' })[1]);
    fireEvent.change(screen.getByLabelText('What it should show, in English'), { target: { value: 'a boat' } });
    expect(screen.queryByText(/paid for/)).toBeNull();
    click('Next song');
    expect(screen.getByText('words 2')).toBeTruthy();
    expect(screen.getByText('1 picture will be made and paid for on your AI account (pretend).')).toBeTruthy();
    click('Make 1 picture');
    await waitFor(() => expect(last('/api/song-batch/go-on')).toEqual({ looks: { Nila: { swapped: {}, again: { 1: 'a boat' } } }, pictures_to_make: 1 }));
    const make = await screen.findByRole('button', { name: 'Make 2 videos' });
    expect(screen.getByText('words 0')).toBeTruthy();
    fireEvent.click(make);  // Nila alone has a new picture, and is shown; the other was looked at.
    await waitFor(() => expect(last('/api/song-batch/go-on')).toEqual({ looks: {}, pictures_to_make: 0 }));
  });

  it('says what is ready, opens a video, and tries again for the rest', async () => {
    batch = { id: 'b', state: 'finished', ai: true, songs: [song('Nila', { state: 'done', project_id: 9, unsure: 3 }), song('Mazhai', { state: 'failed', note: 'The provider limit was reached.', missing: 2 })] };
    const onOpen = vi.fn();
    render(<SeveralSongsHost onOpen={onOpen}/>);
    expect(await screen.findByText('1 lyric video is ready')).toBeTruthy();
    click('See them');
    expect(await screen.findByText('Ready to review. 3 lines to check')).toBeTruthy();
    expect(screen.getByText('The provider limit was reached.')).toBeTruthy();
    click('Try again and make 2 pictures');
    await waitFor(() => expect(last('/api/song-batch/try-again')).toEqual({ pictures_to_make: 2 }));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Open it: Nila' }) as HTMLButtonElement).disabled).toBe(false));
    click('Open it: Nila');
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith({ id: 9 }));
    expect(screen.queryByText('1 lyric video is ready')).toBeNull();
  });
});
