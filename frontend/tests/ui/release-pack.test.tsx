import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, test, vi } from 'vitest';
import { openReleasePack, ReleasePackHost } from '../../src/components/ReleasePack';

const line = (n: number) => ({ id: `lyric-line-${n}`, start: 5 + n * 5, length: 4, text: `வரி ${n}` });
const timeline = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [{ id: 'lyric-scene-1', media_id: 1, start: 0, in: 0, out: 120, speed: 1 }] }, { id: 'lyric-titles', kind: 'text', items: Array.from({ length: 20 }, (_, n) => line(n)) }] };
const sent: { url: string; body: Record<string, unknown> }[] = [];
let status: Record<string, unknown>, settings: Record<string, unknown>;

beforeEach(() => {
  sent.length = 0; localStorage.clear(); settings = { text_configured: true, local: false, text_model: 'some-model' };
  status = { status: 'running', progress: 20, phase: 'Making the Shorts, 1 of 3' };
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') sent.push({ url, body: init.body ? JSON.parse(String(init.body)) : {} });
    const answer = url.includes('/release') ? { job_id: 'j' } : url.includes('/status') ? status : url.includes('settings') ? settings : { id: 3, recipe: timeline };
    return new Response(JSON.stringify(answer), { status: 200, headers: { 'content-type': 'application/json' } });
  }));
});
const open = async () => {
  render(<ReleasePackHost onOpen={() => {}}/>);
  await act(async () => { openReleasePack({ id: 3, name: 'என் பாடல் – Living lyric video' }); });
  await waitFor(() => expect((screen.getByLabelText('Name of the song') as HTMLInputElement).value).toBe('என் பாடல்'));
};
const press = async (name: string) => { await act(async () => { fireEvent.click(screen.getByRole('button', { name })); }); };

test('from the Studio: sends the chosen pieces, and nothing to a cloud AI unless ticked', async () => {
  await open();
  const ai = await screen.findByLabelText(/Let AI write the words/) as HTMLInputElement;
  expect(ai.checked).toBe(false); expect(screen.getByText(/sent to some-model/)).toBeTruthy();
  fireEvent.click(screen.getByLabelText(/Wide video/));
  await press('Make the pack');
  const { body } = sent.find((each) => each.url.endsWith('/projects/3/release'))!;
  expect(body.pieces).toEqual(['tall', 'shorts', 'thumbnails', 'words']);
  expect(body.summary).toBeNull(); expect((body.shorts as unknown[]).length).toBe(3); expect(body.title).toBe('என் பாடல்');
});

test('goes on when closed, says when it is ready, and names what could not be made', async () => {
  await open(); await press('Make the pack');
  await waitFor(() => expect(screen.getByText(/Making the Shorts/)).toBeTruthy(), { timeout: 3000 });
  fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' });
  status = { status: 'done', progress: 100, folder_name: 'என் பாடல் – release', files: ['Post words.txt'], problems: [{ piece: 'wide', why: 'No room' }], tall_project_id: 7 };
  await waitFor(() => expect(screen.getByText('Your release pack is ready')).toBeTruthy(), { timeout: 3000 });
  const see = screen.queryByRole('button', { name: 'See it' }); if (see) await act(async () => { fireEvent.click(see); });
  expect(screen.getByText('Post words.txt')).toBeTruthy(); expect(screen.getByText(/The wide video could not be made/)).toBeTruthy();
  await press('Show in Finder');
  expect(sent.at(-1)!.url).toContain('/releases/j/show');
});
