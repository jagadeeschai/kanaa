import React from 'react';
import { it, expect, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import PassageMusicDialog from '../../src/editor/dialogs/PassageMusicDialog';
import { startHistory, commit, undo } from '../../src/timeline/history';
import { normalizeTimeline } from '../../src/timeline/model';
import { requestJson } from '../../src/api/client';

vi.mock('../../src/api/client', () => ({ requestJson: vi.fn() }));

it('auditions both mixes before committing a single undoable edit', async () => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  const base = normalizeTimeline({ version: 2, layers: [{ kind: 'audio', id: 'a', name: 'Music',
    items: [{ id: 'song', name: 'Theme', media_id: 1, start: 0, in: 0, out: 5, volume: 1, speed: 1 }] }] } as any);
  const region = [{ start: 1, end: 2 }];
  vi.mocked(requestJson).mockResolvedValue({ dips: { song: region } });
  const audition = vi.fn();
  let history = startHistory(base);
  render(<PassageMusicDialog base={base} passage={{ start: 1, end: 2, text: 'Listen here' }}
    stale={false} canPlay audition={audition} stop={vi.fn()} close={vi.fn()} apply={next => { history = commit(history, next); }}/>);
  const before = screen.getByRole('button', { name: 'Hear before' }) as HTMLButtonElement;
  await waitFor(() => expect(before.disabled).toBe(false));
  fireEvent.click(before);
  fireEvent.click(screen.getByRole('button', { name: 'Hear after' }));
  expect(audition.mock.calls[0][0]).toBe(base);
  const after = audition.mock.calls[1][0];
  expect(after.layers.find((layer: any) => layer.id === 'a').items[0].music_dips).toEqual(region);
  expect(history.present).toBe(base);
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }));
  expect(history.present).toBe(after);
  expect(undo(history).present).toBe(base);
});
