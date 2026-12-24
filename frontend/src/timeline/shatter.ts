/**
 * A picture, or a title's letters, breaking like glass: cracks run out from one point, then the shards fly.
 * backend/app/services/shatter.py is the same maths, step for step, and says what each part is for; its test holds the
 * two together. Positions are frame pixels from the top left.
 */
type Point = [number, number];
export type ShatterTitle = 'top' | 'center' | 'bottom' | null;
export type Mesh = { width: number; height: number; at: Point; reach: number; title: ShatterTitle; shards: Point[][] };

const CRACKS = 0.2, CAMERA = 1.2, RINGS = 7, SPOKES = 16, TITLE_RINGS = 13, TITLE_SPOKES = 30;
const TITLE_AT = { top: 0.14, center: 0.5, bottom: 0.86 };
const FLASH = [0.5, -0.6, 0.6245], SHINE = [0.35, -0.55, 0.758];
/** How many numbers each shard and each pose takes up in the tables: whole RGBA texels, five and four. */
export const SHARD = 20, POSE = 16;

const fract = (x: number) => x - Math.floor(x);
const clamp = (x: number, low = 0, high = 1) => Math.min(high, Math.max(low, x));
const smooth = (a: number, b: number, x: number) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
function hash(n: number, k: number): number {
  const a = fract(n * 0.1031), b = fract(k * 0.1031 + 0.37);
  const d = a * (b + 33.33) + b * (a + 33.33) + a * (a + 33.33);
  return fract((a + b + 2 * d) * (a + d));
}

/** The corner `back` before the nth, round the shard. */
const ago = (points: Point[], n: number, back: number) => points[(n - back + points.length) % points.length];

function clipped(points: Point[], width: number, height: number): Point[] {
  for (const [axis, limit, sign] of [[0, 0, 1], [0, width, -1], [1, 0, 1], [1, height, -1]] as const) {
    const kept: Point[] = [];
    points.forEach((p, n) => {
      const o = ago(points, n, 1);
      const inside = (p[axis] - limit) * sign >= 0, before = (o[axis] - limit) * sign >= 0;
      if (inside !== before) { const t = (limit - o[axis]) / (p[axis] - o[axis]); kept.push([o[0] + (p[0] - o[0]) * t, o[1] + (p[1] - o[1]) * t]); }
      if (inside) kept.push(p);
    });
    points = kept;
  }
  return points;
}
const area = (points: Point[]) => points.reduce((sum, p, n) => { const o = ago(points, n, 1); return sum + o[0] * p[1] - p[0] * o[1]; }, 0) / 2;
function convex(points: Point[]): boolean {
  const turns = points.map((p, n) => { const o = ago(points, n, 1), l = ago(points, n, 2); return (o[0] - l[0]) * (p[1] - o[1]) - (o[1] - l[1]) * (p[0] - o[0]); });
  return turns.every((turn) => turn > 0) || turns.every((turn) => turn < 0);
}

const meshes = new Map<string, Mesh>();
export function mesh(width: number, height: number, title: ShatterTitle = null): Mesh {
  const key = `${width}x${height}-${title}`, kept = meshes.get(key);
  if (kept) return kept;
  const [cx, cy] = title ? [width * 0.5, height * TITLE_AT[title]] : [width * 0.53, height * 0.44];
  const reach = Math.max(...[0, width].flatMap((x) => [0, height].map((y) => Math.hypot(x - cx, y - cy))));
  const [rings, spokes] = title ? [TITLE_RINGS, TITLE_SPOKES] : [RINGS, SPOKES];
  const at = (ring: number, spoke: number): Point => {
    if (ring === 0) return [cx, cy];
    const n = ring * 100 + (spoke % spokes);
    const gap = (ring / rings) ** 1.5 - ((ring - 1) / rings) ** 1.5;
    const r = ring === rings ? 1.4 : (ring / rings) ** 1.5 + (hash(n, 1) - 0.5) * 0.6 * gap;
    const angle = ((spoke + 0.5 * (ring % 2) + (hash(n, 2) - 0.5) * 0.7) * 2 * Math.PI) / spokes;
    return [cx + Math.cos(angle) * r * reach, cy + Math.sin(angle) * r * reach];
  };
  const pieces: Point[][] = [];
  for (let ring = 0; ring < rings; ring++) for (let spoke = 0; spoke < spokes; spoke++) {
    const a = at(ring, spoke), b = at(ring, spoke + 1), c = at(ring + 1, spoke + 1), d = at(ring + 1, spoke);
    const n = ring * 100 + spoke, whole = ring > 0 && convex([a, b, c, d]);
    const side = (p: Point) => (c[0] - a[0]) * (p[1] - a[1]) - (c[1] - a[1]) * (p[0] - a[0]);
    if (ring === 0) pieces.push([a, c, d]);
    else if (whole && hash(n, 3) < 0.4) pieces.push([a, b, c, d]);
    else if ((whole && hash(n, 4) < 0.5) || !(side(b) * side(d) < 0)) pieces.push([a, b, d], [b, c, d]);
    else pieces.push([a, b, c], [a, c, d]);
  }
  const shards = pieces.map((points) => clipped(points, width, height)).filter((points) => points.length > 2 && Math.abs(area(points)) > 1e-3)
    .map((points) => (area(points) > 0 ? points : points.reverse()));
  const made = { width, height, at: [cx, cy] as Point, reach, title, shards };
  if (meshes.size > 8) meshes.clear();
  meshes.set(key, made);
  return made;
}

/** The shards for the GPU: how many corners, three noughts, then up to eight places. */
export function table(made: Mesh): Float32Array {
  const rows = new Float32Array(made.shards.length * SHARD);
  made.shards.forEach((points, n) => rows.set([points.length, 0, 0, 0, ...points.flat()], n * SHARD));
  return rows;
}

/** Every shard still to be seen, furthest first: its number, its matrix, light, flash, how much it shows, loose, shine. */
export function poses(made: Mesh, q: number): Float32Array {
  const { width, height, at: [ox, oy], reach } = made;
  const camera = CAMERA * width, mx = width / 2, my = height / 2, front = cracked(made, q);
  const [power, fall] = made.title ? [0.55, 0.38] : [1, 0.62];
  const rows: { tz: number; row: number[] }[] = [];
  made.shards.forEach((points, n) => {
    const x = points.reduce((sum, p) => sum + p[0], 0) / points.length, y = points.reduce((sum, p) => sum + p[1], 0) / points.length;
    const h = (k: number) => hash(n + 1, k + 11);
    const away = Math.hypot(x - ox, y - oy), r = away / reach, dx = (x - ox) / Math.max(away, 1), dy = (y - oy) / Math.max(away, 1);
    const start = CRACKS + 0.16 * r + 0.05 * h(0), age = clamp((q - start) / (1 - start));
    const shows = 1 - smooth(0.72 + 0.2 * h(5), 1, age);
    if (shows <= 0) return;
    const burst = 1 - (1 - age) ** 1.7, out = (0.2 + 0.42 * h(1)) * width * power * burst * (0.4 + r);
    const tx = dx * out, ty = dy * out + fall * height * age ** 2.2 * (0.7 + 0.6 * h(2)), tz = camera * (0.1 + 0.72 * h(3) ** 1.5) * power * burst;
    let ax = h(6) - 0.5, ay = h(7) - 0.5, az = (h(8) - 0.5) * 0.5;
    const long = Math.max(Math.sqrt(ax * ax + ay * ay + az * az), 1e-6);
    ax /= long; ay /= long; az /= long;
    const turn = (1.2 + 3.2 * h(4)) * (0.6 * burst + 0.4 * age), c = Math.cos(turn), s = Math.sin(turn), k = 1 - c;
    const [across, down, deep] = ([[c + ax * ax * k, ax * ay * k - az * s, x - mx + tx], [ay * ax * k + az * s, c + ay * ay * k, y - my + ty], [az * ax * k - ay * s, az * ay * k + ax * s, tz]] as const)
      .map(([a, b, e]) => [a, b, e - a * x - b * y]);
    const w = [-deep[0] / camera, -deep[1] / camera, 1 - deep[2] / camera];
    const nx = ax * az * k + ay * s, ny = ay * az * k - ax * s, nz = c + az * az * k;
    const hit = smooth(0, 0.12 * reach, front - away);
    const light = clamp(1 + (0.26 * h(9) - 0.13) * hit + 0.6 * (nx * SHINE[0] + ny * SHINE[1] + Math.abs(nz) * SHINE[2] - SHINE[2]), 0.35, 1.4);
    const flash = 0.85 * Math.abs(nx * FLASH[0] + ny * FLASH[1] + nz * FLASH[2]) ** 24;
    rows.push({ tz, row: [n, ...w.map((v, i) => across[i] + mx * v), ...w.map((v, i) => down[i] + my * v), ...w, light, flash, shows, age > 0 ? 1 : 0, 0.12 + 0.88 * h(10) ** 2, 0] });
  });
  rows.sort((a, b) => a.tz - b.tz);
  return new Float32Array(rows.flatMap(({ row }) => row));
}

/** The picture behind the glass: how large it is laid, and its light. */
export function behind(q: number): [number, number] {
  const e = smooth(0.1, 1, q);
  return [1.07 - 0.07 * e, 0.6 + 0.4 * e];
}

/** How far the cracks have run, in pixels from where the glass was hit. */
export const cracked = (made: Mesh, q: number) => made.reach * 1.1 * Math.min(1, q / CRACKS) ** 0.7;
