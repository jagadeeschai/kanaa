import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { Move, SlidersHorizontal } from 'lucide-react';
import { Panel } from '../../src/editor/layout';

describe('Icon rail', () => {
  it('writes a name under each icon, and keeps the full one for screen readers', () => {
    render(<Panel id="names" tabs={[{ id: 'motion', label: 'Motion', Icon: Move }, { id: 'look', label: 'Colour & finish', short: 'Colour', Icon: SlidersHorizontal }]}>{null}</Panel>);
    expect(screen.getByRole('button', { name: 'Motion' }).textContent).toBe('Motion');
    expect(screen.getByRole('button', { name: 'Colour & finish' }).textContent).toBe('Colour');
  });
});
