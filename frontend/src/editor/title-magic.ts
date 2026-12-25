import { fetchTextImage, requestJson } from '../api/client';
import type { Preset } from '../timeline/animation';
import type { Format, TextItem, Timeline } from '../timeline/model';
import type { TitleLook } from '../timeline/templates';
import { writingKey } from './light-writing';
import look from './title-magic.glsl?raw';

/**
 * Titles made of liquid gold, lightning or flowers, in the preview. The backend (title_magic.py) decides where every
 * stream, bolt and flower goes; how they look is title-magic.glsl, the same file the GPU engine compiles, so the preview
 * and the export are drawn by the same lines.
 */
export type MagicTable = { bits: string; field: string; size: [number, number]; set: number[] };
export type Magic = { enter?: MagicTable; exit?: MagicTable };

const MADE_OF = new Set<Preset>(['molten-gold', 'lightning', 'marigold', 'roses', 'jasmine']);
export const isMagic = (item: Pick<TextItem, 'enter' | 'exit'>) => Boolean((item.enter && MADE_OF.has(item.enter.preset)) || (item.exit && MADE_OF.has(item.exit.preset)));

/** Which table draws the title `local` seconds in, and its own clock then; null when it is an ordinary title. As moment in title_magic.py. */
export function magicMoment(item: Pick<TextItem, 'length' | 'exit'>, made: Magic, local: number): { table: MagicTable; clock: number } | null {
  if (made.exit && item.exit && local > item.length - item.exit.duration) return { table: made.exit, clock: local - (item.length - item.exit.duration) };
  return made.enter ? { table: made.enter, clock: local } : null;
}

const asked = (item: TextItem, format: Format) => requestJson<Magic>('/api/text-magic', { method: 'POST', body: JSON.stringify({ text: item, format }) });

const BEFORE = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
#define TEX sampler2D
#define OUT(T) out T
#define SPOT(uv) (uv)
#define SEE(from, uv) texture(from, uv)
vec4 WORDS(sampler2D from, vec2 uv){ vec4 c = texture(from, uv); return vec4(c.rgb * c.a, c.a); }
uniform vec4 settings[6]; uniform sampler2D rows, words, field, air, near, wide;
${look}
#define SETTINGS allOf(settings[0], settings[1], settings[2], settings[3], settings[4], settings[5])
vec4 row(int one, int part){ return texelFetch(rows, ivec2(part, one), 0); }
`;
const POINT = `${BEFORE}
out vec2 p; flat out int one;
void place(vec2 at, bool seen){ p = at; one = gl_InstanceID; gl_Position = seen ? vec4(2. * at / settings[0].xy - 1., 0., 1.) : vec4(2., 2., 0., 1.); }
vec2 corner(){ return vec2(gl_VertexID % 2, gl_VertexID / 2); }`;
const BIT_POINT = `${POINT}
void main(){ vec3 at = bitAt(SETTINGS, row(gl_InstanceID, 0), row(gl_InstanceID, 1), row(gl_InstanceID, 2), corner()); place(at.xy, at.z > .5); }`;
const WHOLE_POINT = `${POINT}
void main(){ place(corner() * settings[0].xy, true); }`;
const SHOWN = `${BEFORE}
in vec2 p; flat in int one; out vec4 color;`;
const BIT = `${SHOWN}
void main(){ color = bitDrawn(SETTINGS, row(one, 0), row(one, 1), row(one, 2), p, field); }`;
const LIT = `${SHOWN}
void main(){ color = lit(SETTINGS, p, words, field, air); }`;
const SOFT = `${SHOWN}
void main(){ color = softened(words, p / settings[0].xy, settings[5].zw); }`;
/** With straight alpha, like any title's picture. */
const TITLE = `${SHOWN}
void main(){ vec4 c = finished(SETTINGS, p, words, field, air, near, wide); color = vec4(c.rgb / max(c.a, 1e-6), c.a); }`;

type Program = { program: WebGLProgram; settings: WebGLUniformLocation | null };
type Canvas = { texture: WebGLTexture; width: number; height: number };
type Kept = { rows: WebGLTexture; count: number; field: WebGLTexture };
const UNIT = 8;  // The first of the picture units used here; the editor's own pictures are below it.
const PICTURES = ['rows', 'words', 'field', 'air', 'near', 'wide'];
const SETTLE_MS = 400;  // A setting being dragged is asked about once it rests.
const AT_ONCE = 2;
const KEPT = 8;

/** Draws such titles for one preview. */
export class TitleMagic {
  private made = new Map<string, Magic | 'waiting'>();
  private queue: { key: string; item: TextItem; format: Format }[] = [];
  private asking = 0;
  private timer = 0;
  private programs: Record<'bit' | 'lit' | 'soft' | 'title', Program> | null = null;
  private kept = new Map<MagicTable, Kept>();
  private canvases: Record<'air' | 'whole' | 'small' | 'other' | 'smaller' | 'last', Canvas> | null = null;
  private target: WebGLFramebuffer | null = null;
  private able: boolean;

  constructor(private gl: WebGL2RenderingContext, private onReady: () => void) {
    this.able = Boolean(gl.getExtension('EXT_color_buffer_float'));
  }

  /** Asks for the plan of every such title in the film, a couple at a time. */
  prepare(timeline: Timeline) {
    if (!this.able) return;
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => {
      const titles = timeline.layers.flatMap((layer) => (layer.kind === 'text' ? layer.items.filter(isMagic) : []));
      const wanted = new Map(titles.map((item) => [writingKey(item, timeline.format), { item, format: timeline.format }]));
      for (const key of this.made.keys()) if (!wanted.has(key) && this.made.get(key) !== 'waiting') this.made.delete(key);  // They are large.
      this.queue = [...wanted].filter(([key]) => !this.made.has(key)).map(([key, found]) => ({ key, ...found }));
      this.ask();
    }, SETTLE_MS);
  }

  private ask() {
    while (this.asking < AT_ONCE && this.queue.length) {
      const { key, item, format } = this.queue.shift()!;
      this.asking++;
      this.made.set(key, 'waiting');
      asked(item, format)
        .then((magic) => { this.made.set(key, magic); this.onReady(); })
        .catch(() => { this.made.delete(key); })
        .finally(() => { this.asking--; this.ask(); });
    }
  }

  /** The title's picture (`words`) as it is now, as a texture; null when it is an ordinary title, or its plan is coming. */
  draw(item: TextItem, format: Format, local: number, words: WebGLTexture, size: { width: number; height: number }): WebGLTexture | null {
    if (!this.able || !isMagic(item)) return null;
    const magic = this.made.get(writingKey(item, format));
    const now = magic && magic !== 'waiting' ? magicMoment(item, magic, local) : null;
    return now && this.drawn(now.table, now.clock, words, size);
  }

  private drawn(table: MagicTable, clock: number, words: WebGLTexture, { width, height }: { width: number; height: number }): WebGLTexture {
    const { gl } = this;
    const before = { target: gl.getParameter(gl.FRAMEBUFFER_BINDING) as WebGLFramebuffer | null, view: gl.getParameter(gl.VIEWPORT) as Int32Array, program: gl.getParameter(gl.CURRENT_PROGRAM) as WebGLProgram,
      clear: gl.getParameter(gl.COLOR_CLEAR_VALUE) as Float32Array, blend: gl.isEnabled(gl.BLEND), scissor: gl.isEnabled(gl.SCISSOR_TEST), from: gl.getParameter(gl.BLEND_SRC_RGB) as number, to: gl.getParameter(gl.BLEND_DST_RGB) as number };
    this.programs ??= { bit: this.program(BIT_POINT, BIT), lit: this.program(WHOLE_POINT, LIT), soft: this.program(WHOLE_POINT, SOFT), title: this.program(WHOLE_POINT, TITLE) };
    this.target ??= gl.createFramebuffer();
    const { rows, field, count } = this.table(table), canvases = this.sized(width, height), { programs } = this;
    gl.disable(gl.SCISSOR_TEST);
    gl.clearColor(0, 0, 0, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.target);
    /** `onto` drawn by one program from the pictures it reads. `step`: how far a softening reaches, in shares of the picture. */
    const pass = (onto: Canvas, { program, settings }: Program, pictures: Partial<Record<string, WebGLTexture>>, { stage = 0, step = [0, 0], bits = false, clear = true } = {}) => {
      for (let n = 0; n < PICTURES.length; n++) { gl.activeTexture(gl.TEXTURE0 + UNIT + n); gl.bindTexture(gl.TEXTURE_2D, pictures[PICTURES[n]] ?? null); }
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, onto.texture, 0);
      gl.viewport(0, 0, onto.width, onto.height);
      if (clear) gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(program);
      const numbers = Float32Array.from([...table.set, stage, table.set[0] / onto.width, ...step]);
      numbers[2] = clock;
      gl.uniform4fv(settings, numbers);
      if (bits) { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count); }
      else { gl.disable(gl.BLEND); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); }
    };
    const { air, whole, small, other, smaller, last } = canvases, glows = table.set[8] < 1.5, tall = table.set[4], [W, H] = table.set;
    pass(air, programs.bit, { rows, field }, { bits: true });
    if (!glows) pass(air, programs.bit, { rows, field }, { bits: true, stage: 1, clear: false });
    else {  // As magicPicture in gpu_render.swift.
      const close = 0.13 * tall, away = 0.62 * tall;
      pass(small, programs.lit, { words, field, air: air.texture });
      pass(other, programs.soft, { words: small.texture }, { step: [close / W, 0] });
      pass(small, programs.soft, { words: other.texture }, { step: [0, close / H] });
      pass(smaller, programs.soft, { words: small.texture }, { step: [away / W, 0] });
      pass(last, programs.soft, { words: smaller.texture }, { step: [0, away / H] });
    }
    pass(whole, programs.title, { words, field, air: air.texture, near: glows ? small.texture : undefined, wide: glows ? last.texture : undefined });
    for (let n = 0; n < PICTURES.length; n++) { gl.activeTexture(gl.TEXTURE0 + UNIT + n); gl.bindTexture(gl.TEXTURE_2D, null); }  // Nothing drawn onto may stay bound.
    gl.activeTexture(gl.TEXTURE0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, before.target);
    gl.viewport(before.view[0], before.view[1], before.view[2], before.view[3]);
    gl.clearColor(before.clear[0], before.clear[1], before.clear[2], before.clear[3]);
    if (before.blend) gl.enable(gl.BLEND); else gl.disable(gl.BLEND);
    if (before.scissor) gl.enable(gl.SCISSOR_TEST);
    gl.blendFunc(before.from, before.to);
    gl.useProgram(before.program);
    return whole.texture;
  }

  private sized(width: number, height: number) {
    const { gl } = this;
    if (this.canvases?.whole.width === width && this.canvases.whole.height === height) return this.canvases;
    for (const old of Object.values(this.canvases ?? {})) gl.deleteTexture(old.texture);
    const canvas = (share: number): Canvas => { const w = Math.max(1, Math.floor(width / share)), h = Math.max(1, Math.floor(height / share)); return { texture: this.texture(gl.RGBA16F, w, h, gl.HALF_FLOAT, null), width: w, height: h }; };
    return this.canvases = { air: canvas(1), whole: canvas(1), small: canvas(4), other: canvas(4), smaller: canvas(8), last: canvas(8) };
  }

  /** A title as it is once it is made, as a picture's address, close up. */
  still(magic: Magic, clock: number, picture: HTMLImageElement): string {
    const { gl } = this, { width, height } = picture, words = this.texture(gl.RGBA8, width, height, gl.UNSIGNED_BYTE, null), numbers = new Float32Array(width * height * 4);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, picture);
    const made = this.drawn(magic.enter!, clock, words, { width, height });
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.target);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, made, 0);
    gl.readPixels(0, 0, width, height, gl.RGBA, gl.FLOAT, numbers);
    const canvas = document.createElement('canvas'), seen = new ImageData(width, height), { set } = magic.enter!;
    for (let n = 0; n < numbers.length; n++) seen.data[n] = numbers[n] * 255;
    // Round the words, in the picture's own shape: their box has a letter's height of room on every side.
    const across = Math.min(width, Math.max(set[14] - set[4], (set[15] - set[4]) * width / height)), down = across * height / width;
    canvas.width = Math.round(across); canvas.height = Math.round(down);
    canvas.getContext('2d')!.putImageData(seen, -Math.round(set[12] + (set[14] - across) / 2), -Math.round(set[13] + (set[15] - down) / 2));
    return canvas.toDataURL();
  }

  /** A plan's numbers as textures. */
  private table(table: MagicTable): Kept {
    const { gl } = this, found = this.kept.get(table);
    if (found) return found;
    if (this.kept.size >= KEPT) { for (const old of this.kept.values()) { gl.deleteTexture(old.rows); gl.deleteTexture(old.field); } this.kept.clear(); }
    const bytes = (packed: string) => Uint8Array.from(atob(packed), (letter) => letter.charCodeAt(0)).buffer;
    const numbers = new Float32Array(bytes(table.bits)), count = numbers.length / 12;
    const kept: Kept = { rows: this.texture(gl.RGBA32F, 3, Math.max(1, count), gl.FLOAT, count ? numbers : new Float32Array(12)), count, field: this.texture(gl.RGBA16F, ...table.size, gl.HALF_FLOAT, new Uint16Array(bytes(table.field))) };
    this.kept.set(table, kept);
    return kept;
  }

  private texture(kind: number, width: number, height: number, type: number, numbers: Float32Array | Uint16Array | null): WebGLTexture {
    const { gl } = this, texture = gl.createTexture()!;
    gl.activeTexture(gl.TEXTURE0 + UNIT);  // Unit 0 holds the words' own picture.
    gl.bindTexture(gl.TEXTURE_2D, texture);
    for (const side of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, side, kind === gl.RGBA32F ? gl.NEAREST : gl.LINEAR);
    for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, kind, width, height, 0, gl.RGBA, type, numbers);
    return texture;
  }

  private program(point: string, fragment: string): Program {
    const { gl } = this, program = gl.createProgram()!;
    for (const [type, source] of [[gl.VERTEX_SHADER, point], [gl.FRAGMENT_SHADER, fragment]] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(shader));
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) console.error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    for (const [n, name] of PICTURES.entries()) gl.uniform1i(gl.getUniformLocation(program, name), UNIT + n);
    return { program, settings: gl.getUniformLocation(program, 'settings') };
  }
}

const STILL_AT = 6;  // Seconds in: the gold has set and every flower is in its place.
const stills = new Map<string, Promise<string>>();
let drawing: Promise<unknown> = Promise.resolve();  // One at a time: a browser keeps few canvases like these, and the preview needs its own.
/** A style's own picture for the Titles list: as it looks once it is made, for those made of something. Each is made once. */
export function titleStill(look: TitleLook, format: Format): Promise<string> {
  const key = JSON.stringify([look, format]), found = stills.get(key);
  if (found) return found;
  const still = isMagic(look as TextItem) ? drawing.then(() => makeStill(look, format)) : makeStill(look, format);
  if (isMagic(look as TextItem)) drawing = still.catch(() => {});
  still.catch(() => stills.delete(key));
  stills.set(key, still);
  return still;
}

async function makeStill(look: TitleLook, small: Format): Promise<string> {
  const item = { ...look, exit: null, id: 'thumb', start: 0, length: STILL_AT + 1 } as TextItem, special = isMagic(item);
  const format = special ? { ...small, width: 2 * small.width, height: 2 * small.height } : small, plain = await fetchTextImage(item, format);  // Seen close up.
  if (!special) return plain;
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl?.getExtension('EXT_color_buffer_float')) return plain;
  try {
    const picture = new Image(); picture.src = plain;
    const [magic] = await Promise.all([asked(item, format), picture.decode()]);
    return magic.enter ? new TitleMagic(gl, () => {}).still(magic, STILL_AT, picture) : plain;
  } finally { gl.getExtension('WEBGL_lose_context')?.loseContext(); }
}
