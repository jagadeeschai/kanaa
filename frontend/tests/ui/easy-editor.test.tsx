import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EasyBar, EasyTop } from '../../src/editor/easy/EasyShell';
import { SceneStrip } from '../../src/editor/easy/SceneStrip';
import type { Timeline } from '../../src/timeline/model';

const timeline = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [{ id: 'a', media_id: 1, start: 0, in: 0, out: 5, speed: 1 }, { id: 'b', media_id: 2, start: 5, in: 0, out: 5, speed: 1 }] },
  { id: 'lyric-titles', kind: 'text', items: [{ id: 'l', start: 6, length: 3, text: 'வா வா' }] },
  { id: 'extra', kind: 'text', items: [{ id: 'logo', start: 0, length: 10, text: 'Credits' }] }] } as unknown as Timeline;

function strip(over = {}) {
  const calls = { onSelect: vi.fn(), onSeek: vi.fn(), onScrubStart: vi.fn(), onMore: vi.fn() };
  render(<SceneStrip timeline={timeline} total={10} playhead={{ current: 1 }} selectedId={null} visuals={() => ({})} soundPeaks={() => undefined} mediaLength={() => 5} {...calls} {...over}/>);
  return calls;
}

describe('The simple editor', () => {
  it('opens a picture and moves there, but stays put on the one showing', async () => {
    const calls = strip();
    await userEvent.click(screen.getByRole('button', { name: 'Picture 2, 5 seconds' }));
    expect(calls.onSelect).toHaveBeenLastCalledWith('b');
    expect(calls.onSeek).toHaveBeenCalledWith(5.05);
    calls.onSeek.mockClear();
    await userEvent.click(screen.getByRole('button', { name: 'Picture 1, 5 seconds' }));
    expect(calls.onSelect).toHaveBeenLastCalledWith('a');
    expect(calls.onSeek).not.toHaveBeenCalled();
  });

  it('opens a line, and lists what else is on screen with it', async () => {
    const calls = strip();
    await userEvent.click(screen.getByRole('button', { name: 'வா வா' }));
    expect(calls.onSelect).toHaveBeenCalledWith('l');
    fireEvent.click(screen.getByRole('button', { name: '1 more here' }));
    expect(calls.onMore.mock.calls[0][0]).toEqual([{ id: 'logo', label: 'Credits' }]);
  });

  it('dragging moves through the film and opens nothing', () => {
    const calls = strip();
    const box = document.querySelector('.ez-film-box') as HTMLElement;
    box.setPointerCapture = () => {};
    fireEvent.pointerDown(box, { button: 0, clientX: 300 });
    fireEvent.pointerMove(box, { buttons: 1, clientX: 300 - 48 });
    fireEvent.pointerUp(box);
    expect(calls.onSeek).toHaveBeenLastCalledWith(3);
    fireEvent.click(screen.getByRole('button', { name: 'Picture 2, 5 seconds' }));
    expect(calls.onSelect).not.toHaveBeenCalled();
  });

  it('has five doors; tapping the open one closes it', async () => {
    const onDoor = vi.fn();
    render(<EasyBar playing={false} total={10} playhead={{ current: 0 }} ratio={1.78} door="audio" onPlay={() => {}} onDoor={onDoor} onShape={() => {}} onFullScreen={() => {}}/>);
    await userEvent.click(screen.getByRole('button', { name: 'Pictures' }));
    await userEvent.click(screen.getByRole('button', { name: 'Song' }));
    expect(onDoor.mock.calls).toEqual([['media'], [null]]);
  });

  it('says when saving failed, and only offers undo when there is something to undo', () => {
    render(<EasyTop name="Song" saved="failed" onBack={() => {}} onUndo={null} onRedo={null} onAllTools={() => {}} onFinish={null}/>);
    expect(screen.getByRole('status').textContent).toBe('Could not save');
    expect(screen.getByRole('button', { name: 'Undo' })).toHaveProperty('disabled', true);
    expect(screen.getByRole('button', { name: 'Finish' })).toHaveProperty('disabled', true);
  });
});
