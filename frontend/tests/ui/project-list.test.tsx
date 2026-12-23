import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const longName = 'SnowPro Advanced Architect — Ep 4 · PART 2: Identity & network: sign-in, MFA, network policies, keys (v1)';
const projects = [{ id: 1, name: longName, kind: 'edit', media_id: 'm1', updated_at: '2026-12-05T10:00:00Z' }];
vi.mock('../../src/api/client', () => ({
  listProjects: () => Promise.resolve(projects),
  listPhotos: () => Promise.resolve({ photos: [], total: 0 }),
  listMediaFolders: () => Promise.resolve({ folders: [], unfiled: 0 }),
  getRenderJobs: () => Promise.resolve([]),
  photoThumbUrl: () => '', photoVideoUrl: () => '',
  requestJson: () => Promise.resolve({ photos: [], total: 0, counts: { ready: 0, downloaded: 0 }, series: [] }), retryRenderJob: vi.fn(),
  cancelRenderJob: vi.fn(), deleteProject: vi.fn(), duplicateProject: vi.fn(), getPhoto: vi.fn(), renameProject: vi.fn(),
  createProject: vi.fn(),
}));

// jsdom has no matchMedia; the theme asks it whether the Mac is in dark mode.
window.matchMedia = ((query: string) => ({ matches: false, media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia;

describe('Projects page', () => {
  it('shows the full name on hover and switches to a list that keeps the choice', async () => {
    const { default: App } = await import('../../src/App');
    render(<App/>);
    await userEvent.click(await screen.findByRole('button', { name: 'Projects' }));
    const poster = await screen.findByRole('button', { name: `Open ${longName}` });
    expect(poster.getAttribute('title')).toBe(longName);  // The full title on hover; the poster sets it as series and title.
    expect(poster.textContent).toContain('Ep 4');
    expect(poster.closest('.film-grid')?.classList.contains('list')).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'List view' }));
    expect(screen.getByText(longName).closest('.film-grid')?.classList.contains('list')).toBe(true);
    expect(localStorage.getItem('kanaa.projectView')).toBe('list');
    expect(screen.getByRole('button', { name: 'List view' }).getAttribute('aria-pressed')).toBe('true');
  });
});
