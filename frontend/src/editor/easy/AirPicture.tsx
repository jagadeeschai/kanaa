/** Weather as a small picture over a tile: scattered, near and far, as it falls in the made video (living_render.swift). */
import type { WeatherId } from '../../timeline/simple-pictures';

const WIDTH = 120, HEIGHT = 60;
/** The same scatter each time, so a tile never jumps when the panel is drawn again. */
const spread = (n: number, turn: number) => { const value = Math.sin(n * 127.1 + turn * 311.7) * 43758.5453; return value - Math.floor(value); };
type Bit = { x: number; y: number; near: number; turn: number; tint: number };
const bits = (count: number): Bit[] => Array.from({ length: count }, (_, n) => ({ x: spread(n, 1) * WIDTH, y: spread(n, 2) * HEIGHT, near: spread(n, 3) ** 3, turn: spread(n, 4) * 360, tint: spread(n, 5) }));
const PETALS = ['#d9587c', '#f29bb2', '#ffd9e0'], LEAVES = ['#c96f22', '#e0a02f', '#7d8130'];
const pick = (from: string[], tint: number) => from[Math.floor(tint * from.length)];

const DRAWN: Record<Exclude<WeatherId, 'mist'>, { count: number; of: (bit: Bit) => { d: string; fill?: string; stroke?: string; width?: number; opacity: number } }> = {
  rain: { count: 70, of: ({ near }) => ({ d: `M0 0l${-0.6 - near * 1.2} ${6 + near * 16}`, stroke: '#e4eeff', width: 0.35 + near * 0.6, opacity: 0.35 + near * 0.3 }) },
  snow: { count: 60, of: ({ near }) => { const r = 0.5 + near * 1.9; return { d: `M${-r} 0a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`, fill: '#fff', opacity: 0.9 - near * 0.35 }; } },
  petals: { count: 26, of: ({ near, tint }) => { const r = 1.1 + near * 3.4; return { d: `M${-r} 0C${-r * 0.4} ${-r} ${r} ${-r * 0.9} ${r} ${-r * 0.15}L${r * 0.86} 0L${r} ${r * 0.15}C${r} ${r * 0.9} ${-r * 0.4} ${r} ${-r} 0`, fill: pick(PETALS, tint), opacity: 0.95 }; } },
  leaves: { count: 24, of: ({ near, tint }) => { const r = 1.5 + near * 3.8; return { d: `M${-r} 0Q0 ${-r * 0.75} ${r} 0Q0 ${r * 0.75} ${-r} 0`, fill: pick(LEAVES, tint), opacity: 0.95 }; } },
  fireflies: { count: 20, of: ({ near }) => { const r = 0.5 + near * 0.9; return { d: `M${-r} 0a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`, fill: '#fff2a0', opacity: 0.95 }; } },
  glitter: { count: 34, of: ({ near, tint }) => { const r = 1.2 + near * 3.6, w = r * 0.14; return { d: `M0 ${-r}L${w} ${-w}L${r} 0L${w} ${w}L0 ${r}L${-w} ${w}L${-r} 0L${-w} ${-w}Z`, fill: tint > 0.6 ? '#fff' : '#ffd86b', opacity: 0.55 + 0.45 * tint }; } },
};

export function AirPicture({ id }: { id: WeatherId | 'none' }) {
  if (id === 'none') return null;
  if (id === 'mist') return <i className="ez-air ez-air-mist"/>;
  const { count, of } = DRAWN[id], turns = id === 'petals' || id === 'leaves';
  // Drawn twice, one above the other, so it can fall without an end under the pointer.
  return <svg className={`ez-air ez-air-${id}`} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="xMidYMid slice" aria-hidden="true"><g>{[0, -HEIGHT].map((up) => bits(count).map((bit, n) => {
    const { d, fill = 'none', stroke, width, opacity } = of(bit);
    return <path key={`${up}-${n}`} d={d} fill={fill} stroke={stroke} strokeWidth={width} strokeLinecap="round" opacity={opacity} transform={`translate(${bit.x.toFixed(1)} ${(bit.y + up).toFixed(1)})${turns ? ` rotate(${bit.turn.toFixed(0)}) scale(1 ${(0.35 + 0.65 * bit.tint).toFixed(2)})` : ''}`}/>;
  }))}</g></svg>;
}
