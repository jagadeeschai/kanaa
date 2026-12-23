import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { Group, HelpContext, Hint, InfoRow, More, Panel } from '../../src/editor/layout';

const tabs = [{ id: 'a', label: 'First', Icon: () => null }, { id: 'b', label: 'Second', Icon: () => null }] as never;

describe('Sections of a settings panel', () => {
  it('opens one at a time, and remembers which for the next item', async () => {
    const panel = (id: string) => <Panel key={id} id="one-open" tabs={tabs}>
      <Group title="Timing">when</Group>
      <Group title="Frame" tab="a" startOpen><p>frame settings</p></Group>
      <Group title="Colour" tab="a" startOpen><p>colour settings</p></Group>
      <Group title="Sound" tab="b" startOpen><p>sound settings</p></Group>
    </Panel>;
    const { rerender } = render(panel('first'));
    expect(screen.getByText('frame settings')).toBeTruthy();
    expect(screen.queryByText('colour settings')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Colour' }));
    expect(screen.getByText('colour settings')).toBeTruthy();
    expect(screen.queryByText('frame settings')).toBeNull();
    rerender(panel('second'));
    expect(screen.getByText('colour settings')).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Colour' }));
    expect(screen.queryByText('colour settings')).toBeNull();
    expect(screen.queryByText('frame settings')).toBeNull();  // Closed by hand stays closed.
    await userEvent.click(screen.getByRole('button', { name: 'Second' }));
    expect(screen.getByText('sound settings')).toBeTruthy();
  });

  it('opens the first section when the one last used is not on this item', async () => {
    const panel = (video: boolean) => <Panel id="fallback" tabs={tabs}>
      <Group title="Look" tab="a" startOpen><p>looks</p></Group>
      {video && <Group title="Speed" tab="a"><p>speeds</p></Group>}
    </Panel>;
    const { rerender } = render(panel(true));
    await userEvent.click(screen.getByRole('button', { name: 'Speed' }));
    expect(screen.getByText('speeds')).toBeTruthy();
    rerender(panel(false));
    expect(screen.getByText('looks')).toBeTruthy();
  });

  it('opens an effect that has just been added, and shows every match of a search', async () => {
    const panel = (added: boolean) => <Panel id="added" tabs={tabs}>
      <Group title="Add an effect" tab="a" startOpen><p>effects</p></Group>
      <Group title="Old film" tab="a" keywords="grain" onlyWhen={added}><p>scratches</p></Group>
      <Group title="Finish" tab="b" keywords="grain"><p>finish</p></Group>
    </Panel>;
    const { rerender } = render(panel(false));
    expect(screen.queryByText('Old film')).toBeNull();
    rerender(panel(true));
    expect(screen.getByText('scratches')).toBeTruthy();
    expect(screen.queryByText('effects')).toBeNull();
    await userEvent.type(screen.getByRole('textbox', { name: 'Find a setting' }), 'grain');
    expect(screen.getByText('scratches')).toBeTruthy();
    expect(screen.getByText('finish')).toBeTruthy();
  });
});

describe('Help', () => {
  it('waits behind the i of its section and opens in place', async () => {
    const guide = vi.fn();
    render(<HelpContext.Provider value={guide}><Panel id="help" tabs={tabs}>
      <Group title="Frame" tab="a" startOpen tip="Fit shows everything." help="framing"><button>Fit</button><Hint>Drag to move it.</Hint></Group>
    </Panel></HelpContext.Provider>);
    expect(screen.getByText('Fit shows everything.').closest('[hidden]')).toBeTruthy();
    expect(screen.getByText('Drag to move it.').closest('[hidden]')).toBeTruthy();
    const i = screen.getByRole('button', { name: 'What this does: Frame' });
    await userEvent.click(i);
    expect(i.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByText('Fit shows everything.').closest('[hidden]')).toBeNull();
    expect(screen.getByText('Drag to move it.').closest('[hidden]')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Open the guide' }));
    expect(guide).toHaveBeenCalledWith('framing');
  });

  it('one control can explain itself without changing it', async () => {
    const change = vi.fn();
    render(<InfoRow info="Removes fan noise."><label><input type="checkbox" onChange={change}/>Clean voice</label></InfoRow>);
    expect(screen.queryByText('Removes fan noise.')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'What this does' }));
    expect(screen.getByText('Removes fan noise.')).toBeTruthy();
    expect(change).not.toHaveBeenCalled();
  });
});

describe('More options', () => {
  it('is not shown when it has nothing inside', () => {
    const photo = false;
    render(<div><More>{photo && <p>steady</p>}</More><More label="Extra"><p>something</p></More></div>);
    expect(screen.queryByText('More options')).toBeNull();
    expect(screen.getByText('Extra')).toBeTruthy();
  });
});
