import { expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { EditorContext, type EditorStore } from '../../src/editor/state/EditorContext';
import { ProjectCheckGroup } from '../../src/editor/inspectors/ProjectCheck';
import type { Timeline } from '../../src/timeline/model';

it('checks the timeline as it is now and goes to an issue, selecting its item', async () => {
  const timeline = { format: { width: 640, height: 360, fps: 30 }, layers: [] } as unknown as Timeline;
  const issue = { kind: 'off-frame', start: 4, end: 6, item_id: 'title-1', layer: 'Labels', message: 'The title “Hi” runs off the top of the picture.' };
  const fetched = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ issues: [issue], counts: { 'off-frame': 1 }, checked: { titles_and_graphics: 1, seconds: 8 } })));
  const seek = vi.fn(), select = vi.fn(), pause = vi.fn();
  render(<EditorContext.Provider value={{ timeline, projectId: 7, seek, select, pause } as unknown as EditorStore}><ProjectCheckGroup/></EditorContext.Provider>);
  fireEvent.click(screen.getByRole('button', { name: 'Run the check' }));
  const found = await screen.findByText(/runs off the top/);
  expect(fetched.mock.calls[0][0]).toBe('/api/projects/7/check');
  expect(JSON.parse(String(fetched.mock.calls[0][1]?.body))).toEqual(timeline);
  expect(screen.getByText('Off the picture')).toBeTruthy();
  fireEvent.click(found);
  expect(seek).toHaveBeenCalledWith(4.5);
  expect(select).toHaveBeenCalledWith('title-1');
  expect(screen.getByRole('button', { name: 'Check again' })).toBeTruthy();
});
