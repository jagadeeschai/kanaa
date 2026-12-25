import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { createProject, requestJson, saveVideoProject, takeLibraryTrack, uploadMedia } from '../../src/api/client';
import { MovieHost, openMovieMaker, useMovieLanding } from '../../src/components/MovieMaker';

const track = (id: string, mood: string) => ({ id, name: `Song ${id}`, seconds: 150, mood });
vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(async () => ({})), clipProxyUrl: (id: number) => `/proxy/${id}`, createMediaFolder: vi.fn(async (name: string) => ({ name })), createProject: vi.fn(), getJobStatus: vi.fn(async () => ({ status: 'done', progress: 100 })),
  getMusicLibrary: vi.fn(async () => ({ tracks: [track('a', 'romantic'), track('b', 'romantic'), track('c', 'calm'), track('d', 'happy')] })), listMediaFolders: vi.fn(async () => ({ folders: [] })), listPhotos: vi.fn(async () => ({ photos: [] })), moveMediaToFolder: vi.fn(async () => ({})),
  musicListenUrl: (id: string) => `/listen/${id}`, photoThumbUrl: (id: number) => `/thumb/${id}`, requestJson: vi.fn(), saveVideoProject: vi.fn(async () => ({})), takeLibraryTrack: vi.fn(async (id: string) => ({ asset_id: id.repeat(32), duration: 150 })), uploadMedia: vi.fn(), uploadVideoAudio: vi.fn() }));
let plans: any[] = [], n = 0;
const shot = (media_id: number, start: number, more = {}) => ({ media_id, kind: 'video', start, length: 3, in: 0.5, out: 3.5, speed: 1, sound: false, heard: null, loud: -24, scene: 0, focus: null, pan: null, light: 120, faces: [], moves: 0, ...more });
const clip = (id: number) => ({ id, filename: `clip ${id}.mov`, media_type: 'video', duration: 9, width: 1920, height: 1080 });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const choose = (files: string[]) => fireEvent.change(document.querySelector('input[type=file]')!, { target: { files: files.map((name) => new File(['x'], name)) } });
const opened = vi.fn();
async function toShots() {
  render(<MovieHost onOpen={opened}/>);
  act(() => openMovieMaker());
  choose(['1.mov', '2.mov', '3.mov', '4.mov']);
  await screen.findByText('4 videos');
  await waitFor(() => expect((screen.getByRole('button', { name: 'Next' }) as HTMLButtonElement).disabled).toBe(false));
  click('Next');
  fireEvent.change(screen.getByLabelText('Its title'), { target: { value: 'Ooty' } });
  await screen.findByText('Song a');
  click('Choose the shots');
  await screen.findByText(/3 shots/, undefined, { timeout: 4000 });
}

describe('Clips to movie', () => {
  beforeEach(() => {
    plans = []; n = 0; opened.mockClear();
    vi.mocked(uploadMedia).mockImplementation(async () => clip(++n) as never);
    vi.mocked(createProject).mockResolvedValue({ id: 5 } as never);
    vi.mocked(requestJson).mockImplementation(async (url, init) => {
      if (url === '/api/movie/look') return { job_id: 'look' } as never;
      if (url === '/api/movie/plan') {
        const asked = JSON.parse(init!.body as string); plans.push(asked);
        const used = asked.media_ids.filter((id: number) => !asked.without.includes(id)).slice(0, 3);
        return { seconds: 9, asked: 60, shots: used.map((id: number, k: number) => shot(id, k * 3, k === 1 ? { sound: true, heard: 'glad' } : {})), left: asked.media_ids.filter((id: number) => !used.includes(id)).map((id: number) => ({ media_id: id, why: asked.without.includes(id) ? 'asked' : 'dark', says: '' })),
          scenes: 1, people: 2, everyone: true, filmed: 1786780800, song: { start: 0, loud: -10, beats: [0, 3, 6, 9], level: [0.5, 0.5, 0.5, 0.5] } } as never;
      }
      return clip(Number(String(url).split('/').pop())) as never;
    });
  });
  afterEach(() => { vi.clearAllMocks(); });

  it('goes from clips to a film with the first song offered, and tells what was left out', async () => {
    await toShots();
    expect(takeLibraryTrack).toHaveBeenCalledWith('a');
    expect(plans.at(-1)).toMatchObject({ media_ids: [1, 2, 3, 4], feel: 'romantic', seconds: 60, titled: true, voices: true, must: [], without: [] });
    expect(screen.getByText('Too dark')).toBeTruthy();
    expect(screen.getByText(/everyone is in it · voices kept in 1/)).toBeTruthy();
    expect(screen.getByText(/These clips are enough for 0:09/)).toBeTruthy();
    click('Make my film');
    await waitFor(() => expect(opened).toHaveBeenCalled());
    const film = vi.mocked(saveVideoProject).mock.calls[0][2] as any;
    expect(film.layers[0].items.map((each: any) => each.media_id)).toEqual([1, 2, 3]);
    expect(film.movie).toMatchObject({ media_ids: [1, 2, 3, 4], title: 'Ooty', version: 0 });
  });

  it('leaves a clip out and puts another in, and gives another version, at once', async () => {
    await toShots();
    click('Leave out: clip 2.mov');
    expect(await screen.findByText('You left it out')).toBeTruthy();
    expect(plans.at(-1).without).toEqual([2]);
    click('Put in the film: clip 2.mov');
    await waitFor(() => expect(plans.at(-1)).toMatchObject({ without: [], must: [2] }));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Another version' }) as HTMLButtonElement).disabled).toBe(false));
    click('Another version');
    await waitFor(() => expect(plans.at(-1).version).toBe(1));
  });

  it('changes a film that is in the editor, without making another project', async () => {
    const landed = vi.fn();
    const Editor = () => { useMovieLanding(landed); return null; };
    render(<><MovieHost onOpen={opened}/><Editor/></>);
    const movie = { media_ids: [1, 2, 3], seconds: 30, version: 2, voices: false, must: [], without: [3], song: null, title: 'Ooty', dated: true };
    act(() => openMovieMaker({ version: 2, format: { width: 1080, height: 1920, fps: 30 }, layers: [], feel: 'lively', movie } as never));
    await screen.findByText(/2 shots/, undefined, { timeout: 4000 });
    expect(plans.at(-1)).toMatchObject({ feel: 'lively', seconds: 30, version: 2, voices: false, without: [3], song_asset_id: null, shape: 1080 / 1920 });
    click('Use this version');
    await waitFor(() => expect(landed).toHaveBeenCalled());
    expect(createProject).not.toHaveBeenCalled();
    expect(landed.mock.calls[0][0].timeline.format.height).toBe(1920);
  });
});
