import helpers from './look-helpers.glsl?raw';

/**
 * A look written once for the preview and the GPU engine (title-magic.glsl, portal.glsl) made into WebGL: these lines go
 * before it, as `lookBefore` in gpu_render.swift does for Metal. Pictures drawn on the way are kept top row first.
 */
export const lookSource = (look: string, uniforms: string) => `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
#define TEX sampler2D
#define OUT(T) out T
#define SPOT(uv) (uv)
#define SEE(from, uv) texture(from, uv)
vec4 WORDS(sampler2D from, vec2 uv){ vec4 c = texture(from, uv); return vec4(c.rgb * c.a, c.a); }
${uniforms}
${helpers}
${look}`;

/** A program from the two shaders, saying in the console what is wrong with one that will not build. */
export function buildProgram(gl: WebGL2RenderingContext, point: string, fragment: string): WebGLProgram {
  const program = gl.createProgram()!;
  for (const [type, source] of [[gl.VERTEX_SHADER, point], [gl.FRAGMENT_SHADER, fragment]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(shader));
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) console.error(gl.getProgramInfoLog(program));
  return program;
}
