import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { checkAISettings, getAISettings, getVideoAISettings, saveAISettings, saveVideoAISettings } from '../../src/api/client';
import { AISettingsHost, openAISettings, useAISettingsSaved, type AIPage } from '../../src/components/AISettings';
import Dialog from '../../src/components/Dialog';

vi.mock('../../src/api/client', () => ({ checkAISettings: vi.fn(), getAISettings: vi.fn(), getVideoAISettings: vi.fn(), saveAISettings: vi.fn(), saveVideoAISettings: vi.fn() }));
const openai = { configured: true, base_url: 'https://api.openai.com/v1', model: 'gpt-image-2.5-flare', text_model: '', vision_model: '', text_configured: false, local: false, key_source: 'local' as const };
const video = { provider: 'atlas' as const, base_url: 'https://api.atlascloud.ai/api/v1', model: 'alibaba/wan-2.6/image-to-video-flash', text_model: 'alibaba/wan-2.6/text-to-video', resolution: '720p' as const, configured: false, key_source: null };
const voice = vi.fn();
const page = () => within(screen.getByRole('tabpanel'));
const button = (name: string) => page().getByRole('button', { name }) as HTMLButtonElement;
async function open(which: AIPage = 'pictures') {
  render(<AISettingsHost/>);
  act(() => openAISettings(which));
  await waitFor(() => expect(screen.getByRole('tab', { name: /Voice/ }).textContent).not.toContain('…'));
}

describe('AI settings', () => {
  beforeEach(() => {
    vi.mocked(getAISettings).mockResolvedValue(openai); vi.mocked(getVideoAISettings).mockResolvedValue(video);
    vi.mocked(saveAISettings).mockImplementation(async (body) => ({ ...openai, ...body, configured: !body.clear_key, key_source: body.clear_key ? null : 'local', local: body.base_url.includes('localhost') }) as never);
    vi.mocked(saveVideoAISettings).mockImplementation(async (body) => ({ ...video, ...body, configured: true, key_source: 'local' }) as never);
    vi.mocked(checkAISettings).mockResolvedValue({ models: ['chat-1', 'chat-2', 'gpt-image-2.5-flare'], listed: true });
    voice.mockResolvedValue({ ok: true, json: async () => ({ configured: false }) }); vi.stubGlobal('fetch', voice);
  });
  afterEach(() => { vi.clearAllMocks(); vi.unstubAllGlobals(); });

  it('says at a glance what is connected, and asks no service by itself', async () => {
    await open();
    expect(screen.getByRole('tab', { name: /Pictures/ }).textContent).toContain('Key saved');
    expect(screen.getByRole('tab', { name: /Video/ }).textContent).toContain('Not set up');
    expect(page().queryByLabelText('Picture and Ask AI key')).toBeNull();
    expect(checkAISettings).not.toHaveBeenCalled();
  });

  it('lists the models of the service, and picking one is saved', async () => {
    const heard = vi.fn();
    const Listener = () => { useAISettingsSaved(heard); return null; };
    render(<Listener/>);
    await open();
    fireEvent.click(button('Check connection'));
    await page().findByText('Connected. Pick a model from its list.');
    const field = page().getByRole('combobox', { name: 'Ask AI model' });
    fireEvent.keyDown(field, { key: 'ArrowDown' });
    expect(screen.getAllByRole('option').map((each) => each.textContent)).toEqual(['chat-1', 'chat-2', 'gpt-image-2.5-flare']);
    fireEvent.keyDown(field, { key: 'ArrowDown' }); fireEvent.keyDown(field, { key: 'Enter' });
    expect((field as HTMLInputElement).value).toBe('chat-2');
    fireEvent.click(button('Save'));
    await page().findByText('Saved and connected.');
    expect(vi.mocked(saveAISettings).mock.calls[0][0]).toMatchObject({ api_key: undefined, text_model: 'chat-2', base_url: openai.base_url });
    expect(heard).toHaveBeenCalledWith(expect.objectContaining({ text_model: 'chat-2' }));
  });

  it('never hands a saved key to another service', async () => {
    await open();
    fireEvent.click(page().getByRole('radio', { name: /Another service/ }));
    fireEvent.change(page().getByLabelText('Address'), { target: { value: 'https://api.example.com/v1' } });
    expect(page().getByText(/belongs to the other service/)).toBeTruthy();
    expect(button('Save').disabled).toBe(true);
    fireEvent.change(page().getByLabelText('Picture and Ask AI key'), { target: { value: 'test-key' } });
    expect(button('Save').disabled).toBe(false);
    fireEvent.click(page().getByRole('radio', { name: /^OpenAI/ }));
    expect(page().getByText('Key saved')).toBeTruthy();
  });

  it('needs no key for a service on this Mac', async () => {
    await open();
    fireEvent.click(page().getByRole('radio', { name: /On this Mac/ }));
    expect((page().getByLabelText('Address') as HTMLInputElement).value).toBe('http://localhost:11434/v1');
    expect(button('Save').disabled).toBe(false);
  });

  it('asks before removing a key, and says when the service refuses one', async () => {
    vi.mocked(checkAISettings).mockRejectedValue(new Error('The AI provider refused the API key. Check it in AI settings.'));
    await open();
    fireEvent.click(button('Check connection'));
    expect((await page().findByRole('alert')).textContent).toContain('refused the API key');
    expect(screen.getByRole('tab', { name: /Pictures/ }).textContent).toContain('Needs attention');
    fireEvent.click(button('Remove'));
    expect(saveAISettings).not.toHaveBeenCalled();
    fireEvent.click(button('Remove'));
    await page().findByText('Key removed.');
    expect(vi.mocked(saveAISettings).mock.calls[0][0].clear_key).toBe(true);
  });

  it('keeps what was typed while another page is looked at', async () => {
    await open('video');
    expect(button('Save').disabled).toBe(true);
    fireEvent.click(page().getByRole('radio', { name: /1080p/ }));
    fireEvent.change(page().getByLabelText('Video key'), { target: { value: 'test-key' } });
    fireEvent.keyDown(screen.getByRole('tab', { name: /Video/ }), { key: 'ArrowDown' });
    expect(page().getByText('Google key')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: /Video/ }));
    fireEvent.click(button('Save'));
    await page().findByText('Saved.');
    expect(vi.mocked(saveVideoAISettings).mock.calls[0][0]).toMatchObject({ provider: 'atlas', resolution: '1080p', api_key: 'test-key' });
  });

  it('takes the Google key as a chosen or a dropped file', async () => {
    await open('voice');
    voice.mockResolvedValue({ ok: true, json: async () => ({ configured: true }) });
    fireEvent.drop(page().getByText('Choose the key file').closest('label')!, { dataTransfer: { files: [new File(['{}'], 'key.json')] } });
    await page().findByText('Key saved.');
    expect(voice).toHaveBeenLastCalledWith('/api/voice/key', expect.objectContaining({ method: 'POST' }));
  });

  it('closes alone when it was opened over another window', async () => {
    const under = vi.fn();
    render(<Dialog title="Under" onClose={under}>x</Dialog>);
    await open();
    const tab = screen.getByRole('tab', { name: /Pictures/ });
    tab.focus();
    expect(fireEvent.keyDown(tab, { key: 'Tab' }), 'the window underneath leaves the focus alone').toBe(true);
    fireEvent.keyDown(document.body, { key: 'Escape' });
    expect(under).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog', { name: 'AI settings' })).toBeNull();
  });
});
