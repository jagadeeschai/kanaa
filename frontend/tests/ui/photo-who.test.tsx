import { expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { PhotoWho } from '../../src/editor/PhotoWho';

it('a tap on the picture chooses somebody, and their mark takes them off', () => {
  const pick = vi.fn();
  const { rerender } = render(<PhotoWho picture={7} who={[]} onPick={pick}/>);
  const image = screen.getByAltText('The picture: tap the people you mean');
  image.parentElement!.getBoundingClientRect = () => ({ left: 100, top: 50, width: 200, height: 100 }) as DOMRect;
  fireEvent.click(image, { clientX: 150, clientY: 100 });
  expect(pick).toHaveBeenLastCalledWith([[0.25, 0.5]]);
  rerender(<PhotoWho picture={7} who={[[0.25, 0.5], [0.8, 0.4]]} onPick={pick}/>);
  fireEvent.click(screen.getByRole('button', { name: 'Take off person 1' }));
  expect(pick).toHaveBeenLastCalledWith([[0.8, 0.4]]);
  pick.mockClear();
  rerender(<PhotoWho picture={7} who={[]} disabled onPick={pick}/>);
  fireEvent.click(image, { clientX: 150, clientY: 100 });
  expect(pick).not.toHaveBeenCalled();
});
