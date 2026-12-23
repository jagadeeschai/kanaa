import { expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const video = { id: 7, filename: 'Song.mp4', media_type: 'video', duration: 65, file_size: 5e6, created_at: '2026-12-01 10:00:00', downloaded_at: null, on_this_mac: true };
vi.mock('../../src/api/client', async (original) => ({ ...(await original<object>()), listProjects: async () => [], listPhotos: async () => ({ photos: [], total: 0 }), listMediaFolders: async () => ({ total: 0, folders: [], unfiled: 0 }), getRenderJobs: async () => [] }));
vi.mock('../../src/api/shelf', async (original) => ({ ...(await original<object>()), listExports: async () => ({ photos: [video], total: 1, counts: { ready: 1, downloaded: 0 }, series: [] }) }));
window.matchMedia = ((query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;

it('downloads an export from its ⋯ menu', async () => {
  const { default: App } = await import('../../src/App');
  let saved = '';
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { saved = this.getAttribute('href') ?? ''; });
  render(<App/>);
  await userEvent.click(await screen.findByRole('button', { name: 'Exports' }));
  await userEvent.click(await screen.findByRole('button', { name: 'More actions for Song.mp4' }));
  await userEvent.click(await screen.findByText('Download'));
  await waitFor(() => expect(saved).toBe('/api/photos/7/download'));
  click.mockRestore();
});
