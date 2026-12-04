// A long lesson's graphic pictures are fetched a few at a time, earliest in the video first, and a new project's
// queue replaces the old one, so the server stays free to open projects and play.
import { describe, expect, it, vi } from 'vitest';

const calls: { frame: number | undefined; resolve: (url: string) => void }[] = [];
vi.mock('../../src/api/client', async (original) => ({
  ...(await original<object>()),
  fetchTextImage: vi.fn((_text: unknown, _format: unknown, _lit: unknown, frame?: number) => new Promise<string>((resolve) => calls.push({ frame, resolve }))),
}));

import { queueGraphicFrames } from '../../src/editor/actions/graphics';

const list = (id: string, start: number) => ({
  id, start, length: 4, text: id, color: '#ffffff',
  graphic: { kind: 'step-list', style: 'documentary', from: [.5, .5], to: [.5, .5], width: .8, height: .7, line_width: .006, steps: ['a', 'b'], step_times: [0, 1] },
}) as never;
const format = { width: 1280, height: 720, fps: 30 } as never;
const settle = () => new Promise((done) => setTimeout(done, 0));

describe('graphic picture queue', () => {
  it('draws two at a time, earliest first, and drops what a new project no longer needs', async () => {
    const images = new Map<string, string | 'loading'>();
    queueGraphicFrames([list('late', 30), list('early', 2)], format, (text) => (text as { id: string }).id, images, () => undefined);
    expect(calls).toHaveLength(2);
    expect([...images.keys()].filter((k) => k.startsWith('early')).length).toBeGreaterThan(2);
    expect(calls.every((c) => c.frame !== undefined)).toBe(true);
    const waitingBefore = [...images.values()].filter((v) => v === 'loading').length;
    calls[0].resolve('blob:one');
    await settle();
    expect(calls).toHaveLength(3);  // One finished, the next one started; never more than two at once.
    // Another project: what was still waiting is dropped (the two being drawn finish on their own).
    queueGraphicFrames([], format, (text) => (text as { id: string }).id, images, () => undefined);
    const left = [...images.values()].filter((v) => v === 'loading').length;
    expect(left).toBeLessThan(waitingBefore);
    expect(left).toBe(2);
  });
});
