import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { FeelPanel } from '../../src/editor/easy/FeelPanel';
import { MagicHost, stopMagic } from '../../src/editor/easy/magic';
import { SimpleContext } from '../../src/editor/layout';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import { mainLayer, type Timeline } from '../../src/timeline/model';

const clip = (id: string, media_id: number, start: number) => ({ id, media_id, start, in: 0, out: 8, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 },
  adjust: { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 } });
const line = (start: number, text: string) => ({ id: `line-${start}`, text, start, length: 3, transform: { x: 0.5, y: 0.8, scale: 1, opacity: 1, rotation: 0 } });
const video = (first: number) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [0, 1, 2, 3, 4, 5].map((at) => clip('abcdef'[at], first + at, at * 8)) },
  { id: 'lyric-titles', kind: 'text', items: [line(9, 'மழையில் நனைந்தோம்'), line(24, 'Come to me'), line(28, 'Stay with me'), line(34, 'Alone'), line(40, 'Come to me'), line(43, 'Stay with me')] }] }) as unknown as Timeline;
let answers: (url: string, body: any) => unknown;
const calls: [string, any][] = [];

function show(first: number, projectId = 7) {
  const given: Timeline[] = [], undo = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    calls.push([url, body]);
    const answer = answers(url, body);
    return new Response(JSON.stringify(answer instanceof Error ? { detail: answer.message } : answer), { status: answer instanceof Error ? 400 : 200, headers: { 'Content-Type': 'application/json' } });
  }));
  document.body.innerHTML = '<div class="ed-stage"></div>';
  const mediaById = new Map([0, 1, 2, 3, 4, 5].map((at) => [first + at, { id: first + at, media_type: 'image', width: 1600, height: 900 }])), playRange = vi.fn();
  function Page() {
    const [timeline, setTimeline] = useState(video(first));
    const change = (next: Timeline) => { given.push(next); setTimeline(next); };
    return <SimpleContext.Provider value={true}><EditorContext.Provider value={{ timeline, change, undo, seek: vi.fn(), addMedia: (item: any) => mediaById.set(item.id, item), now: 0, projectId, mediaById, panels: { left: { leftTab: 'themes', timeline, projectName: 'Rain', engineRef: { current: { playRange } } } } } as unknown as EditorStore}>
      <FeelPanel/><MagicHost/></EditorContext.Provider></SimpleContext.Provider>;
  }
  render(<Page/>);
  return { given, undo, playRange };
}
/** Everyone but the picture `empty` has a person in it; each video asked for is ready at once. */
const kanaa = (empty: number, fails?: number) => (url: string, body: any) => {
  const id = Number(url.match(/photos\/(\d+)/)?.[1]);
  if (url.includes('/focus')) return { x: 0.5, y: 0.5, faces: 1, people: id === empty ? [] : [[0.3, 0.2, 0.6, 0.9]] };
  if (url.includes('/living')) return id === fails ? new Error('There are no people in this picture.') : { status: 'ready', output_photo_id: 1000 + id };
  if (url.includes('/effect-sounds')) return { sounds: body.sounds.map((_: unknown, at: number) => ({ asset_id: String(at).padStart(32, '0'), duration: 9 })) };
  if (url.includes('/title-sequence')) return { media_id: 2000 };
  return { id, media_type: 'video', duration: 9.2, width: 2560, height: 1440 };
};
const open = async () => { await userEvent.click(screen.getByRole('button', { name: /Movie magic/ })); await screen.findByRole('button', { name: 'Add the magic' }); };
afterEach(() => { act(() => stopMagic()); vi.unstubAllGlobals(); calls.length = 0; localStorage.clear(); });

describe('Movie magic', () => {
  it('lists what it would add with its reason, and plays each moment', async () => {
    answers = kanaa(0);
    const { playRange } = show(100, 1);
    await open();
    expect(screen.getByText(/They sing “மழையில்”/)).toBeTruthy();
    expect(screen.getAllByRole('checkbox').every((box) => (box as HTMLInputElement).checked)).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Play Rain at 0:08' }));
    expect(playRange).toHaveBeenCalledWith(7, 12);
    const before = screen.getAllByRole('checkbox').length;
    await userEvent.click(screen.getByRole('button', { name: 'Grand show' }));
    expect(screen.getAllByRole('checkbox').length).toBeGreaterThanOrEqual(before);
    expect(screen.getByText('The picture before breaks like glass')).toBeTruthy();
  });

  it('makes only what is ticked, lands as one change, and one undo takes it back', async () => {
    localStorage.setItem('kanaa.credits', JSON.stringify({ roles: [{ label: 'Music', name: 'Raja' }], rights: '', drawing: false }));
    answers = kanaa(0);
    const { given, undo } = show(200, 2);
    await open();
    await userEvent.click(screen.getByRole('checkbox', { name: /Rain/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Add the magic' }));
    await screen.findByText(/pieces of magic are in your video/);
    expect(given).toHaveLength(1);
    const made = calls.filter(([url]) => url.includes('/living'));
    expect(made.some(([, body]) => body.weather)).toBe(false);
    expect(made.every(([, body]) => body.clean_only)).toBe(true);
    const titles = calls.find(([url]) => url.includes('/title-sequence'))![1];
    expect(titles.roles).toEqual([{ label: 'Music', name: 'Raja' }]);
    expect(mainLayer(titles.timeline).items.some((item: any) => item.media_id > 1000)).toBe(true);  // It comes out into the pictures as they now are.
    expect(given[0].layers.some((layer) => layer.id === 'credits-sequence')).toBe(true);
    expect(given[0].layers.find((layer) => layer.id === 'effect-sounds')!.items.map((item: any) => item.name)).toContain('Title sequence');  // Heard, in the same step.
    expect(mainLayer(given[0]).items.map((item) => item.start)).toEqual([0, 8, 16, 24, 32, 40]);
    await userEvent.click(screen.getByRole('button', { name: 'Take it all back' }));
    expect(undo).toHaveBeenCalledOnce();
  });

  it('puts in the rest when one picture can not be made, and says why', async () => {
    answers = kanaa(0, 303);
    const { given } = show(300, 3);
    await open();
    await userEvent.click(screen.getByRole('button', { name: 'Add the magic' }));
    await screen.findByText(/There are no people in this picture/);
    await waitFor(() => expect(given).toHaveLength(1));
    const items = mainLayer(given[0]).items;
    expect(items[3].media_id).toBe(303);
    expect(items.filter((item) => item.living).length).toBeGreaterThan(0);
  });

  it('is silent when asked to be, and does not ask again once sounds are on', async () => {
    answers = kanaa(0);
    const { given } = show(400, 4);
    await open();
    await userEvent.click(screen.getByRole('switch', { name: /With sound/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Add the magic' }));
    await screen.findByText(/in your video/);
    expect(given[0].effect_sounds ?? null).toBeNull();
    expect(calls.some(([url]) => url.includes('/effect-sounds'))).toBe(false);
  });
});
