import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { cancelRenderJob, requestJson, uploadMedia, waitForJob } from '../../src/api/client';
import { GalleryHost, GalleryNote, openGallery } from '../../src/editor/gallery';
import { EditorContext } from '../../src/editor/state/EditorContext';
import { mainLayer, type Timeline } from '../../src/timeline/model';
import type { Photo } from '../../src/types/photo';

const photo = (id: number, filename = `Photo ${id}.jpg`, stored = `${id}.jpg`) => ({ id, filename, media_type: 'image', width: 1500, height: 1000, absolute_path: `/m/${stored}` }) as unknown as Photo;
vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(async () => ({})), getPhoto: vi.fn(async (id: number) => ({ id, filename: 'g.mp4', media_type: 'video', duration: 20 })),
  photoThumbUrl: (id: number) => `/thumb/${id}`, requestJson: vi.fn(), waitForJob: vi.fn(), uploadMedia: vi.fn() }));
const clip = (id: string, media_id: number, start: number) => ({ id, media_id, start, in: 0, out: 5, speed: 1, volume: 1, muted: true, fade_in: 0, fade_out: 0, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 } });
const video = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [clip('a', 1, 0), clip('b', 2, 5), clip('c', 3, 10)] }] } as unknown as Timeline;
const change = vi.fn();
let now: Timeline = video;

function Editor({ first = video }: { first?: Timeline }) {
  const [timeline, setTimeline] = useState(first), [media, setMedia] = useState(new Map([1, 2, 3, 4].map((id) => [id, photo(id)]).concat([[5, photo(5, 'Made.png', 'portrait-5.png')]]) as [number, Photo][]));
  now = timeline;
  const store = { timeline, projectId: 5, mediaById: media, now: 0, seek: vi.fn(), select: vi.fn(), change: (next: Timeline) => { change(next); setTimeline(next); }, addMedia: (item: Photo) => setMedia((was) => new Map(was).set(item.id, item)) };
  const own = mainLayer(timeline).items.find((item) => item.gallery);
  return <EditorContext.Provider value={store as never}><GalleryHost/>{own && <GalleryNote clip={own}/>}</EditorContext.Provider>;
}
const open = () => { render(<Editor/>); act(() => openGallery()); };
const asked = () => JSON.parse(String(vi.mocked(requestJson).mock.calls.at(-1)![1]!.body));
afterEach(() => { change.mockReset(); vi.mocked(requestJson).mockReset(); vi.mocked(waitForJob).mockReset(); });

describe('Memory gallery', () => {
  it('begins with the photos of the video, and makes them in the order chosen, as one change', async () => {
    vi.mocked(requestJson).mockResolvedValue({ media_id: 60 });
    open();
    expect(screen.getAllByRole('listitem').length).toBe(3);
    expect(screen.queryByRole('button', { name: 'Made.png' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Photo 4.jpg' }));
    fireEvent.click(screen.getByRole('button', { name: 'Move photo 4 earlier' }));
    fireEvent.click(screen.getByRole('button', { name: 'Take out photo 1' }));
    fireEvent.change(screen.getByRole('textbox', { name: /Words in the air/ }), { target: { value: ' நாம் ' } });
    fireEvent.change(screen.getByRole('textbox', { name: 'Written under photo 2' }), { target: { value: 'மலர்' } });
    fireEvent.click(screen.getByRole('button', { name: 'Move photo 2 later' }));
    fireEvent.click(screen.getByRole('button', { name: 'Moonlight' }));
    fireEvent.click(screen.getByRole('button', { name: 'At the end' }));
    fireEvent.click(screen.getByRole('button', { name: 'Make the gallery' }));
    await waitFor(() => expect(change).toHaveBeenCalledTimes(1));
    expect(asked()).toMatchObject({ photos: [2, 3, 4], captions: ['', '', 'மலர்'], words: 'நாம்', style: 'moon', format: { width: 1920 } });
    expect(mainLayer(now).items.map((item) => item.media_id)).toEqual([1, 2, 3, 60]);
    expect(screen.queryByRole('dialog')).toBeNull();
    // Its clip opens it again, with everything as it was chosen.
    fireEvent.click(screen.getByRole('button', { name: 'Change photos, words or look' }));
    expect(screen.getByRole<HTMLInputElement>('textbox', { name: /Words in the air/ }).value).toBe('நாம்');
    expect(screen.getByRole('button', { name: 'Moonlight' }).getAttribute('aria-pressed')).toBe('true');
    vi.mocked(requestJson).mockResolvedValue({ media_id: 61 });
    fireEvent.click(screen.getByRole('button', { name: 'Rose' }));
    fireEvent.click(screen.getByRole('button', { name: 'Make it again' }));
    await waitFor(() => expect(change).toHaveBeenCalledTimes(2));
    expect(mainLayer(now).items.map((item) => item.media_id)).toEqual([1, 2, 3, 61]);
  });

  it('turns into a storybook with the photos and captions kept', async () => {
    vi.mocked(requestJson).mockResolvedValue({ media_id: 60 });
    render(<Editor/>); act(() => openGallery(null, 'book'));
    expect(screen.getByRole('dialog', { name: 'Storybook' })).toBeTruthy();
    fireEvent.change(screen.getByRole('textbox', { name: 'Written under photo 1' }), { target: { value: '2019' } });
    fireEvent.click(screen.getByRole('button', { name: 'In the night air' }));
    expect(screen.getByRole('button', { name: 'Lamps' }).getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(screen.getByRole('button', { name: 'In a storybook' }));
    fireEvent.click(screen.getByRole('button', { name: 'Playful' }));
    fireEvent.click(screen.getByRole('button', { name: 'Make the storybook' }));
    await waitFor(() => expect(change).toHaveBeenCalledTimes(1));
    expect(asked()).toMatchObject({ photos: [1, 2, 3], captions: ['2019', '', ''], style: 'playful' });
    fireEvent.click(screen.getByRole('button', { name: 'Change photos, words or look' }));
    expect(screen.getByRole<HTMLInputElement>('textbox', { name: 'Written under photo 1' }).value).toBe('2019');
  });

  it('puts the scenes in the letters of a title, which has to be written first', async () => {
    vi.mocked(requestJson).mockResolvedValue({ media_id: 60 });
    render(<Editor/>); act(() => openGallery(null, 'letters'));
    expect(screen.getByRole('dialog', { name: 'Scenes in the letters' })).toBeTruthy();
    expect(screen.queryByRole('textbox', { name: 'Written under photo 1' })).toBeNull();
    expect(screen.getByText('Write the title first.')).toBeTruthy();
    fireEvent.change(screen.getByRole('textbox', { name: 'The title' }), { target: { value: 'தமிழ்' } });
    fireEvent.click(screen.getByRole('button', { name: 'Gold' })); fireEvent.click(screen.getByRole('button', { name: 'Printed photos' }));
    fireEvent.click(screen.getByRole('button', { name: 'Make it' }));
    await waitFor(() => expect(change).toHaveBeenCalledTimes(1));
    expect(asked()).toMatchObject({ photos: [1, 2, 3], words: 'தமிழ்', style: 'gold', printed: true });
    expect(mainLayer(now).items.find((item) => item.media_id === 60)!.name).toBe('Scenes in the letters');
  });

  it('asks for three photos, and says why a photo could not be added', async () => {
    open();
    fireEvent.click(screen.getByRole('button', { name: 'Take out photo 1' }));
    expect(screen.getByText('Choose at least 3 photos.')).toBeTruthy();
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Make the gallery' }).disabled).toBe(true);
    vi.mocked(uploadMedia).mockResolvedValueOnce(photo(9)).mockRejectedValueOnce(new Error('Not a picture.'));
    fireEvent.change(screen.getByLabelText('Add photos'), { target: { files: [new File(['a'], 'nine.jpg'), new File(['b'], 'bad.jpg')] } });
    expect((await screen.findByRole('alert')).textContent).toContain('bad.jpg: Not a picture.');
    expect(screen.getAllByRole('listitem').length).toBe(3);
  });

  it('goes on with the window closed, and stopping leaves the video as it was', async () => {
    let fail = (_: Error) => {};
    vi.mocked(requestJson).mockResolvedValue({ job_id: 'j1' });
    vi.mocked(waitForJob).mockImplementation(() => new Promise((_, reject) => { fail = reject; }));
    open();
    fireEvent.click(screen.getByRole('button', { name: 'Make the gallery' }));
    await waitFor(() => expect(waitForJob).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('button', { name: /^Close/ }));
    fireEvent.click(screen.getByRole('button', { name: /Hanging your photos/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(cancelRenderJob).toHaveBeenCalledWith('j1');
    await act(async () => fail(new Error('Cancelled.')));
    expect(change).not.toHaveBeenCalled();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('says what went wrong when it could not be made', async () => {
    vi.mocked(requestJson).mockRejectedValue(new Error('The disk is full.'));
    open();
    fireEvent.click(screen.getByRole('button', { name: 'Make the gallery' }));
    expect((await screen.findByRole('alert')).textContent).toBe('The disk is full.');
    expect(change).not.toHaveBeenCalled();
  });
});
