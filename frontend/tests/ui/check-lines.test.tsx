import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { CheckLinesHost } from '../../src/editor/CheckLines';
import { EditorContext } from '../../src/editor/state/EditorContext';
import type { Timeline } from '../../src/timeline/model';

vi.mock('../../src/api/client', () => ({ songUrl: (id: string) => `/song/${id}`, photoThumbUrl: (id: number) => `/thumb/${id}` }));
const line = (id: string, start: number, ask = false) => ({ id, start, length: 3, text: `line ${id}`, style: 'shadow', position: 'bottom', color: '#ffffff', size: 40, own: ask ? ['ask:timing'] : [] });
const video = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: [] }, { id: 'lyric-titles', kind: 'text', items: [line('a', 5), line('b', 10, true), line('c', 20, true)] },
  { id: 'song', kind: 'audio', items: [{ id: 's', asset_id: 'f'.repeat(32), name: 'song', start: 0, in: 0, out: 60, speed: 1, volume: 1 }] }] } as unknown as Timeline;
const change = vi.fn();
let players: { currentTime: number }[] = [];
class Player { currentTime = 0; playbackRate = 1; paused = false; ended = false; constructor(public src: string) { players.push(this); } play() { return Promise.resolve(); } pause() { this.paused = true; } }

function Editor() {
  const [timeline, setTimeline] = useState(video);
  return <EditorContext.Provider value={{ timeline, projectId: 5, pause: vi.fn(), change: (next: Timeline) => { change(next); setTimeline(next); } } as never}><CheckLinesHost/></EditorContext.Provider>;
}
const starts = () => change.mock.calls.at(-1)![0].layers[1].items.map((item: { start: number }) => item.start);
const press = (key: string) => act(async () => { fireEvent.keyDown(window, { key }); });

describe('Check the lyrics', () => {
  beforeEach(() => { players = []; vi.stubGlobal('Audio', Player); });
  afterEach(() => { vi.clearAllMocks(); vi.unstubAllGlobals(); });

  it('says how many there are, and can be put away', () => {
    render(<Editor/>);
    expect(screen.getByRole('button', { name: '2 lyrics to check' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Not now' }));
    expect(screen.queryByRole('button', { name: '2 lyrics to check' })).toBeNull();
    expect(change).not.toHaveBeenCalled();
  });

  it('goes on playing when an earlier play was cut short', async () => {
    let fail = () => {};
    vi.spyOn(Player.prototype, 'play').mockImplementationOnce(() => new Promise((_, no) => { fail = () => no(new Error('interrupted')); }));
    render(<Editor/>);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '2 lyrics to check' })); });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Back 5 seconds' })); });
    await act(async () => { fail(); });
    expect(players).toHaveLength(2);
    expect(players[1]).toHaveProperty('paused', false);
    expect(screen.getByRole('button', { name: /Press when it begins/ })).toBeTruthy();
  });

  it('moves a line to where Space is pressed, then goes on to the next, until all are checked', async () => {
    render(<Editor/>);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '2 lyrics to check' })); });
    expect(screen.getByText('1 of 2')).toBeTruthy();
    expect(players.at(-1)!.currentTime).toBe(6);
    players.at(-1)!.currentTime = 12.12;
    await press(' ');
    expect(change).not.toHaveBeenCalled();  // Heard again first, if wanted.
    fireEvent.click(screen.getByRole('button', { name: 'Keep it here' }));
    expect(starts()).toEqual([5, 12, 20]);
    expect(await screen.findByText('2 of 2')).toBeTruthy();
    await press('Enter');
    expect(starts()).toEqual([5, 12, 20]);
    expect(screen.getByText('All the lyrics are checked.')).toBeTruthy();
    expect(change).toHaveBeenCalledTimes(2);
  });
});
