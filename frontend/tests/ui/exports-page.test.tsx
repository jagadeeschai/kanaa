import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const video = (id: number, more = {}) => ({ id, filename: `Video ${id}.mp4`, media_type: 'video', duration: 65, file_size: 5e6, created_at: '2026-12-01 10:00:00', downloaded_at: null, on_this_mac: true, ...more });
const listExports = vi.fn(async (state: string, { offset = 0 } = {}) => ({ photos: state === 'ready' ? [video(offset + 1)] : [video(90, { downloaded_at: '2026-12-02 10:00:00' }), video(91, { on_this_mac: false })], total: state === 'ready' ? 30 : 2, counts: { ready: 30, downloaded: 2 }, series: [] }));
const listActivity = vi.fn(async () => ({ jobs: [{ job_id: 'x', label: 'Export: Old', status: 'failed', done: true, error: 'No space left', can_retry: true, finished_at: '2026-12-01 10:00:00' }], total: 1 }));
vi.mock('../../src/api/shelf', async (original) => ({ ...(await original<object>()), listExports, listActivity }));
vi.mock('../../src/api/batch', () => ({ getBatch: async () => ({ batch: null }) }));

const { default: ExportsPage } = await import('../../src/components/ExportsPage');
const { default: ProjectsPage } = await import('../../src/components/ProjectsPage');
const { billing } = await import('../../src/components/cinema');
const jobs = [{ job_id: 'r', kind: 'video_export', label: 'Export: Now', status: 'running', progress: 40, done: false }] as never;
const page = (tab: 'ready' | 'progress' | 'downloaded' | 'activity', onTab = vi.fn()) => { render(<ExportsPage tab={tab} onTab={onTab} jobs={jobs} version={0} batchesStarted={0} onOpen={vi.fn()} onOpenId={vi.fn()} onMenu={vi.fn()} onProblem={vi.fn()} onChanged={vi.fn()}/>); return onTab; };

describe('Exports page', () => {
  beforeEach(() => { listExports.mockClear(); });
  it('shows one page of videos to download and moves to the next', async () => {
    page('ready');
    expect(await screen.findByText('Video 1')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'More actions for Video 1.mp4' })).toBeTruthy();
    expect(screen.queryByText('Download')).toBeNull();  // It lives in the ⋯ menu.
    expect(screen.getByText('1–24 / 30')).toBeTruthy();
    expect(screen.queryByText('Export: Now')).toBeNull();  // Work in progress has its own tab.
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }));
    expect(await screen.findByText('Video 25')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Next page' }) as HTMLButtonElement).disabled).toBe(true);
  });
  it('marks what was downloaded, and what is no longer on this Mac cannot be opened', async () => {
    page('downloaded');
    const taken = (await screen.findByText('Video 90')).closest('article')!;
    expect(within(taken).getByText('Downloaded')).toBeTruthy();
    const gone = screen.getByText('Video 91').closest('article')!;
    expect(within(gone).getByText('Not on this Mac')).toBeTruthy();
    expect((within(gone).getByTitle('Video 91.mp4') as HTMLButtonElement).disabled).toBe(true);
  });
  it('has running work and past activity in their own tabs', async () => {
    const onTab = page('progress');
    expect(screen.getByText('Export: Now')).toBeTruthy();
    fireEvent.keyDown(screen.getByRole('tab', { name: /In progress/ }), { key: 'ArrowRight' });
    expect(onTab).toHaveBeenCalledWith('downloaded');
  });
  it('lists activity with a way to run failed work again', async () => {
    page('activity');
    expect(await screen.findByText('No space left')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy();
  });
});

describe('Poster titles', () => {
  it('sets the title large and what it belongs to small', () => {
    expect(billing('Snowflake Deep Dives — Ep 9: Dynamic tables vs tasks (v1).mp4')).toEqual({ title: 'Dynamic tables vs tasks', line: 'Ep 9 · Snowflake Deep Dives' });
    expect(billing('Inside a Transformer · 2 · Calculate one act')).toEqual({ title: 'Calculate one act', line: '2 · Inside a Transformer' });
    expect(billing('வா வா வெண்ணிலவே – Living lyric video')).toEqual({ title: 'வா வா வெண்ணிலவே', line: 'Living lyric video' });
    expect(billing('test')).toEqual({ title: 'test', line: '' });
  });
});

describe('Projects by whether they were exported', () => {
  const project = (id: number, name: string, exported_at: string | null) => ({ id, name, kind: 'edit' as const, media_id: 1, updated_at: '2026-12-05 10:00:00', exported_at });
  it('splits them, and says which changed since', async () => {
    render(<ProjectsPage projects={[project(1, 'New one', null), project(2, 'Finished one', '2026-12-05 09:59:58'), project(3, 'Changed one', '2026-12-01 10:00:00')]} loading={false} onOpen={vi.fn()} onMenu={vi.fn()} onExportSeveral={vi.fn()} onNew={vi.fn()}/>);
    await userEvent.click(screen.getByRole('tab', { name: /In progress/ }));
    expect(screen.getByRole('button', { name: 'Open New one' })).toBeTruthy(); expect(screen.queryByRole('button', { name: 'Open Finished one' })).toBeNull();
    await userEvent.click(screen.getByRole('tab', { name: /Exported/ }));
    expect(screen.queryByRole('button', { name: 'Open New one' })).toBeNull();
    expect(within(screen.getByRole('button', { name: 'Open Finished one' }).closest('article')!).getByText('Exported')).toBeTruthy();
    expect(within(screen.getByRole('button', { name: 'Open Changed one' }).closest('article')!).getByText('Edited since export')).toBeTruthy();
  });
});
