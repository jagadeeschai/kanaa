import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { getAISettings, getJobStatus, requestJson, uploadMedia, uploadVideoAudio } from '../../src/api/client';
import { openSongVideo, SongVideoHost } from '../../src/components/SongVideo';

vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(async () => ({})), getAISettings: vi.fn(), getJobStatus: vi.fn(), requestJson: vi.fn(), uploadMedia: vi.fn(), uploadVideoAudio: vi.fn(),
  listMediaFolders: vi.fn(async () => ({ folders: [] })), listPhotos: vi.fn(async (filter: { folder?: string }) => ({ photos: filter.folder === 'Brand' ? [] : [11, 12, 13].map((id) => ({ id, filename: `photo ${id}` })) })), photoThumbUrl: (id: number) => `/thumb/${id}` }));
const cues = Array.from({ length: 8 }, (_, n) => ({ text: `line ${n}`, start: 5 + 12 * n, end: 10 + 12 * n, review: n === 3 }));
const heard = { cues, language: 'ta', coverage: 1, unsure: 1, voice: true };
const plan = { bible: 'The same two people.', by: 'kanaa', note: null, scenes: [0, 29, 53, 77].map((start) => ({ start, lines: ['x'], visual: `scene ${start}` })) };
const asked: Record<string, any> = {};
const paid = { configured: true, local: false, text_configured: false, model: 'pretend', base_url: '', text_model: '', key_source: 'local' };

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const style = { mood: 'energetic', words: { letters: { style: 'shadow', font: 'Arima' }, enter: [{ preset: 'fade' }], glide: {}, karaoke: null }, pictures: { living: {}, painted: false, adjust: null }, lights: null, whole: {} };
const styles = { saved: [{ id: 's1', name: 'Quiet evening', media_id: null, style: { ...style, mood: 'calm' } }], videos: [{ id: 257, name: 'வெண்ணிலவே', media_id: 12 }] };
async function toFeel(like?: { id: number }) {
  act(() => openSongVideo(like));
  fireEvent.change(screen.getByLabelText('Choose a song'), { target: { files: [new File(['x'], 'நிலவே by kavin.mp3')] } });
  await waitFor(() => expect((screen.getByLabelText('Name of the song') as HTMLInputElement).value).toBe('நிலவே'));
  fireEvent.change(screen.getByLabelText('The words'), { target: { value: cues.map((cue) => cue.text).join('\n') } });
  click('Next');
  await screen.findByText('How does it feel?');
}
async function toPictures() {
  await toFeel();
  fireEvent.click(screen.getByLabelText(/Calm/));
  click('Next');
  await screen.findByText('1 line was not clear. Open the video and Kanaa asks you about it.', undefined, { timeout: 3000 });
}

describe('Song to video', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(getAISettings).mockResolvedValue(paid as never);
    vi.mocked(uploadVideoAudio).mockResolvedValue({ asset_id: 'c'.repeat(32), duration: 108 });
    vi.mocked(getJobStatus).mockImplementation(async (id) => (id === 'listen' ? { status: 'done', progress: 100, heard } : { status: 'done', progress: 100, project_id: 9 }) as never);
    vi.mocked(requestJson).mockImplementation(async (url, init) => {
      if (init?.method === 'DELETE') { asked[url] = 'removed'; return {}; }
      if (init?.method !== 'POST') return url === '/api/song-styles' ? styles : url.startsWith('/api/song-styles/of/') ? { name: 'வெண்ணிலவே', media_id: 12, style } : { id: 9, name: 'நிலவே', kind: 'edit' };
      asked[url] = JSON.parse(init.body as string);
      if (url === '/api/song-styles') return { id: 's2', name: asked[url].name, media_id: 12, style };
      return url.endsWith('/plan') ? plan : { job_id: url.endsWith('/listen') ? 'listen' : url.endsWith('/pictures') ? 'draw' : 'make' };
    });
  });
  afterEach(() => { vi.clearAllMocks(); for (const url of Object.keys(asked)) delete asked[url]; });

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
    expect([asked['/api/song-video/pictures'], made.build.look, made.canvas, made.like]).toEqual([undefined, 'calm', 'landscape', null]);
  });

  it('says how many pictures will be paid for, and asks for no more', async () => {
    render(<SongVideoHost onOpen={vi.fn()}/>);
    await toPictures();
    fireEvent.click(screen.getByLabelText(/AI pictures/));
    expect(screen.getByText('4 pictures will be made and paid for on your AI account (pretend).')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('A woman'));
    vi.mocked(getJobStatus).mockResolvedValue({ status: 'failed', progress: 20, error: 'The provider limit was reached.', pictures: { 0: 70, 1: 71, 2: 72 } } as never);
    expect(asked['/api/song-video/pictures']).toBeUndefined();
    click('Make 4 pictures');
    await screen.findByText('The provider limit was reached.', undefined, { timeout: 3000 });
    expect(asked['/api/song-video/pictures'].pictures_to_make).toBe(4);
    expect(asked['/api/song-video/plan'].who).toBe('woman');
    expect(asked['/api/song-video/make']).toBeUndefined();
    click('Make 1 picture');
    await waitFor(() => expect(asked['/api/song-video/pictures'].pictures_to_make).toBe(1));
    expect(asked['/api/song-video/pictures'].scenes.map((scene: { media_id: number | null }) => scene.media_id)).toEqual([70, 71, 72, null]);
  });

  it('shows the pictures first, and makes only the ones turned down again', async () => {
    render(<SongVideoHost onOpen={vi.fn()}/>);
    await toPictures();
    fireEvent.click(screen.getByLabelText(/AI pictures/));
    vi.mocked(getJobStatus).mockResolvedValue({ status: 'done', progress: 100, pictures: { 0: 70, 1: 71, 2: 72, 3: 73 } } as never);
    click('Make 4 pictures');
    expect((await screen.findAllByRole('button', { name: 'Make again' }, { timeout: 3000 })).length).toBe(4);
    expect(asked['/api/song-video/make']).toBeUndefined();
    let arrived = (_photo: never) => {};
    vi.mocked(uploadMedia).mockReturnValue(new Promise((done) => { arrived = done; }));
    fireEvent.change(screen.getByLabelText('Use my photo 4'), { target: { files: [new File(['x'], 'me.jpg')] } });
    const go = () => (screen.getByRole('button', { name: 'Make my video' }) as HTMLButtonElement).disabled;
    await waitFor(() => expect(go()).toBe(true));  // Nothing is built while a photo is on its way.
    arrived({ id: 500 } as never);
    await waitFor(() => expect(go()).toBe(false));
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Make again' }).length).toBe(3));
    fireEvent.click(screen.getAllByRole('button', { name: 'Make again' })[1]);
    fireEvent.change(screen.getByLabelText('What it should show, in English'), { target: { value: 'a boat at dusk' } });
    expect(screen.getByText('1 picture will be made and paid for on your AI account (pretend).')).toBeTruthy();
    vi.mocked(getJobStatus).mockResolvedValue({ status: 'done', progress: 100, pictures: { 0: 70, 1: 90, 2: 72 } } as never);
    click('Make 1 picture');
    await screen.findByRole('button', { name: 'Make my video' }, { timeout: 3000 });
    const second = asked['/api/song-video/pictures'];
    expect([second.pictures_to_make, second.scenes.map((scene: { media_id: number | null }) => scene.media_id), second.scenes[1].visual]).toEqual([1, [70, null, 72, 500], 'a boat at dusk']);
    click('Make my video');
    await waitFor(() => expect(asked['/api/song-video/make'].scenes.map((scene: { media_id: number }) => scene.media_id)).toEqual([70, 90, 72, 500]));
  });

  it('takes the style of a finished video, and keeps it under a name', async () => {
    render(<SongVideoHost onOpen={vi.fn()}/>);
    await toFeel({ id: 257 });
    expect(screen.getByRole('button', { name: /வெண்ணிலவே.*Words glide in · Moving camera/ }).getAttribute('aria-pressed')).toBe('true');
    expect((screen.getByLabelText(/Romantic/) as HTMLInputElement).checked).toBe(false);
    click('Save this style');
    fireEvent.change(screen.getByLabelText('Name of the style'), { target: { value: 'Moonlight' } });
    click('Save');
    expect((await screen.findByRole('button', { name: /Moonlight/, pressed: true }))).toBeTruthy();
    expect(asked['/api/song-styles']).toEqual({ name: 'Moonlight', project_id: 257 });
    click('Next');
    await screen.findByText('1 line was not clear. Open the video and Kanaa asks you about it.', undefined, { timeout: 3000 });
    fireEvent.click(await screen.findByRole('button', { name: 'photo 12' }));
    click('Make my video');
    await waitFor(() => expect(asked['/api/song-video/make']?.like).toEqual({ style_id: 's2' }));
    expect([asked['/api/song-video/plan'].feel, asked['/api/song-video/make'].build.look]).toEqual(['energetic', 'energetic']);
  });

  it('goes back to a feel, and asks before a saved style is removed', async () => {
    render(<SongVideoHost onOpen={vi.fn()}/>);
    await toFeel();
    fireEvent.click(await screen.findByRole('button', { name: /^Quiet evening/ }));
    expect((screen.getByLabelText(/Romantic/) as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByLabelText(/Lively/));
    expect(screen.getByRole('button', { name: /^Quiet evening/ }).getAttribute('aria-pressed')).toBe('false');
    click('Remove this style: Quiet evening');
    expect(asked['/api/song-styles/s1']).toBeUndefined();
    click('Remove');
    await waitFor(() => expect(asked['/api/song-styles/s1']).toBe('removed'));
    await waitFor(() => expect(screen.queryByText('Quiet evening')).toBeNull());
  });

  it('hands several songs over to their own window', () => {
    const several = vi.fn();
    window.addEventListener('kanaa:several-songs', several);
    render(<SongVideoHost onOpen={vi.fn()}/>);
    act(() => openSongVideo());
    const files = [new File(['x'], 'a.mp3'), new File(['x'], 'b.mp3')];
    fireEvent.drop(screen.getByText('Choose a song').closest('label')!, { dataTransfer: { files } });
    expect((several.mock.calls[0][0] as CustomEvent).detail).toEqual(files);
    act(() => openSongVideo());
    click(/Several songs/);
    expect(several).toHaveBeenCalledTimes(2);
    window.removeEventListener('kanaa:several-songs', several);
  });

  it('cannot make AI pictures without a key', async () => {
    vi.mocked(getAISettings).mockResolvedValue({ ...paid, configured: false } as never);
    render(<SongVideoHost onOpen={vi.fn()}/>);
    await toPictures();
    fireEvent.click(screen.getByLabelText(/AI pictures/));
    expect(screen.getByText('AI pictures are not set up')).toBeTruthy();
    expect((screen.getByRole('button', { name: /^Make/ }) as HTMLButtonElement).disabled).toBe(true);
  });
});
