import type { Transition } from '../timeline/animation';
import type { Format } from '../timeline/model';
import { DREAM_COLOR, PORTAL_COLOR } from '../timeline/transitions';
import { buildProgram, lookSource } from './look-shader';
import dream from './dream.glsl?raw';
import portal from './portal.glsl?raw';

/**
 * A portal between two clips, in the preview: sparks draw a circle in the air, the next clip shows through it and the
 * camera flies on into it. How it looks is portal.glsl, the same file the GPU engine compiles (portalPicture in
 * gpu_render.swift), so the preview and the export are drawn by the same lines. A dream wave is another look drawn by the
 * same passes: dream.glsl, without sparks.
 */
const PORTAL_SPARKS = 2600;  // As gpu_transitions.py.

/** What the look is told: the frame, how far through it is, its length, which side it opens on, and its light. As portalPicture's. */
export function portalSettings(transition: Pick<Transition, 'kind' | 'duration' | 'direction' | 'color'>, { width, height }: Pick<Format, 'width' | 'height'>, q: number, across: number): number[] {
  const color = transition.color ?? (transition.kind === 'dream' ? DREAM_COLOR : PORTAL_COLOR), side = transition.direction === 'left' ? -1 : transition.direction === 'right' ? 1 : 0;
  return [width, height, q, transition.duration, side, width / across, 0, 0, ...[1, 3, 5].map((at) => parseInt(color.slice(at, at + 2), 16) / 255), 0];
}

/** The programs of a look. */
function looks(look: string) {
  const BEFORE = `${lookSource(look, 'uniform vec4 settings[3]; uniform sampler2D before, after, air, dark, light;')}
#define DOOR doorOf(settings[0], settings[1], settings[2])
`;
  const POINT = `${BEFORE}
uniform float up; out vec2 p; flat out float one;
void place(vec2 at, bool seen){ p = at; one = float(gl_InstanceID); gl_Position = seen ? vec4(2. * at.x / settings[0].x - 1., up * (2. * at.y / settings[0].y - 1.), 0., 1.) : vec4(2., 2., 0., 1.); }
vec2 corner(){ return vec2(gl_VertexID % 2, gl_VertexID / 2); }`;
  const SPARK_POINT = `${POINT}
void main(){ vec3 at = sparkCorner(DOOR, float(gl_InstanceID), corner()); place(at.xy, at.z > .5); }`;
  const WHOLE_POINT = `${POINT}
void main(){ place(corner() * settings[0].xy, true); }`;
  const SHOWN = `${BEFORE}
in vec2 p; flat in float one; out vec4 color;`;
  const SPARK = `${SHOWN}
void main(){ color = sparkDrawn(DOOR, one, p); }`;
  // A clip kept on black and on white (bottom row first, as the canvas has it) as one picture that knows how see-through it is.
  const CLIP = `${SHOWN}
void main(){ vec2 uv = vec2(p.x / settings[0].x, 1. - p.y / settings[0].y); vec3 d = texture(dark, uv).rgb, l = texture(light, uv).rgb; color = vec4(d, clamp(1. - dot(l - d, vec3(1. / 3.)), 0., 1.)); }`;
  const PORTAL = `${SHOWN}
void main(){ color = portal(DOOR, p, before, after, air); }`;
  return { spark: [SPARK_POINT, SPARK], clip: [WHOLE_POINT, CLIP], portal: [WHOLE_POINT, PORTAL] } as const;
}

const UNIT = 8;  // The first of the picture units used here; the editor's own pictures are below it.
const PICTURES = ['before', 'after', 'air', 'dark', 'light'] as const;
type Picture = (typeof PICTURES)[number];
type Program = { program: WebGLProgram; settings: WebGLUniformLocation | null; up: WebGLUniformLocation | null };

export class PortalDrawer {
  private programs: Record<'spark' | 'clip' | 'portal', Program> | null = null;
  private canvases: { width: number; height: number; before: WebGLTexture; after: WebGLTexture; air: WebGLTexture } | null = null;
  private target: WebGLFramebuffer | null = null;
  private able: boolean;

  constructor(private gl: WebGL2RenderingContext, private kind: 'portal' | 'dream') { this.able = Boolean(gl.getExtension('EXT_color_buffer_float')); }

  /** Lays the moment `settings` says over what is on the canvas. Each clip is given as it looks on black and on white. */
  draw(settings: number[], old: [WebGLTexture, WebGLTexture], next: [WebGLTexture, WebGLTexture], { width, height }: { width: number; height: number }) {
    const { gl } = this;
    if (!this.programs) { const made = looks(this.kind === 'dream' ? dream : portal); this.programs = { spark: this.program(...made.spark), clip: this.program(...made.clip), portal: this.program(...made.portal) }; }
    this.target ??= gl.createFramebuffer();
    const onto = gl.getParameter(gl.FRAMEBUFFER_BINDING) as WebGLFramebuffer | null, view = gl.getParameter(gl.VIEWPORT) as Int32Array, clear = gl.getParameter(gl.COLOR_CLEAR_VALUE) as Float32Array;
    const { before, after, air } = this.sized(width, height), { programs } = this, numbers = Float32Array.from(settings);
    const pass = (to: WebGLTexture | null, { program, settings: at, up }: Program, pictures: Partial<Record<Picture, WebGLTexture>>, count = 1) => {
      for (const [n, name] of PICTURES.entries()) { gl.activeTexture(gl.TEXTURE0 + UNIT + n); gl.bindTexture(gl.TEXTURE_2D, pictures[name] ?? null); }
      gl.bindFramebuffer(gl.FRAMEBUFFER, to ? this.target : onto);
      if (to) { gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, to, 0); gl.viewport(0, 0, width, height); gl.clear(gl.COLOR_BUFFER_BIT); } else gl.viewport(view[0], view[1], view[2], view[3]);
      gl.useProgram(program);
      gl.uniform4fv(at, numbers); gl.uniform1f(up, to ? 1 : -1);  // The canvas has its bottom row first.
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count);
    };
    gl.clearColor(0, 0, 0, 0);
    gl.blendFunc(gl.ONE, gl.ZERO);
    pass(before, programs.clip, { dark: old[0], light: old[1] });
    pass(after, programs.clip, { dark: next[0], light: next[1] });
    gl.blendFunc(gl.ONE, gl.ONE);
    if (this.able && this.kind === 'portal') pass(air, programs.spark, {}, PORTAL_SPARKS);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    pass(null, programs.portal, { before, after, air });
    for (const n of PICTURES.keys()) { gl.activeTexture(gl.TEXTURE0 + UNIT + n); gl.bindTexture(gl.TEXTURE_2D, null); }  // Nothing drawn onto may stay bound.
    gl.activeTexture(gl.TEXTURE0);
    gl.clearColor(clear[0], clear[1], clear[2], clear[3]);
  }

  private sized(width: number, height: number) {
    const { gl } = this, kept = this.canvases;
    if (kept?.width === width && kept.height === height) return kept;
    if (kept) for (const texture of [kept.before, kept.after, kept.air]) gl.deleteTexture(texture);
    const canvas = (kind: number, type: number) => {
      const texture = gl.createTexture()!;
      gl.activeTexture(gl.TEXTURE0 + UNIT);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      for (const side of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, side, gl.LINEAR);
      for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
      gl.texImage2D(gl.TEXTURE_2D, 0, kind, width, height, 0, gl.RGBA, type, null);
      return texture;
    };
    return this.canvases = { width, height, before: canvas(gl.RGBA8, gl.UNSIGNED_BYTE), after: canvas(gl.RGBA8, gl.UNSIGNED_BYTE), air: this.able ? canvas(gl.RGBA16F, gl.HALF_FLOAT) : canvas(gl.RGBA8, gl.UNSIGNED_BYTE) };
  }

  private program(point: string, fragment: string): Program {
    const { gl } = this, program = buildProgram(gl, point, fragment);
    gl.useProgram(program);
    for (const [n, name] of PICTURES.entries()) gl.uniform1i(gl.getUniformLocation(program, name), UNIT + n);
    return { program, settings: gl.getUniformLocation(program, 'settings'), up: gl.getUniformLocation(program, 'up') };
  }
}
