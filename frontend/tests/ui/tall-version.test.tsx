import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { openTallVersion, phaseText, TallVersionHost } from '../../src/components/TallVersion';
import { FormatDialog } from '../../src/editor/dialogs/FormatDialog';

const ask = { id: 7, picture: 3 };
const film = (width: number, height: number) => ({ version: 2, format: { width, height, fps: 30 }, layers: [{ id: 'main', kind: 'video', items: [{ id: 'lyric-scene-1', media_id: 3 }] }, { id: 'lyric-titles', kind: 'text', items: [{ id: 'lyric-line-1' }] }] }) as never;
function serve(...answers: Record<string, unknown>[]) {
  const calls: [string, unknown][] = [], left = [...answers];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push([url, init?.body ? JSON.parse(String(init.body)) : null]);
    const answer = url.endsWith('/tall') ? { job_id: 'j' } : url.includes('/status') ? (left.length > 1 ? left.shift()! : left[0]) : url.endsWith('/projects/9') ? { id: 9, name: 'Our song – Tall', kind: 'edit', media_id: 3 } : {};
    return new Response(JSON.stringify(answer), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  return calls;
}
const done = { status: 'done', progress: 100, project_id: 9, name: 'Our song – Tall', shots: 9, framed: 8, plain: 0, lights_out: 4 };
const show = () => { const onOpen = vi.fn(); render(<TallVersionHost onOpen={onOpen}/>); act(() => openTallVersion(ask)); return onOpen; };
afterEach(() => { vi.unstubAllGlobals(); delete window.kanaaFlush; });

describe('Make a tall version', () => {
  it('says what it does, makes it, says what is worth a look, and opens it after saving this one', async () => {
    const calls = serve({ status: 'running', progress: 30, phase: 'Making the moving pictures, 3 of 41' }, done), onOpen = show();
    const order: string[] = []; window.kanaaFlush = async () => { order.push('saved'); return true; };
    expect(calls).toEqual([]);  // Nothing starts by opening the window.
    await userEvent.click(screen.getByRole('button', { name: 'Make the tall video' }));
    expect(calls[0]).toEqual(['/api/projects/7/tall', {}]);
    expect(await screen.findByText(/Making the moving pictures · 3 of 41/, {}, { timeout: 3000 })).toBeTruthy();
    expect(await screen.findByText('4 soft lights were left out, as they covered faces.', {}, { timeout: 3000 })).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Open the tall video' }));
    expect(order).toEqual(['saved']); expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: 9 }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('goes on with the window closed, and says when the video is ready', async () => {
    serve({ status: 'running', progress: 30, phase: 'Placing the words' }, done); const onOpen = show();
    await userEvent.click(screen.getByRole('button', { name: 'Make the tall video' }));
    await screen.findByText('Placing the words', {}, { timeout: 3000 });
    await userEvent.click(screen.getByRole('button', { name: /^Close/ }));
    expect(screen.queryByRole('dialog')).toBeNull();
    await userEvent.click(await screen.findByRole('button', { name: 'Open it' }, { timeout: 3000 }));
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: 9 }));
  });
  it('says why it could not be made, and lets you stop it', async () => {
    const calls = serve({ status: 'failed', progress: 10, error: 'This project is empty.' }); show();
    await userEvent.click(screen.getByRole('button', { name: 'Make the tall video' }));
    expect((await screen.findByRole('alert', {}, { timeout: 3000 })).textContent).toBe('This project is empty.');
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByRole('button', { name: 'Make the tall video' })).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Make the tall video' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Stop' }));
    expect(calls.some(([url]) => url === '/api/jobs/j/cancel')).toBe(true);
  });
  it('is offered where the shape is chosen, only when there is something to make it from', async () => {
    const onClose = vi.fn(), format = { width: 1920, height: 1080, fps: 30 } as never;
    const { rerender } = render(<FormatDialog clipFormat={null} current={format} onChoose={vi.fn()} onClose={onClose} tall={{ projectId: 7, timeline: film(1080, 1920) }}/>);
    expect(screen.queryByText('Make a tall version')).toBeNull();
    const heard = vi.fn(); window.addEventListener('kanaa:tall-version', heard);
    rerender(<FormatDialog clipFormat={null} current={format} onChoose={vi.fn()} onClose={onClose} tall={{ projectId: 7, timeline: film(1920, 1080) }}/>);
    await userEvent.click(screen.getByRole('button', { name: /Make a tall version/ }));
    expect(onClose).toHaveBeenCalled(); expect((heard.mock.lastCall![0] as CustomEvent).detail).toEqual({ ...ask, timeline: film(1920, 1080) });
    window.removeEventListener('kanaa:tall-version', heard);
  });
  it('reads a counted step in words', () => { expect(phaseText('Placing the words')).toBe('Placing the words'); expect(phaseText('Making the moving pictures, 3 of 41')).toBe('Making the moving pictures · 3 of 41'); });
});
