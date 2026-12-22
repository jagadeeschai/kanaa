import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { getPhoto } from '../../src/api/client';
import type { Photo } from '../../src/types/photo';
import { mediaUsed, useUsedMedia } from '../../src/editor/hooks/useUsedMedia';

vi.mock('../../src/api/client', () => ({ getPhoto: vi.fn() }));
const asked = vi.mocked(getPhoto);
const photo = (id: number) => ({ id, filename: `AI scene ${id}.png`, media_type: 'image' }) as never;
const timeline = (...ids: number[]) => ({ layers: [{ items: ids.map((media_id) => ({ media_id })) }] });

function Probe({ value }: { value: unknown }) {
  const [media, setMedia] = useState<Photo[]>([photo(1)]);
  const { mediaById, facts } = useUsedMedia(value, media, setMedia);
  return <p>{[...mediaById.values()].filter((item) => facts(item.id)?.media_type === 'image').map((item) => item.filename).join(', ')}</p>;
}

describe('Media a timeline uses', () => {
  afterEach(() => asked.mockReset());

  it('is found wherever the timeline names it', () => {
    expect([...mediaUsed({ layers: [{ items: [{ media_id: 3, living: { original_media_id: 9 }, background: { media_id: 4 }, frame: 12 }] }] })]).toEqual([3, 9, 4]);
  });

  it('is looked up when the library list is too short to hold it, and only then', async () => {
    asked.mockImplementation(async (id) => photo(id));
    const { rerender } = render(<Probe value={null}/>);
    rerender(<Probe value={timeline(1, 161, 162, 161)}/>);
    await waitFor(() => expect(screen.getByText('AI scene 1.png, AI scene 161.png, AI scene 162.png')).toBeTruthy());
    rerender(<Probe value={timeline(1, 161, 162, 163)}/>);  // As when an agent adds a clip.
    await waitFor(() => expect(screen.getByText(/AI scene 163/)).toBeTruthy());
    expect(asked.mock.calls.map(([id]) => id)).toEqual([161, 162, 163]);
  });

  it('does not keep asking for one that is gone, and still brings the others', async () => {
    asked.mockImplementation(async (id) => { if (id === 7) throw new Error('Not Found'); return photo(id); });
    const { rerender } = render(<Probe value={timeline(7, 8)}/>);
    await waitFor(() => expect(screen.getByText(/AI scene 8/)).toBeTruthy());
    rerender(<Probe value={timeline(8, 7)}/>);
    await new Promise((done) => setTimeout(done, 30));
    expect(asked).toHaveBeenCalledTimes(2);
  });
});
