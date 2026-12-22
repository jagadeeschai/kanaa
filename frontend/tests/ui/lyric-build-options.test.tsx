import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import LyricBuildOptions, { rememberedBuild, type LyricBuildChoices } from '../../src/components/LyricBuildOptions';

vi.mock('../../src/api/client', () => ({ listPhotos: vi.fn(async () => ({ photos: [] })) }));
function Options({ start }: { start: LyricBuildChoices }) { const [value, setValue] = useState(start); return <LyricBuildOptions value={value} onChange={setValue}/>; }
const box = (name: RegExp) => screen.getByRole('checkbox', { name }) as HTMLInputElement;

describe('Living pictures in a new lyric video', () => {
  beforeEach(() => localStorage.clear());

  it('are on from the start, also for someone whose earlier choices are remembered', () => {
    expect(rememberedBuild().living).toBe(true);
    localStorage.setItem('kanaa-lyric-build', JSON.stringify({ look: 'calm', night_sky: true }));
    expect(rememberedBuild()).toMatchObject({ look: 'calm', living: true });
  });

  it('take the place of the flat lights, which come back as they were', () => {
    render(<Options start={rememberedBuild()}/>);
    expect([box(/^Living pictures/).checked, box(/^Night sky/).checked, box(/^Night sky/).disabled, box(/^Lamp glow/).disabled]).toEqual([true, false, true, true]);
    fireEvent.click(box(/^Living pictures/));
    expect([box(/^Night sky/).checked, box(/^Lamp glow/).checked, box(/^Night sky/).disabled]).toEqual([true, true, false]);
  });

  it('are not offered with lines gliding into the clear space', () => {
    render(<Options start={{ ...rememberedBuild(), lyric_motion: 'into_clear' }}/>);
    expect([box(/^Living pictures/).checked, box(/^Living pictures/).disabled, box(/^Night sky/).disabled]).toEqual([false, true, false]);
  });
});
