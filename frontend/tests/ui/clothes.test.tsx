import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { requestJson, waitForJob } from '../../src/api/client';
import { ClothesHost, openClothes } from '../../src/editor/clothes';
import { EditorContext } from '../../src/editor/state/EditorContext';
import { mainLayer, type Timeline } from '../../src/timeline/model';
import type { Photo } from '../../src/types/photo';

vi.mock('../../src/api/client', () => ({ cancelRenderJob: vi.fn(async () => ({})), getPhoto: vi.fn(async (id: number) => ({ id, filename: 'l.mp4', media_type: 'video', duration: 6 })),
  photoThumbUrl: (id: number) => `/thumb/${id}`, photoImageUrl: (id: number) => `/image/${id}`, requestJson: vi.fn(), waitForJob: vi.fn() }));
const clip = (id: string, media_id: number, start: number, more = {}) => ({ id, media_id, start, in: 0, out: 5, speed: 1, transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 }, ...more });
const living = { original_media_id: 2, move: 'push-in', strength: 1, dust: 0, mist: 0 };
const video = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', items: [clip('z', 9, 0), clip('a', 1, 5), clip('b', 102, 10, { living }), clip('c', 3, 15)] }] } as unknown as Timeline;
const media = new Map([1, 2, 3, 9].map((id) => [id, { id, filename: `${id}.jpg`, media_type: 'image' }]).concat([[102, { id: 102, filename: 'l.mp4', media_type: 'video', duration: 6 } as never]]) as [number, Photo][]);
const change = vi.fn(), calls: [string, Record<string, unknown>][] = [];
let now: Timeline = video;

function Editor() {
  const [timeline, setTimeline] = useState(video);
  now = timeline;
  return <EditorContext.Provider value={{ timeline, projectId: 5, mediaById: media, addMedia: vi.fn(), change: (next: Timeline) => { change(next); setTimeline(next); } } as never}><ClothesHost/></EditorContext.Provider>;
}
const A = 'a'.repeat(20), B = 'b'.repeat(20), FIXED = 'f'.repeat(20);
beforeEach(() => {
  calls.length = 0;
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 200, height: 100 } as DOMRect);
  vi.mocked(requestJson).mockImplementation(async (url, init) => {
    const body = JSON.parse(String(init!.body));
    calls.push([url, body]);
    if (url.endsWith('/preview')) return { token: A, shares: [0.2] } as never;
    if (url.endsWith('/keep')) return { made: Object.fromEntries(Object.keys(body.pictures).map((id) => [id, { id: Number(id) + 20, media_type: 'image' }])) } as never;
    if (url.endsWith('/living')) return { output_photo_id: 202 } as never;
    return { job_id: url.includes('/3/') ? 'fix' : 'find' } as never;
  });
  vi.mocked(waitForJob).mockImplementation(async (id) => (id === 'fix' ? { token: FIXED, found: {}, missed: [] } : { token: A, found: { 2: B }, missed: [3] }) as never);
});
afterEach(() => { change.mockReset(); vi.restoreAllMocks(); });
const open = () => { const shown = render(<Editor/>); act(() => openClothes('a')); return shown; };
const tap = (x: number, y: number) => fireEvent.click(screen.getByAltText('The picture: tap the clothes you mean'), { clientX: x, clientY: y });

describe('Clothes colour', () => {
  it('shows every picture before anything changes, and then changes them all as one step', async () => {
    open();
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Show it' }).disabled).toBe(true);
    tap(100, 40);
    fireEvent.click(screen.getByRole('button', { name: 'Not this' }));
    tap(20, 80);
    fireEvent.click(screen.getByRole('button', { name: '#b48a60' }));
    await waitFor(() => expect(calls.at(-1)?.[1]).toEqual({ parts: [{ taps: [{ x: 0.5, y: 0.4, keep: true }, { x: 0.1, y: 0.8, keep: false }], colour: '#b48a60', everywhere: false, much: 'some' }] }));
    fireEvent.click(screen.getByRole('button', { name: 'All after this' }));
    fireEvent.click(screen.getByRole('button', { name: 'Find and show them' }));
    await screen.findByText(/Nothing has changed yet/);
    expect(calls.at(-1)).toMatchObject(['/api/photos/1/clothes', { others: [2, 3] }]);
    expect(change).not.toHaveBeenCalled();
    // The one it did not find can be tapped by hand, with the same colour.
    fireEvent.click(screen.getByRole('button', { name: 'Tap it myself', description: 'Tap it myself' }));
    expect(screen.getByRole('button', { name: '#b48a60' }).getAttribute('aria-pressed')).toBe('true');
    tap(60, 50);
    fireEvent.click(screen.getByRole('button', { name: 'Use this' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Change 3 pictures' }));
    await waitFor(() => expect(change).toHaveBeenCalledTimes(1));
    expect(calls.find(([url]) => url.endsWith('/keep'))![1]).toEqual({ pictures: { 1: A, 2: B, 3: FIXED } });
    expect(calls.at(-1)).toMatchObject(['/api/photos/22/living', { seconds: 6, fps: 30, move: 'push-in' }]);
    expect(mainLayer(now).items.map((item) => item.media_id)).toEqual([9, 21, 202, 23]);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('leaves what is unticked, and a mark is taken off by tapping it', async () => {
    open();
    tap(100, 40);
    fireEvent.click(screen.getByRole('button', { name: 'Take off mark 1' }));
    expect(screen.getByText(/Tap the shirt/)).toBeTruthy();
    tap(100, 40);
    fireEvent.click(screen.getByRole('button', { name: 'All' }));
    fireEvent.click(screen.getByRole('button', { name: 'Find and show them' }));
    await screen.findByText(/Nothing has changed yet/);
    fireEvent.click(screen.getAllByRole('button', { name: 'Change this picture' })[1]);
    fireEvent.click(screen.getAllByRole('button', { name: 'Change this picture' }).at(-1)!);
    await waitFor(() => expect(change).toHaveBeenCalledTimes(1));
    expect(mainLayer(now).items.map((item) => item.media_id)).toEqual([9, 21, 102, 3]);
  });
});
