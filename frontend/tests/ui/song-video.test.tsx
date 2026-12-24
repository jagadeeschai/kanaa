import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { getAISettings, getJobStatus, requestJson, uploadVideoAudio } from '../../src/api/client';
import { openSongVideo, SongVideoHost } from '../../src/components/SongVideo';

vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(async () => ({})), getAISettings: vi.fn(), getJobStatus: vi.fn(), requestJson: vi.fn(), uploadMedia: vi.fn(), uploadVideoAudio: vi.fn(),
  listMediaFolders: vi.fn(async () => ({ folders: [] })), listPhotos: vi.fn(async (filter: { folder?: string }) => ({ photos: filter.folder === 'Brand' ? [] : [11, 12, 13].map((id) => ({ id, filename: `photo ${id}` })) })), photoThumbUrl: (id: number) => `/thumb/${id}` }));
const cues = Array.from({ length: 8 }, (_, n) => ({ text: `line ${n}`, start: 5 + 12 * n, end: 10 + 12 * n, review: n === 3 }));
const heard = { cues, language: 'ta', coverage: 1, unsure: 1, voice: true };
const plan = { bible: 'The same two people.', by: 'kanaa', note: null, scenes: [0, 29, 53, 77].map((start) => ({ start, lines: ['x'], visual: `scene ${start}` })) };
const asked: Record<string, any> = {};
const paid = { configured: true, local: false, text_configured: false, model: 'pretend', base_url: '', text_model: '', key_source: 'local' };

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
async function toPictures() {
  act(() => openSongVideo());
  fireEvent.change(screen.getByLabelText('Choose a song'), { target: { files: [new File(['x'], 'நிலவே by kavin.mp3')] } });
  await waitFor(() => expect((screen.getByLabelText('Name of the song') as HTMLInputElement).value).toBe('நிலவே'));
  fireEvent.change(screen.getByLabelText('The words'), { target: { value: cues.map((cue) => cue.text).join('\n') } });
  click('Next');
  await screen.findByText('How does it feel?');
  fireEvent.click(screen.getByLabelText(/Calm/));
  click('Next');
  await screen.findByText('1 line was not clear. Check its timing when you review.', undefined, { timeout: 3000 });
}

describe('Song to video', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(getAISettings).mockResolvedValue(paid as never);
    vi.mocked(uploadVideoAudio).mockResolvedValue({ asset_id: 'c'.repeat(32), duration: 108 });
    vi.mocked(getJobStatus).mockImplementation(async (id) => (id === 'listen' ? { status: 'done', progress: 100, heard } : { status: 'done', progress: 100, project_id: 9 }) as never);
    vi.mocked(requestJson).mockImplementation(async (url, init) => {
      if (init?.method !== 'POST') return { id: 9, name: 'நிலவே', kind: 'edit' };
      asked[url] = JSON.parse(init.body as string);
      return url.endsWith('/plan') ? plan : { job_id: url.endsWith('/listen') ? 'listen' : 'make' };
    });
  });
  afterEach(() => { vi.clearAllMocks(); });

  it('makes the video from the person’s own photos for nothing', async () => {
    const onOpen = vi.fn();
    render(<SongVideoHost onOpen={onOpen}/>);
    await toPictures();
    expect((screen.getByRole('button', { name: 'Make my video' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(await screen.findByRole('button', { name: 'photo 12' }));
    click('photo 11');
    click('Make my video');
    fireEvent.click(await screen.findByRole('button', { name: 'Open it' }, { timeout: 3000 }));
    await waitFor(() => expect(onOpen).toHaveBeenCalled());
    const made = asked['/api/song-video/make'];
    expect(made.scenes.map((scene: { media_id: number }) => scene.media_id)).toEqual([12, 11, 12, 11]);
    expect([made.pictures_to_make, made.build.look, made.canvas]).toEqual([0, 'calm', 'landscape']);
  });

  it('says how many pictures will be paid for, and asks for no more', async () => {
    render(<SongVideoHost onOpen={vi.fn()}/>);
    await toPictures();
    fireEvent.click(screen.getByLabelText(/AI pictures/));
    expect(screen.getByText('4 pictures will be made and paid for on your AI account (pretend).')).toBeTruthy();
    expect(asked['/api/song-video/make']?.pictures_to_make ?? 0).toBe(0);
    fireEvent.click(screen.getByLabelText('A woman'));
    vi.mocked(getJobStatus).mockResolvedValue({ status: 'failed', progress: 20, error: 'The provider limit was reached.', pictures: { 0: 70, 1: 71, 2: 72 } } as never);
    click('Make 4 pictures and my video');
    await screen.findByText('The provider limit was reached.', undefined, { timeout: 3000 });
    expect(asked['/api/song-video/make'].pictures_to_make).toBe(4);
    expect(asked['/api/song-video/plan'].who).toBe('woman');
    click('Try again');
    click('Make 1 picture and my video');
    await waitFor(() => expect(asked['/api/song-video/make'].pictures_to_make).toBe(1));
    expect(asked['/api/song-video/make'].scenes.map((scene: { media_id: number | null }) => scene.media_id)).toEqual([70, 71, 72, null]);
  });

  it('cannot make AI pictures without a key', async () => {
    vi.mocked(getAISettings).mockResolvedValue({ ...paid, configured: false } as never);
    render(<SongVideoHost onOpen={vi.fn()}/>);
    await toPictures();
    fireEvent.click(screen.getByLabelText(/AI pictures/));
    expect(screen.getByText(/AI pictures need a key first/)).toBeTruthy();
    expect((screen.getByRole('button', { name: /^Make/ }) as HTMLButtonElement).disabled).toBe(true);
  });
});
