import { requestJson } from '../api/client';
import type { Format, TextItem, Timeline } from '../timeline/model';

/**
 * Written in light: a point of light travels along each letter's own strokes and leaves the letter behind, cooling.
 * The path, its times and its sparks come from the backend (light_writing.py), so the preview follows the very hand the
 * export does; what they look like is drawn here with the maths of lightSource in native/gpu_render.swift.
 */
export type LightTable = { strokes: string; sparks: string; end: number; after: number; tall: number; unit: number; leaving: boolean };
export type Writing = { enter?: LightTable; exit?: LightTable };

export const isWritten = (item: TextItem) => item.enter?.preset === 'light-write' || item.exit?.preset === 'light-write';

/** Which writing shows `local` seconds into the title, and its own clock then; null at rest. As moment in light_writing.py. */
export function lightMoment(item: Pick<TextItem, 'length' | 'exit'>, made: Writing, local: number): { table: LightTable; clock: number } | null {
  if (made.exit && item.exit && local > item.length - item.exit.duration) return { table: made.exit, clock: local - (item.length - item.exit.duration) };
  if (made.enter && local < made.enter.end + made.enter.after) return { table: made.enter, clock: local };
  return null;
}

/** The same words written the same way share one path, wherever they stand and whenever they come. */
export function writingKey(item: TextItem, format: Format): string {
  const { id: _id, start: _start, transform: _transform, own: _own, ...look } = item as TextItem & { own?: string[] };
  return JSON.stringify([look, format.width, format.height]);
}

const HEAD = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D rows; uniform vec2 frame; uniform float t, tall, unit, end, after; uniform int leaving;
const vec3 HOT = vec3(1., .96, .86), GOLD = vec3(1., .74, .32), EMBER = vec3(1., .42, .10);
const float TRAIL = .24, COOL = .36, BURN = .10, SOFT = .3, FALL = 420., DRAG = 2.2;
float lasting(){ return 1. - smoothstep(end, end + after, t); }
vec4 first(int one){ return texelFetch(rows, ivec2(0, one), 0); }
vec4 second(int one){ return texelFetch(rows, ivec2(1, one), 0); }
float nibOf(vec4 more){ return t < more.x ? 0. : t < more.y ? 1. : more.w > .5 ? exp(-(t - more.y) / .07) * lasting() : 0.; }
vec2 reached(vec4 line, vec4 more){ return mix(line.xy, line.zw, more.y > more.x ? clamp((t - more.x) / (more.y - more.x), 0., 1.) : 1.); }
void sparkAt(vec4 from, vec4 more, out vec2 at, out vec2 u, out float len, out float shine, out vec3 colour){
  float age = t - more.x, slow = exp(-DRAG * age), q = clamp(age / more.y, 0., 1.);
  vec2 v = from.zw * slow + vec2(0., FALL * unit * age);
  at = from.xy + from.zw * (1. - slow) / DRAG + vec2(0., .5 * FALL * unit * age * age);
  float fast = length(v);
  u = fast > 1e-3 ? v / fast : vec2(1., 0.); len = min(.02 * fast, 9. * unit);
  shine = age < 0. || age >= more.y ? 0. : pow(1. - q, 1.3) * (.75 + .25 * sin(age * 40. + more.w * 20.)) * 1.5 * lasting();
  colour = mix(GOLD, HOT, more.w * (1. - q));
}`;
const POINT_HEAD = `${HEAD}
out vec2 p; flat out int row;
void place(vec2 at, bool seen){ p = at; row = gl_InstanceID; gl_Position = seen ? vec4(2. * at / frame - 1., 0., 1.) : vec4(2., 2., 0., 1.); }
vec2 corner(){ return vec2(gl_VertexID % 2, gl_VertexID / 2); }`;
const ARRIVAL_POINT = `${POINT_HEAD}
void main(){ vec4 line = first(gl_InstanceID); float room = second(gl_InstanceID).z + .5 * tall + 1.;
  place(mix(min(line.xy, line.zw) - room, max(line.xy, line.zw) + room, corner()), true); }`;
const ARRIVAL = `${HEAD}
in vec2 p; flat in int row; out vec4 when;
void main(){
  vec4 line = first(row), more = second(row); vec2 e = line.zw - line.xy;
  float along = clamp(dot(p - line.xy, e) / max(dot(e, e), 1e-6), 0., 1.);
  float far = distance(p, line.xy + e * along), reach = .5 * tall, at = mix(more.x, more.y, along);
  if (far >= more.z + reach) discard;
  when = vec4(at, clamp((far - more.z) / reach, 0., 1.), 0., 1.);
  gl_FragDepth = far < more.z ? .5 * at / max(end, 1e-6) : .5 + .5 * far / (more.z + reach);
}`;
const GLOW_POINT = `${POINT_HEAD}
void main(){
  vec4 line = first(gl_InstanceID), more = second(gl_InstanceID);
  float warm = exp(-max(0., t - more.y) / TRAIL) * lasting(), nib = nibOf(more), room = nib > .01 ? 1.4 * tall : .72 * tall + more.z;
  vec2 to = reached(line, more);
  place(mix(min(line.xy, to) - room, max(line.xy, to) + room, corner()), t >= more.x && max(warm, nib) > .01);
}`;
const GLOW = `${HEAD}
in vec2 p; flat in int row; out vec4 color;
float erfish(float x){ float a = abs(x), v = 1. + a * (.278393 + a * (.230389 + a * (.000972 + a * .078108))); return sign(x) * (1. - 1. / (v * v * v * v)); }
void main(){
  vec4 line = first(row), more = second(row); vec2 to = reached(line, more), e = to - line.xy, q = p - line.xy;
  float len = length(e); vec2 u = len > 1e-4 ? e / len : vec2(1., 0.);
  float s = dot(q, u), d = q.y * u.x - q.x * u.y, tight = 1.5 * more.z + unit, wide = .30 * tall;
  float warm = exp(-max(0., t - more.y) / TRAIL) * lasting();
  vec3 light = GOLD * (.8 * warm * exp(-d * d / (tight * tight)) * .5 * (erfish(s / tight) - erfish((s - len) / tight)))
             + EMBER * (.34 * warm * exp(-d * d / (wide * wide)) * .5 * (erfish(s / wide) - erfish((s - len) / wide)));
  float nib = nibOf(more);
  if (nib > .01) {
    vec2 o = p - to; float d2 = dot(o, o), core = 1.4 * more.z + unit, thin = 1.1 * unit;
    float rays = exp(-abs(o.x) / (.32 * tall) - o.y * o.y / (thin * thin)) + exp(-abs(o.y) / (.11 * tall) - o.x * o.x / (thin * thin));
    light += nib * (HOT * (2.2 * exp(-d2 / (core * core)) + 1.1 * rays) + GOLD * .65 * exp(-sqrt(d2) / (.168 * tall)));
  }
  color = vec4(light, 0.);
}`;
const SPARK_POINT = `${POINT_HEAD}
void main(){
  vec4 more = second(gl_InstanceID); vec2 at, u; float len, shine; vec3 colour;
  sparkAt(first(gl_InstanceID), more, at, u, len, shine, colour);
  place(at + (corner() * 2. - 1.) * (9. * more.z + len), shine > 0.);
}`;
const SPARK = `${HEAD}
in vec2 p; flat in int row; out vec4 color;
void main(){
  vec4 more = second(row); vec2 at, u; float len, shine; vec3 colour;
  sparkAt(first(row), more, at, u, len, shine, colour);
  vec2 o = p - at; float a = max(abs(dot(o, u)) - .5 * len, 0.), d = o.y * u.x - o.x * u.y, d2 = (a * a + d * d) / (more.z * more.z);
  color = vec4(colour * shine * (exp(-d2) + .16 * exp(-d2 / 14.)), 0.);
}`;
const WHOLE_POINT = `${POINT_HEAD}
void main(){ place(corner() * frame, true); }`;
/** The letters and the light over them, as a picture with straight alpha like any title's. */
const WHOLE = `${HEAD}
in vec2 p; flat in int row; out vec4 color; uniform sampler2D words, arrival, air;
void main(){
  vec2 uv = p / frame; vec4 c = texture(words, uv); vec2 when = texture(arrival, uv).xy;
  float age = t - when.x, since = max(age, 0.), last = lasting(), cover, heat;
  if (leaving == 1) { cover = age < 0. ? 1. : exp(-since / BURN) * last; heat = age < 0. ? 0. : 1. - exp(-since / .03); }
  else { cover = smoothstep(-.012, .012 + SOFT * min(1., 5. * when.y), age); heat = exp(-since / COOL) * last; }
  float amount = heat * smoothstep(.12, .5, max(c.r, max(c.g, c.b)));
  vec3 hot = leaving == 1 ? mix(EMBER, HOT, exp(-since / BURN)) : mix(GOLD, HOT, smoothstep(.45, .95, heat));
  vec3 rgb = mix(c.rgb, hot, amount), light = 1. - exp(-texture(air, uv).rgb);
  float seen = max(light.r, max(light.g, light.b)), alpha = c.a * cover, whole = seen + alpha * (1. - seen);
  color = vec4((light + rgb * alpha * (1. - seen)) / max(whole, 1e-6), whole);
}`;

type Program = { program: WebGLProgram; at: Record<string, WebGLUniformLocation | null> };
type Kept = { strokes: WebGLTexture; sparks: WebGLTexture; counts: [number, number]; arrival: WebGLTexture; width: number; height: number };
const UNIT = 8;  // The first of the picture units used here; the editor's own pictures are below it.
const SETTLE_MS = 400;  // A setting being dragged is asked about once it rests.
const AT_ONCE = 2;

/** Draws titles being written, for one preview. */
export class LightWriter {
  private made = new Map<string, Writing | 'waiting'>();
  private queue: { key: string; item: TextItem; format: Format }[] = [];
  private asking = 0;
  private timer = 0;
  private programs: Record<'arrival' | 'glow' | 'sparks' | 'whole', Program> | null = null;
  private kept = new Map<LightTable, Kept>();
  private canvas: { width: number; height: number; air: WebGLTexture; whole: WebGLTexture } | null = null;
  private target: WebGLFramebuffer | null = null;
  private able: boolean;

  constructor(private gl: WebGL2RenderingContext, private onReady: () => void) {
    this.able = Boolean(gl.getExtension('EXT_color_buffer_float'));
  }

  /** Asks for the path of every title in the film that is written in light, a couple at a time. */
  prepare(timeline: Timeline) {
    if (!this.able) return;
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => {
      const written = timeline.layers.flatMap((layer) => (layer.kind === 'text' ? layer.items.filter(isWritten) : []));
      const wanted = new Map(written.map((item) => [writingKey(item, timeline.format), { item, format: timeline.format }]));
      this.queue = [...wanted].filter(([key]) => !this.made.has(key)).map(([key, found]) => ({ key, ...found }));
      this.ask();
    }, SETTLE_MS);
  }

  private ask() {
    while (this.asking < AT_ONCE && this.queue.length) {
      const { key, item, format } = this.queue.shift()!;
      this.asking++;
      this.made.set(key, 'waiting');
      requestJson<Writing>('/api/text-light', { method: 'POST', body: JSON.stringify({ text: item, format }) })
        .then((writing) => { this.made.set(key, writing); this.onReady(); })
        .catch(() => { this.made.delete(key); })
        .finally(() => { this.asking--; this.ask(); });
    }
  }

  /** The title's picture (`words`) as it is being written now, as a texture; null at rest, or while its path is coming. */
  draw(item: TextItem, format: Format, local: number, words: WebGLTexture, size: { width: number; height: number }): WebGLTexture | null {
    if (!this.able || !isWritten(item)) return null;
    const writing = this.made.get(writingKey(item, format));
    const now = writing && writing !== 'waiting' ? lightMoment(item, writing, local) : null;
    return now && this.written(now.table, now.clock, format, words, size);
  }

  private written(table: LightTable, clock: number, format: Format, words: WebGLTexture, { width, height }: { width: number; height: number }): WebGLTexture {
    const { gl } = this;
    const before = { target: gl.getParameter(gl.FRAMEBUFFER_BINDING) as WebGLFramebuffer | null, view: gl.getParameter(gl.VIEWPORT) as Int32Array, program: gl.getParameter(gl.CURRENT_PROGRAM) as WebGLProgram,
      clear: gl.getParameter(gl.COLOR_CLEAR_VALUE) as Float32Array, blend: gl.isEnabled(gl.BLEND), scissor: gl.isEnabled(gl.SCISSOR_TEST), from: gl.getParameter(gl.BLEND_SRC_RGB) as number, to: gl.getParameter(gl.BLEND_DST_RGB) as number };
    this.programs ??= { arrival: this.program(ARRIVAL_POINT, ARRIVAL), glow: this.program(GLOW_POINT, GLOW), sparks: this.program(SPARK_POINT, SPARK), whole: this.program(WHOLE_POINT, WHOLE) };
    this.target ??= gl.createFramebuffer();
    if (this.canvas?.width !== width || this.canvas.height !== height) {
      if (this.canvas) { gl.deleteTexture(this.canvas.air); gl.deleteTexture(this.canvas.whole); }
      this.canvas = { width, height, air: this.texture(gl.RGBA16F, width, height, true), whole: this.texture(gl.RGBA16F, width, height, true) };
    }
    gl.disable(gl.SCISSOR_TEST);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.target);
    gl.viewport(0, 0, width, height);
    const kept = this.tables(table, format, width, height);
    const { programs, canvas } = this;
    const onto = (texture: WebGLTexture) => { gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); };
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
    onto(canvas.air);
    this.use(programs.glow, table, clock, format, kept.strokes); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, kept.counts[0]);
    if (kept.counts[1]) { this.use(programs.sparks, table, clock, format, kept.sparks); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, kept.counts[1]); }
    gl.disable(gl.BLEND);
    onto(canvas.whole);
    this.use(programs.whole, table, clock, format, kept.strokes);
    for (const [n, [name, texture]] of ([['words', words], ['arrival', kept.arrival], ['air', canvas.air]] as const).entries()) {
      gl.activeTexture(gl.TEXTURE0 + UNIT + 1 + n); gl.bindTexture(gl.TEXTURE_2D, texture); gl.uniform1i(programs.whole.at[name], UNIT + 1 + n);
    }
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    for (let n = 0; n < 4; n++) { gl.activeTexture(gl.TEXTURE0 + UNIT + n); gl.bindTexture(gl.TEXTURE_2D, null); }  // Nothing drawn onto may stay bound.
    gl.activeTexture(gl.TEXTURE0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, before.target);
    gl.viewport(before.view[0], before.view[1], before.view[2], before.view[3]);
    gl.clearColor(before.clear[0], before.clear[1], before.clear[2], before.clear[3]);
    if (before.blend) gl.enable(gl.BLEND);
    if (before.scissor) gl.enable(gl.SCISSOR_TEST);
    gl.blendFunc(before.from, before.to);
    gl.useProgram(before.program);
    return canvas.whole;
  }

  private use({ program, at }: Program, table: LightTable, clock: number, format: Format, rows: WebGLTexture) {
    const { gl } = this;
    gl.useProgram(program);
    gl.activeTexture(gl.TEXTURE0 + UNIT); gl.bindTexture(gl.TEXTURE_2D, rows); gl.uniform1i(at.rows, UNIT);
    gl.uniform2f(at.frame, format.width, format.height); gl.uniform1f(at.t, clock); gl.uniform1f(at.tall, table.tall); gl.uniform1f(at.unit, table.unit);
    gl.uniform1f(at.end, table.end); gl.uniform1f(at.after, table.after); gl.uniform1i(at.leaving, table.leaving ? 1 : 0);
  }

  /** A path's numbers as textures, and when the pen reaches each pixel, drawn once: the nearest stroke wins by its depth. */
  private tables(table: LightTable, format: Format, width: number, height: number): Kept {
    const { gl } = this;
    const found = this.kept.get(table);
    if (found?.width === width && found.height === height) return found;
    if (this.kept.size >= 6 || found) { for (const old of this.kept.values()) for (const texture of [old.strokes, old.sparks, old.arrival]) gl.deleteTexture(texture); this.kept.clear(); }
    const rowsOf = (packed: string): [WebGLTexture, number] => {
      const numbers = new Float32Array(Uint8Array.from(atob(packed), (letter) => letter.charCodeAt(0)).buffer), count = numbers.length / 8;
      return [this.texture(gl.RGBA32F, 2, Math.max(1, count), false, count ? numbers : new Float32Array(8)), count];
    };
    const [strokes, strokeCount] = rowsOf(table.strokes), [sparks, sparkCount] = rowsOf(table.sparks);
    const arrival = this.texture(gl.RG32F, width, height, false);
    const depth = gl.createRenderbuffer();
    gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, width, height);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, arrival, 0);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
    gl.disable(gl.BLEND); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LESS); gl.depthMask(true);
    gl.clearColor(table.end, 1, 0, 1); gl.clearDepth(1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    this.use(this.programs!.arrival, table, 0, format, strokes);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, strokeCount);
    gl.disable(gl.DEPTH_TEST);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, null);
    gl.deleteRenderbuffer(depth);
    const kept: Kept = { strokes, sparks, counts: [strokeCount, sparkCount], arrival, width, height };
    this.kept.set(table, kept);
    return kept;
  }

  private texture(kind: number, width: number, height: number, smooth: boolean, numbers: Float32Array | null = null): WebGLTexture {
    const { gl } = this;
    const texture = gl.createTexture()!;
    gl.activeTexture(gl.TEXTURE0 + UNIT);  // Unit 0 holds the words' own picture.
    gl.bindTexture(gl.TEXTURE_2D, texture);
    for (const side of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, side, smooth ? gl.LINEAR : gl.NEAREST);
    for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, kind, width, height, 0, kind === gl.RG32F ? gl.RG : gl.RGBA, kind === gl.RGBA16F ? gl.HALF_FLOAT : gl.FLOAT, numbers);
    return texture;
  }

  private program(point: string, fragment: string): Program {
    const { gl } = this;
    const program = gl.createProgram()!;
    for (const [type, source] of [[gl.VERTEX_SHADER, point], [gl.FRAGMENT_SHADER, fragment]] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(shader));
    }
    gl.linkProgram(program);
    const at = Object.fromEntries(['rows', 'frame', 't', 'tall', 'unit', 'end', 'after', 'leaving', 'words', 'arrival', 'air'].map((name) => [name, gl.getUniformLocation(program, name)]));
    return { program, at };
  }
}
