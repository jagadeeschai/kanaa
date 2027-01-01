import type { Bird, Doodle, ExplainerGraphic, TextItem } from './model';

// Hand-drawn marks and flying birds: backend/app/services/doodle_graphics.py draws them and works out the same states.
export const DOODLES: { id: Doodle; label: string }[] = [
  { id: 'notes', label: 'Music notes' }, { id: 'note', label: 'Note' }, { id: 'pair', label: 'Two notes' }, { id: 'strum', label: 'Strum lines' }, { id: 'waves', label: 'Sound' },
  { id: 'heart', label: 'Heart' }, { id: 'hearts', label: 'Hearts' }, { id: 'love', label: 'Heart on a string' }, { id: 'sparkles', label: 'Sparkles' }, { id: 'sparkle', label: 'Sparkle' },
  { id: 'burst', label: 'Surprise' }, { id: 'ring', label: 'Shining' }, { id: 'swirl', label: 'Swirl' }, { id: 'coil', label: 'Loops' }, { id: 'drops', label: 'Splash' }, { id: 'puff', label: 'Puff' },
  { id: 'idea', label: 'Idea' }, { id: 'shiver', label: 'Shiver' }, { id: 'swoosh', label: 'Swoosh' }, { id: 'wow', label: '!!' }, { id: 'what', label: '?!' }, { id: 'boom', label: 'Boom' },
  { id: 'stitches', label: 'Stitches' }, { id: 'arrow', label: 'Arrow' },
];
/** Marks of several parts, which can each have a colour of their own. */
export const MANY_PARTS: Doodle[] = ['notes', 'hearts', 'sparkles'];
export const PAINTS = ['#22b3b0', '#9a4db3', '#ffc21f', '#5db040', '#f5842a', '#d8412f'];

/** What can fly across the picture, with the colours each starts in. */
export const BIRDS: { id: Bird; label: string; tile: string; colors: string[]; many: number; height: number }[] = [
  { id: 'bird', label: 'Small birds', tile: 'Birds flying', colors: ['#f5842a', '#f4f1ea', '#22b3b0'], many: 3, height: 0.09 }, { id: 'egret', label: 'White egrets', tile: 'White egrets', colors: ['#fbf9f2'], many: 6, height: 0.09 },
  { id: 'butterfly', label: 'Butterflies', tile: 'Butterflies', colors: ['#f58a1e', '#3d8fe0'], many: 2, height: 0.08 }, { id: 'bee', label: 'Honey bees', tile: 'Honey bees', colors: ['#f2b01e'], many: 1, height: 0.05 },
];

const RATE = 10, DRAWINGS = 3, MOST_WRITTEN = 40, BIRD_RATE = 15, BEAT = 8;
export const isDoodle = (graphic?: ExplainerGraphic | null) => graphic?.kind === 'doodle' || graphic?.kind === 'birds';

const written = (item: TextItem) => (item.enter?.preset !== 'reveal' ? 0 : Math.min(MOST_WRITTEN, Math.max(1, Math.floor(Math.min(item.length, item.enter.duration) * RATE + 0.5))));
export const doodleStates = (item: TextItem) => (item.graphic?.kind === 'birds' ? BEAT : written(item) + DRAWINGS);
export function doodleState(item: TextItem, local: number): number {
  const at = Math.max(0, local);
  if (item.graphic?.kind === 'birds') return Math.floor(at * BIRD_RATE + 1e-6) % BEAT;
  const step = Math.floor(at * RATE + 1e-6), first = written(item);
  return step < first ? step : first + (Math.floor((step - first) / 2) % DRAWINGS);
}

/** Across the picture from outside one side to outside the other, rising and dipping a little: the way birds fly. */
export function flight(length: number, facing: 'right' | 'left' = 'right') {
  const way = facing === 'left' ? -1 : 1, key = (t: number, v: number, ease: 'linear' | 'easeInOut') => ({ t: Math.round(t * length * 1000) / 1000, v, ease });
  return { x: [key(0, 0.5 - 0.78 * way, 'linear'), key(1, 0.5 + 0.78 * way, 'linear')], y: [key(0, 0.54, 'easeInOut'), key(0.35, 0.48, 'easeInOut'), key(0.65, 0.51, 'easeInOut'), key(1, 0.45, 'linear')] };
}
