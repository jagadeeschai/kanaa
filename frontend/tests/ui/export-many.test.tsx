import { expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import * as batch from '../../src/api/batch';
import BatchProgress from '../../src/components/BatchProgress';
import ExportManyDialog from '../../src/components/ExportManyDialog';
import StorageDialog from '../../src/components/StorageDialog';

const choice = (id: number, name: string, series: string | null, saved = false) => ({ id, name, series, saved, updated_at: '2026-12-01 00:00:00' });
const drive = { path: '/Volumes/Drive/Films', free: 5e11, problem: null };
const projects = [choice(3, 'S — Ep 10: C', 'S'), choice(2, 'S — Ep 2: B', 'S'), choice(1, 'S — Ep 1: A', 'S', true), choice(4, 'Trip', null)];

it('chooses a series without what is already in the folder, and starts it oldest first', async () => {
  vi.spyOn(batch, 'getBatchChoices').mockResolvedValue({ folder: drive, projects });
  const start = vi.spyOn(batch, 'startBatch').mockResolvedValue({ id: 'x' });
  const started = vi.fn(), closed = vi.fn();
  render(<ExportManyDialog onClose={closed} onStarted={started}/>);
  fireEvent.click(await screen.findByLabelText('Choose all of S'));
  expect(screen.getByText('2 chosen')).toBeTruthy();
  fireEvent.click(screen.getByLabelText(/Then delete the export/));
  fireEvent.click(screen.getByText('Export'));
  await waitFor(() => expect(started).toHaveBeenCalled());
  expect(start).toHaveBeenCalledWith([2, 3], '/Volumes/Drive/Films', true);
});

it('never deletes without a folder, and waits for a missing drive', async () => {
  const load = vi.spyOn(batch, 'getBatchChoices').mockResolvedValue({ folder: { ...drive, free: null, problem: 'Is the drive connected?' }, projects });
  render(<ExportManyDialog onClose={() => {}} onStarted={() => {}}/>);
  fireEvent.click(await screen.findByLabelText('Trip'));
  expect((screen.getByText('Export') as HTMLButtonElement).disabled).toBe(true);
  load.mockResolvedValue({ folder: null, projects });
  fireEvent.click(screen.getByText('Only in Kanaa'));
  await waitFor(() => expect((screen.getByText('Export') as HTMLButtonElement).disabled).toBe(false));
  expect((screen.getByLabelText(/Then delete the export/) as HTMLInputElement).disabled).toBe(true);
});

it('says what did not finish and carries on', async () => {
  const item = { project_id: 1, progress: 0, file: null };
  vi.spyOn(batch, 'getBatch').mockResolvedValue({ batch: { id: 'b', folder: null, clear_local: false, status: 'finished', items: [{ ...item, id: 1, name: 'One', status: 'done', note: null }, { ...item, id: 2, name: 'Two', status: 'failed', note: 'The drive is full.' }] } });
  const changed = vi.fn();
  const again = vi.spyOn(batch, 'tryBatchAgain').mockResolvedValue({});
  render(<BatchProgress started={0} onProblem={() => {}} onChanged={changed}/>);
  expect(await screen.findByText('The drive is full.')).toBeTruthy();
  expect(changed).toHaveBeenCalled();
  fireEvent.click(screen.getByText('Carry on'));
  expect(again).toHaveBeenCalledWith('b');
});

it('clears one kind and says how much went', async () => {
  const state = { free: 3e10, total: 1e12, limit_gb: 2, limits_gb: [1, 2, 5, 10], redrawn: 9.6e9, unused: 0, unused_count: 0, prepared: 2.8e9, exports: 0, exports_count: 0, media: 6e9, sounds: 3e9 };
  vi.spyOn(batch, 'getStorage').mockResolvedValue(state);
  const clear = vi.spyOn(batch, 'clearStorage').mockResolvedValue({ ...state, redrawn: 0, freed: 9.6e9 });
  render(<StorageDialog onClose={() => {}} onExports={() => {}}/>);
  expect((await screen.findByLabelText('Clear leftovers of deleted media') as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText('Clear title pictures and previews'));
  await waitFor(() => expect(screen.getByRole('status').textContent).toBe('9.6 GB cleared'));
  expect(clear).toHaveBeenCalledWith(['redrawn']);
});
