import { useState } from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PicturesPanel } from '../../src/editor/easy/PicturesPanel';
import { SimpleContext } from '../../src/editor/layout';
import { restyleEach } from '../../src/editor/looks';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import { VideoMagicHost } from '../../src/editor/video-magic';
import { mainLayer, updateClip, type Timeline } from '../../src/timeline/model';

const stopped: string[] = [];
let found: { id: number; at: number; x: number; y: number }[] | null = [];
let progress = 0;
const answers: { path: string; body: Record<string, unknown>; done: (id: number) => void; queue: (job: string) => void }[] = [];
vi.mock('../../src/api/client', async (original) => ({ ...await original<object>(), cancelRenderJob: async (id: string) => { stopped.push(id); }, waitForJob: (id: string, tell: (value: number) => void) => new Promise((_, no) => { const at = setInterval(() => { if (stopped.includes(id)) { clearInterval(at); no(new Error('Cancelled.')); } else tell(progress); }, 5); }),
  getPhoto: async (id: number) => ({ id, media_type: 'video', duration: 5 }),
  peopleInPart: async () => (found ? { status: 'ready', people: found } : { status: 'preparing' }),
  requestJson: (path: string, options?: { body: string }) => new Promise((resolve) => { answers.push({ path, body: JSON.parse(options?.body ?? '{}'), done: (id) => resolve({ status: 'ready', output_photo_id: id }), queue: (job) => resolve({ status: 'preparing', job_id: job }) }); }) }));

const clip = (id: string, media_id: number, start: number) => ({ id, media_id, start, in: 0, out: 5, speed: 1, volume: 1, muted: false, enabled: true, fade_in: 0, fade_out: 0,
  transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 } });
const first = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [clip('a', 1, 0), clip('b', 2, 5)] }] } as unknown as Timeline;
const media = [1, 2, 70, 71].map((id) => ({ id, filename: `beach ${id}.mov`, media_type: 'video', width: 1920, height: 1080, duration: 5 }));

let now: EditorStore;
let line = 0;  // Where the playhead is.
function Editor() {
  const [timeline, setTimeline] = useState(first);
  now = { timeline, now: line, change: setTimeline, undo: vi.fn(), addMedia: vi.fn(), pause: vi.fn(), mediaById: new Map(media.map((item) => [item.id, item])),
    panels: { clip: { clip: mainLayer(timeline).items[0], backgrounds: media, onShow: vi.fn() } } } as unknown as EditorStore;
  return <SimpleContext.Provider value={true}><EditorContext.Provider value={now}><PicturesPanel/><VideoMagicHost/></EditorContext.Provider></SimpleContext.Provider>;
}
const clips = () => mainLayer(now.timeline!).items;
beforeEach(() => { answers.length = 0; found = []; progress = 0; line = 0; document.body.innerHTML = '<div class="ed-stage"></div>'; });

describe('Weather, light and dust in a video', () => {
  it('is made in the background and lands on the video as it is by then', async () => {
    render(<Editor/>);
    await userEvent.click(screen.getByRole('button', { name: 'Snow' }));
    expect(answers[0]).toMatchObject({ path: '/api/photos/1/magic', body: { start: 0, end: 5, weather: 'snow', amount: 0.6, energy: 'none', to_dust: 'none' } });
    act(() => now.change(updateClip(now.timeline!, 'a', { look: 'warm' })));  // The person goes on editing.
    await act(async () => { answers[0].done(70); });
    await waitFor(() => expect(clips()[0]).toMatchObject({ media_id: 70, look: 'warm', magic: { original_media_id: 1, weather: 'snow' } }));
  });

  it('leaves out one that was replaced by a newer choice, and adds the choices up', async () => {
    render(<Editor/>);
    await userEvent.click(screen.getByRole('button', { name: 'Snow' }));
    await userEvent.click(screen.getByRole('button', { name: 'Ribbons' }));
    await act(async () => { answers[0].done(70); });
    await waitFor(() => expect(answers).toHaveLength(2));
    expect(clips()[0].media_id).toBe(1);
    expect(answers[1].body).toMatchObject({ weather: 'snow', energy: 'ribbons-gold' });
    await act(async () => { answers[1].done(71); });
    await waitFor(() => expect(clips()[0].media_id).toBe(71));
  });

  it('stops the video nobody wants any more, once what the next one needs of it is done', async () => {
    render(<Editor/>);
    progress = 20;
    await userEvent.click(screen.getByRole('button', { name: 'Snow' }));
    await act(async () => { answers[0].queue('old'); });
    await userEvent.click(screen.getByRole('button', { name: 'Rain' }));
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 40)); });
    expect(stopped).toEqual([]);
    expect(answers).toHaveLength(1);
    progress = 60;
    await waitFor(() => expect(answers).toHaveLength(2));
    expect(stopped).toEqual(['old']);
    expect(answers[1].body).toMatchObject({ weather: 'rain' });
  });

  it('gives every clip its looks, not only the last', async () => {
    render(<Editor/>);
    const looks = [{ kind: 'halation' as const, preset: 'classic' as const }];
    const done = restyleEach(() => now, [{ clipId: 'a', looks }, { clipId: 'b', looks }], () => {});
    await waitFor(() => expect(answers).toHaveLength(1));
    await act(async () => { answers[0].done(80); });
    await waitFor(() => expect(answers).toHaveLength(2));
    await act(async () => { answers[1].done(81); await done; });
    expect(clips().map((each) => each.media_id)).toEqual([80, 81]);
  });

  it('is for the person whose picture is tapped, and for everyone again', async () => {
    found = [{ id: 2, at: 1.5, x: 0.2, y: 0.5 }, { id: 1, at: 3, x: 0.6, y: 0.5 }];
    render(<Editor/>);
    const boy = await screen.findByRole('button', { name: 'Person 1' });
    expect(screen.getByRole('button', { name: 'Everyone' }).getAttribute('aria-pressed')).toBe('true');
    await userEvent.click(boy);
    expect(answers).toHaveLength(0);  // Nothing to make for them yet.
    expect(boy.getAttribute('aria-pressed')).toBe('true');
    await userEvent.click(screen.getByRole('button', { name: 'Energy' }));
    expect(answers[0].body).toMatchObject({ energy: 'energy-gold', who: [[1.5, 0.2, 0.5]] });
    await act(async () => { answers[0].done(70); });
    await waitFor(() => expect(clips()[0]).toMatchObject({ media_id: 70, magic: { who: [[1.5, 0.2, 0.5]] } }));
    await userEvent.click(screen.getByRole('button', { name: 'Person 2' }));
    await waitFor(() => expect(answers).toHaveLength(2));
    expect(answers[1].body.who).toEqual([[1.5, 0.2, 0.5], [3, 0.6, 0.5]]);
    await act(async () => { answers[1].done(71); });
    await waitFor(() => expect(clips()[0].media_id).toBe(71));
    await userEvent.click(screen.getByRole('button', { name: 'Everyone' }));
    await waitFor(() => expect(answers).toHaveLength(3));
    expect(answers[2].body).not.toHaveProperty('who');
  });

  it('offers no choice where there is only one person, and says so while it is looking', async () => {
    found = null;
    const { unmount } = render(<Editor/>);
    await screen.findByText('Looking for the people in this video…');
    unmount();
    found = [{ id: 1, at: 1, x: 0.5, y: 0.5 }];
    render(<Editor/>);
    await waitFor(() => expect(screen.queryByText('Who it is for')).toBeNull(), { timeout: 2000 });
  });

  it('teleports somebody out of this video and into the next, where they are tapped again', async () => {
    found = [{ id: 1, at: 1.5, x: 0.2, y: 0.5 }, { id: 2, at: 3, x: 0.6, y: 0.5 }];
    render(<Editor/>);
    await userEvent.click(await screen.findByRole('button', { name: 'Person 1' }));
    await userEvent.click(screen.getByRole('button', { name: 'Vanish' }));
    await userEvent.click(screen.getByRole('button', { name: 'Teleport' }));
    await waitFor(() => expect(answers).toHaveLength(1));
    await act(async () => { answers[0].done(70); });  // Dust, chosen on the way, is left out.
    await waitFor(() => expect(answers).toHaveLength(2));
    expect(answers[1].body).toMatchObject({ to_dust: 'away-ring', who: [[1.5, 0.2, 0.5]], place: [2, 0] });
    await act(async () => { answers[1].done(71); });
    await waitFor(() => expect(clips()[0]).toMatchObject({ media_id: 71, magic: { to_dust: 'away-ring', place: [2, 0] } }));

    const there = within((await screen.findByText('In the next video')).closest('section')!);
    const second = await there.findByRole('button', { name: 'Person 2' });
    expect(there.getAllByRole('button').some((each) => each.getAttribute('aria-pressed') === 'true')).toBe(false);  // Nobody comes out until they are tapped.
    await userEvent.click(second);
    await waitFor(() => expect(answers).toHaveLength(3));
    expect(answers[2]).toMatchObject({ path: '/api/photos/2/magic', body: { to_dust: 'form-ring', who: [[3, 0.6, 0.5]], place: [1, 4.85] } });
    await act(async () => { answers[2].done(70); });
    await waitFor(() => expect(clips()[1]).toMatchObject({ media_id: 70, magic: { to_dust: 'form-ring' } }));
    expect(clips()[0].media_id).toBe(71);
    await userEvent.click(await there.findByRole('button', { name: 'Leave the next video as it was' }));
    await waitFor(() => expect(clips()[1]).toMatchObject({ media_id: 2, magic: null }));
  });

  it('stops time round somebody where the line is, and not while they vanish', async () => {
    found = [{ id: 1, at: 1.5, x: 0.2, y: 0.5 }, { id: 2, at: 3, x: 0.6, y: 0.5 }];
    line = 2;
    render(<Editor/>);
    await screen.findByRole('button', { name: 'Person 1' });
    await userEvent.click(screen.getByRole('button', { name: 'Stands still' }));
    expect(answers[0].body).toMatchObject({ freeze: [2, 1.5], to_dust: 'none' });
    expect(screen.getByText(/They all go on moving/)).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Person 1' }));
    expect(screen.getByText(/They go on moving while/)).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Longer' }));
    await act(async () => { answers[0].done(70); });
    await waitFor(() => expect(answers).toHaveLength(2));
    expect(answers[1].body).toMatchObject({ freeze: [2, 3], who: [[1.5, 0.2, 0.5]] });
    await act(async () => { answers[1].done(71); });
    await waitFor(() => expect(clips()[0]).toMatchObject({ media_id: 71, magic: { freeze: [2, 3] } }));
    expect(screen.queryByRole('button', { name: 'Stop it where the line is now' })).toBeNull();
    line = 3;
    act(() => now.change(updateClip(now.timeline!, 'a', { look: 'warm' })));
    await userEvent.click(screen.getByRole('button', { name: 'Stop it where the line is now' }));
    await waitFor(() => expect(answers).toHaveLength(3));
    expect(answers[2].body).toMatchObject({ freeze: [3, 3] });
    await act(async () => { answers[2].done(70); });
    await waitFor(() => expect(clips()[0].media_id).toBe(70));
    await userEvent.click(screen.getByRole('button', { name: 'Vanish' }));
    await waitFor(() => expect(answers).toHaveLength(4));
    expect(answers[3].body).toMatchObject({ to_dust: 'away' });
    expect(answers[3].body).not.toHaveProperty('freeze');
    expect(screen.getByRole('button', { name: 'Runs on' }).getAttribute('aria-pressed')).toBe('true');
  });

  it('says when the scene in the ring is no longer the one beside it', async () => {
    found = [{ id: 1, at: 1.5, x: 0.2, y: 0.5 }];
    render(<Editor/>);
    act(() => now.change(updateClip(now.timeline!, 'a', { media_id: 70, magic: { original_media_id: 1, original_in: 0, original_out: 5, weather: 'none', amount: 0.6, energy: 'none', to_dust: 'away-ring', place: [9, 0] } })));
    await userEvent.click(await screen.findByRole('button', { name: 'Show the new one' }));
    expect(answers[0].body).toMatchObject({ to_dust: 'away-ring', place: [2, 0] });
    await act(async () => { answers[0].done(71); });
    await waitFor(() => expect(clips()[0].media_id).toBe(71));
    expect(screen.queryByRole('button', { name: 'Show the new one' })).toBeNull();
  });
});
