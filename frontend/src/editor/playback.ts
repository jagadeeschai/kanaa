import { splitPanels, SPLIT_SHADER } from '../timeline/split-transition';
import { splitScreenParts, SPLIT_SCREEN_SHADER } from '../timeline/split-screen';
import { karaokeLit } from '../timeline/karaoke';
import { CHOKE_HIGH, CHOKE_LOW, CHOKE_REACH, matchGain, WRAP_BLUR, WRAP_EDGE, WRAP_GAIN } from '../timeline/composite';
import { dividerFor, splitAt } from '../timeline/compare';
import { cracked, mesh, POSE, poses, SHARD, table, type Mesh } from '../timeline/shatter.ts';
import { dipColour, animatedLook, cardCorners, CROSS_BLUR, dipWeights, LETTER_PRESETS, MOVING, MOVING_KINDS, type TransitionKind, letterLooks, LOOKS, MAX_LETTERS, PICTURE_REST, REST, STREAK_TAPS, TRICK_COPIES, WHIP_BLUR, type Look } from '../timeline/animation';
import { keyChroma, keyKind, toHex } from '../timeline/chroma';
import { valueAt } from '../timeline/evaluate';
import { shutterTaps } from '../timeline/shutter';
import { LightWriter } from './light-writing';
import { PortalDrawer, portalSettings } from './portal';
import { TitleMagic } from './title-magic';
import { is3d as isTitle3d } from '../timeline/title3d';
import { AudioMixer } from './audio';
import { blurGrid, BLUR_FEATHER, BLUR_REACH } from '../timeline/blur';
import { rampShare, rampSpeed } from '../timeline/ramp';
import { litWord } from '../timeline/captions';
import { lutAtlasUrl } from '../api/client';
import { DEFAULT_ADJUST, REST_TRANSFORM, barShares, clipLength, duration, fittedSize, transitionHalf, type Adjust, type AdjustItem, type AdjustLayer, type BlurLayer, type Caption, type ShapeMask, type CaptionLayer, type Clip, type Sound, type TextItem, type TextLayer, type Timeline, type VideoLayer } from '../timeline/model';
import { isBrandLayer } from '../timeline/brand';
import { adjustStrength, cinemaBarHeight } from '../timeline/adjust';
import { wheelVectors } from '../timeline/colourWheels';
import { alphaBox, corners, DEFAULT_DEPTH_ANGLE, hexColour, homography, invert, is3d, layers, layerShade, pinFade, poseAt, trickBounds, type Box, type Matrix, type Point } from '../timeline/title3d';
import { graphicState } from '../timeline/graphics';

/** A title picture's letter box as shares of the picture (alphaBox in title3d.ts), so any size of the picture agrees. */
function pictureBox(image: HTMLImageElement): Box | null {
  const canvas = document.createElement('canvas'); canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context || !canvas.width || !canvas.height) return null;
  context.drawImage(image, 0, 0);
  const box = alphaBox(context.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height);
  return box && [box[0] / canvas.width, box[1] / canvas.height, box[2] / canvas.width, box[3] / canvas.height];
}

/** `reversed` marks the clip's reversed copy, which runs from the source's end; `duration` is the source's. */
export type PlaybackSource = { url: string; kind: 'video' | 'image'; width: number; height: number; duration?: number | null; reversed?: boolean; pendingCutout?: boolean };
type Slot = { video: HTMLVideoElement; texture: WebGLTexture; clipId: string | null; url: string | null; fresh: boolean };
type LayerSlots = { slots: [Slot, Slot] };
type Crossing = { before: Clip; after: Clip; p: number };
/** `bound`: draw this already-bound texture (the composite so far, for an adjustment layer) instead of the clip's media. */
type Pose = { look?: Look; opacity?: number; scale?: number; sideways?: boolean; bound?: WebGLTexture };

const DRIFT_RESEEK_SECONDS = 0.25;
const DRIFT_NUDGE_SECONDS = 0.02;
const MAX_NUDGE = 0.05;
// A cut-out overlay (the see-through people copy) must sit exactly on the picture under it; it is silent, so
// snapping it is free. It is anchored to the base video element's actual position, not the master clock.
const OVERLAY_RESEEK_SECONDS = 0.04;
const OVERLAY_NUDGE = 0.5;
const SEEK_NUDGE_SECONDS = 0.25 / 30;
const MAX_BUFFER_SIDE = 1280;

const BLEND_NUMBERS = { add: 6, normal: 0, multiply: 1, screen: 2, overlay: 3, darken: 4, lighten: 5 };
const STRUGGLE_WINDOW_MS = 5000;
const STRUGGLE_EVENTS = 6;
const SLOW_FRAME_MS = 100;
const THROTTLED_FRAME_MS = 900; // A hidden page updates about once a second, which isn't the project's fault.
const MIN_ZOOM = 0.02;
const BLUR_TAPS = 24;
const smoothstep = (low: number, high: number, x: number) => { const t = Math.min(1, Math.max(0, (x - low) / (high - low))); return t * t * (3 - 2 * t); };

const VERTEX = `#version 300 es
in vec2 p; out vec2 uv; uniform vec4 box; uniform float turn; uniform vec2 frame;
void main(){ uv=p; vec2 d=(p-.5)*box.zw*frame; float c=cos(turn), s=sin(turn);
  vec2 pos=box.xy+vec2(d.x*c-d.y*s, d.x*s+d.y*c)/frame; gl_Position=vec4(pos.x*2.-1.,1.-pos.y*2.,0,1); }`;
/**
 * Shards of glass (timeline/shatter.ts), as native/gpu_render.swift draws them: each a flat polygon of the picture posed
 * in perspective, its corners and its pose read from two small tables. A title's shards move with the title's own frame
 * (box, turn) and stop at its edge, as the export's do.
 */
const SHATTER_VERTEX = `#version 300 es
precision highp float; uniform highp sampler2D shards, poses; uniform vec2 frame; uniform vec4 box; uniform float turn;
out vec2 at; out vec3 seen; flat out int row;
void main(){
  vec4 one = texelFetch(poses, ivec2(0, gl_InstanceID), 0), two = texelFetch(poses, ivec2(1, gl_InstanceID), 0), three = texelFetch(poses, ivec2(2, gl_InstanceID), 0);
  int shard = int(one.x), last = int(texelFetch(shards, ivec2(0, shard), 0).x) - 1, corner = gl_VertexID % 3;
  int n = corner == 0 ? 0 : min(gl_VertexID / 3 + corner, last);
  vec4 pair = texelFetch(shards, ivec2(1 + n / 2, shard), 0);
  at = n % 2 == 0 ? pair.xy : pair.zw; row = gl_InstanceID;
  vec3 p = vec3(at, 1.);
  seen = vec3(dot(one.yzw, p), dot(two.xyz, p), dot(vec3(two.w, three.xy), p));
  vec2 d = (seen.xy - .5 * frame * seen.z) * box.zw; float c = cos(turn), s = sin(turn);
  vec2 pos = box.xy * seen.z + vec2(d.x * c - d.y * s, d.x * s + d.y * c) / frame;
  gl_Position = vec4(2. * pos.x - seen.z, seen.z - 2. * pos.y, 0., seen.z);
}`;
const SHATTER_FRAGMENT = `#version 300 es
precision highp float; precision highp int; in vec2 at; in vec3 seen; flat in int row; out vec4 color;
uniform highp sampler2D shards, poses; uniform sampler2D tex, onWhite; uniform vec2 frame, hit; uniform float cracked, opacity; uniform int title;
vec2 corner(int shard, int n){ vec4 pair = texelFetch(shards, ivec2(1 + n / 2, shard), 0); return n % 2 == 0 ? pair.xy : pair.zw; }
void main(){
  vec4 three = texelFetch(poses, ivec2(2, row), 0), four = texelFetch(poses, ivec2(3, row), 0);
  int shard = int(texelFetch(poses, ivec2(0, row), 0).x), corners = int(texelFetch(shards, ivec2(0, shard), 0).x);
  float inside = 1e9; vec2 a = corner(shard, corners - 1);
  for (int n = 0; n < corners; n++) { vec2 b = corner(shard, n), e = b - a; inside = min(inside, (e.x * (at.y - a.y) - e.y * (at.x - a.x)) / max(length(e), 1e-6)); a = b; }
  float slope = max(length(vec2(dFdx(inside), dFdy(inside))), 1e-6);
  vec2 there = seen.xy / seen.z;
  if (there.x < 0. || there.y < 0. || there.x > frame.x || there.y > frame.y) discard;
  float unit = max(frame.x, frame.y) / 1920.;
  bool loose = four.y > .5;
  float cover = loose ? clamp(inside / slope, 0., 1.) : 1.;
  float reach = loose ? 1. : 1. - clamp((distance(at, hit) - cracked) / (40. * unit) + .5, 0., 1.);
  vec2 uv = at / frame; vec4 c;
  if (title == 1) { c = texture(tex, uv); c.rgb *= c.a; }
  else { uv.y = 1. - uv.y; c.rgb = texture(tex, uv).rgb; c.a = clamp(1. - dot(texture(onWhite, uv).rgb - c.rgb, vec3(1. / 3.)), 0., 1.); }
  float deep = inside / unit, glow = ((title == 1 ? .4 : .7) * (1. - smoothstep(.5, 1.6, deep)) + .1 * clamp(1. - deep / 9., 0., 1.)) * reach * four.z + three.w;
  color = vec4(clamp(c.rgb * three.z + glow * vec3(.92, .97, 1.) * c.a, vec3(0.), vec3(c.a)), c.a) * cover * four.x * opacity;
}`;
/** The cinematic finish over the whole frame. Matches finish_service.py: the same grade, glow, vignette, grain and bars. */
const FINISH_VERTEX = `#version 300 es
in vec2 p; void main(){ gl_Position = vec4(p * 2. - 1., 0., 1.); }`;
// Blur on fast moves: the shutter's samples, summed at 1/N each in a float buffer, laid over the frame as one layer.
const SHUTTER_FRAGMENT = `#version 300 es
precision highp float; out vec4 color; uniform sampler2D tex; uniform vec2 viewport;
void main(){ color = texture(tex, gl_FragCoord.xy / viewport); }`;
const FINISH_FRAGMENT = `#version 300 es
precision highp float; out vec4 color; uniform sampler2D backdrop; uniform vec2 viewport;
uniform sampler2D lutTex; uniform int useLut; uniform float lutAmount;
uniform float grade, glow, vignette, grain, seed; uniform vec2 bars; uniform vec3 barColour;
float luma(vec3 c){ return dot(c, vec3(.2126, .7152, .0722)); }
vec3 lookup(vec3 c){ float n=float(textureSize(lutTex,0).y); float blue=clamp(c.b,0.,1.)*(n-1.); float lo=floor(blue), hi=min(n-1.,lo+1.);
  float y=(clamp(c.g,0.,1.)*(n-1.)+.5)/n; float red=clamp(c.r,0.,1.)*(n-1.);
  vec3 a=texture(lutTex,vec2((lo*n+red+.5)/(n*n),y)).rgb; vec3 b=texture(lutTex,vec2((hi*n+red+.5)/(n*n),y)).rgb; return mix(a,b,fract(blue)); }
vec3 tone(vec3 c){ float l = luma(c); float shadow = 1. - smoothstep(0., .55, l); float high = smoothstep(.45, 1., l);
  return clamp(c + grade * (shadow * vec3(-.06, .02, .07) + high * vec3(.08, .02, -.07)), 0., 1.); }
vec3 graded(vec2 at){ vec3 c=texture(backdrop,at).rgb; if(useLut==1)c=mix(c,lookup(c),lutAmount); return tone(c); }
float hash(vec2 q){ return fract(sin(dot(q, vec2(12.9898, 78.233)) + seed * 7.13) * 43758.5453); }
void main(){
  vec2 at = gl_FragCoord.xy / viewport; float aspect = viewport.x / viewport.y;
  vec3 c = graded(at);
  if (glow > 0.) {
    // The highlights, blurred: a Gaussian of sigma 3% of the height, sampled on a spiral.
    vec3 sum = vec3(0.); float total = 0.;
    for (int i = 0; i < 40; i++) {
      float r = sqrt((float(i) + .5) / 40.) * 2.5; float a = float(i) * 2.39996;
      vec2 off = vec2(cos(a), sin(a)) * r * .03 * vec2(1. / aspect, 1.);
      float w = exp(-.5 * r * r);
      sum += clamp((graded(at + off) - .5) * 2., 0., 1.) * w; total += w;
    }
    c = 1. - (1. - c) * (1. - sum / total * glow);
  }
  if (vignette > 0.) { vec2 d = (at - .5) * vec2(aspect, 1.); c *= 1. - vignette * smoothstep(.45, 1.05, length(d) / length(vec2(aspect, 1.) * .5)); }
  if (grain > 0.) c = clamp(c + (hash(floor(gl_FragCoord.xy)) - .5) * grain * .16, 0., 1.);
  if (at.y < bars.y || at.y > 1. - bars.y || at.x < bars.x || at.x > 1. - bars.x) c = barColour;
  color = vec4(c, 1.);
}`;
/** A title in 3D: every frame pixel is taken back into the title picture through the inverse of its homography
 * (title3d.ts), so perspective is exact. Matches title3d_render.py, which warps the same way with OpenCV. */
import { flyState } from '../timeline/flyReveal';
import { MATERIAL_FRAGMENT, MATERIAL_LOOKS, sweepAt } from '../timeline/titleMaterial';

const TITLE_FRAGMENT = `#version 300 es
precision highp float; out vec4 color; uniform sampler2D tex; uniform mat3 toPicture; uniform vec2 frame, viewport;
uniform vec4 bounds; uniform float opacity; uniform vec4 shade; uniform vec2 matte;
// Picture tricks (PictureLook in animation.ts), in the title picture's pixels; picture_tricks in title3d_render.py does the same.
uniform vec4 letters; uniform vec4 wipe; uniform vec2 copies; uniform vec3 lineColour; uniform float streak;
// Letter by letter (letterLook in animation.ts; moving_letters in title3d_render.py): the letter map's red is each
// pixel's letter (0: none, it stays); letterA is a letter's middle and how far it moves, letterB its size and opacity.
uniform sampler2D labels; uniform int letterCount; uniform vec4 letterA[${MAX_LETTERS}]; uniform vec4 letterB[${MAX_LETTERS}];
${MATERIAL_FRAGMENT}
uniform vec2 surfaceReveal;
vec4 raw(vec2 at) {
  vec4 c = texture(tex, at / frame);
  c = titleGlint(at,face(at, vec4(c.rgb*c.a,c.a)));
  if (surfaceReveal.x == 0.) return c;
  vec2 uv=(at-letters.xy)/max(vec2(1.),letters.zw-letters.xy);
  float field=uv.x+.06*sin(uv.y*17.+3.*sin(uv.x*9.))+.035*sin(uv.x*43.+uv.y*29.);
  if(surfaceReveal.x==2.) field=1.-uv.y+.12*sin(uv.x*19.+surfaceReveal.y*4.)+.06*sin(uv.y*16.+uv.x*12.);
  float softness=surfaceReveal.x==2. ? .19 : .035;
  float d=surfaceReveal.y*1.65-.32-field;
  if(surfaceReveal.x==3. && shade.a<.5) c.rgb=mix(c.rgb,c.a*vec3(1.,.33,.035),1.-smoothstep(0.,.10,abs(d)));
  return c*smoothstep(-softness,softness,d);
}
float letterAt(vec2 at) {
  if (at.x < 0. || at.y < 0. || at.x >= frame.x || at.y >= frame.y) return 0.;
  return floor(texelFetch(labels, ivec2(at), 0).r * 255. + .5);
}
vec4 pm(vec2 at) {
  if (letterCount == 0) return raw(at);
  vec4 c = letterAt(at) < .5 ? raw(at) : vec4(0.);
  for (int i = 0; i < ${MAX_LETTERS}; i++) {
    if (i >= letterCount) break;
    vec4 a = letterA[i], b = letterB[i];
    if (b.y <= 0.) continue;
    vec2 q = a.xy + (at - a.xy - a.zw) / b.x;
    if (abs(letterAt(q) - float(i + 1)) > .5) continue;
    vec4 top = raw(q) * b.y;
    c = top + c * (1. - top.a);
  }
  return c;
}
void main(){
  vec2 at = vec2(gl_FragCoord.x, viewport.y - gl_FragCoord.y) * frame / viewport;
  vec3 q = toPicture * vec3(at, 1.);
  if (q.z <= 0.) discard;
  vec2 p = q.xy / q.z;
  if (matte.x > .5) {
    float window = p.x>=0. && p.y>=0. && p.x<frame.x && p.y<frame.y ? texture(tex,p/frame).a : 0.;
    color=vec4(0.,0.,0.,(1.-window*opacity)*(1.-matte.y)); return;
  }
  if (p.x < bounds.x || p.y < bounds.y || p.x > bounds.z || p.y > bounds.w) discard;
  vec4 c = pm(p);
  float lw = letters.z - letters.x, lh = letters.w - letters.y;
  if (streak > 0.) {
    // A sideways blur: STREAK_TAPS samples either side, weighted by a bell curve out to three of its widths.
    vec4 sum = vec4(0.); float total = 0.;
    for (int k = -${STREAK_TAPS}; k <= ${STREAK_TAPS}; k++) {
      float x = float(k) * 3. / ${STREAK_TAPS}.; float w = exp(-.5 * x * x);
      sum += pm(p + vec2(x * streak * lh, 0.)) * w; total += w;
    }
    c = sum / total;
  }
  float d = copies.x * lh; int trick = int(copies.y + .5);
  if (d > 0. && trick == 1) {
    vec4 red = pm(p + vec2(d, 0.)), blue = pm(p - vec2(d, 0.));
    c = vec4(red.r, c.g, blue.b, max(max(red.a, c.a), blue.a));
  } else if (d > 0. && trick == 2) {
    float w = .7 * min(1., copies.x / .05); vec2 dir = vec2(.94, .34) * d;
    vec4 k1 = pm(p + 2. * dir), k2 = pm(p + dir), k3 = pm(p - dir), k4 = pm(p - 2. * dir);
    c.rgb += w * (k1.rgb * vec3(1., .25, .25) + k2.rgb * vec3(1., .85, .2) + k3.rgb * vec3(.2, .9, 1.) + k4.rgb * vec3(.6, .3, 1.));
    c.a = clamp(c.a + w * (k1.a + k2.a + k3.a + k4.a), 0., 1.);
    c.rgb = min(c.rgb, vec3(c.a));
  } else if (d > 0. && trick == 3) {
    vec4 behind = vec4(0.);
    for (int k = ${TRICK_COPIES}; k >= 1; k--) {
      vec4 copy = pm(p - vec2(0., float(k) * d / ${TRICK_COPIES}.)) * pow(.5, float(k));
      behind = copy + behind * (1. - copy.a);
    }
    c = c + behind * (1. - c.a);
  }
  if (wipe.x < 1.) { float soft = max(wipe.y, .01); float edge = wipe.x * (1. + soft); c *= 1. - smoothstep(edge - soft, edge, (p.x - letters.x) / lw); }
  if (wipe.z < 1.) { float edge = wipe.z * 1.02; c *= 1. - smoothstep(edge - .02, edge, 1. - (p.y - letters.y) / lh); }
  if (wipe.w >= 0.) {
    float thick = max(2., .05 * lh);
    float a = clamp(wipe.w / 2. * lw - abs(p.x - (letters.x + letters.z) / 2.) + .5, 0., 1.) * clamp(min(p.y - (letters.w - thick), letters.w - p.y) + .5, 0., 1.);
    c = vec4(lineColour * a, a) + c * (1. - a);
  }
  vec3 straight = c.a > 1e-4 ? c.rgb / c.a : vec3(0.);
  vec3 rgb = mix(straight, shade.rgb, shade.a);
  float a = c.a * opacity;
  color = vec4(rgb * a, a);
}`;
/**
 * Transitions that move pixels, as moving_transitions.py builds them in the export: each clip has been drawn on black
 * (c0) and on white (c1), so its colour and how see-through it is are both known. Positions are frame pixels from the
 * top left. kind: 0 copies `under` back, 1 spin in, 2 spin out, 3 doorway, 4 puzzle left, 5 puzzle right, 6 mosaic,
 * 7 ripple, 8 cross zoom.
 */
const TRANSITION_FRAGMENT = `#version 300 es
precision highp float; out vec4 color;
uniform sampler2D a0, a1, b0, b1, under; uniform vec2 frame, viewport; uniform int kind; uniform float q;
uniform mat3 cardA, cardB;  // Cube and swap: frame (pixel edges) back to each clip's picture.
const float PI = 3.14159265;
vec4 clip(sampler2D on0, sampler2D on1, vec2 at) {
  if (at.x < 0. || at.y < 0. || at.x > frame.x - 1. || at.y > frame.y - 1.) return vec4(0.);
  vec2 uv = vec2((at.x + .5) / frame.x, 1. - (at.y + .5) / frame.y);
  vec3 dark = texture(on0, uv).rgb, light = texture(on1, uv).rgb;
  return vec4(dark, clamp(1. - dot(light - dark, vec3(1. / 3.)), 0., 1.));
}
vec4 A(vec2 at) { return clip(a0, a1, at); }
vec4 B(vec2 at) { return clip(b0, b1, at); }
${SPLIT_SHADER}
${SPLIT_SCREEN_SHADER}
float even(float size) { return max(2., floor(size / 2.) * 2.); }
// A picture scaled by s and laid in the middle: even sizes, a whole-pixel place, and pixel centres mapped as ffmpeg's
// scale and overlay do.
vec2 inScaled(vec2 at, float s) {
  vec2 size = vec2(even(frame.x * s), even(frame.y * s));
  vec2 corner = floor((frame - size) / 2.);
  return (at - corner + .5) * frame / size - .5;
}
void main() {
  vec2 at = vec2(gl_FragCoord.x, viewport.y - gl_FragCoord.y) * frame / viewport - .5;
  if (kind == 0) { color = vec4(texture(under, gl_FragCoord.xy / viewport).rgb, 1.); return; }
  if (kind == 16) {  // Shatter: the new picture behind the glass, a little large and dim until the glass is gone (behind in shatter.ts).
    float e = smoothstep(.1, 1., q); vec4 c = B((at + .5 - frame / 2.) / (1.07 - .07 * e) + frame / 2. - .5);
    color = vec4(c.rgb * (.6 + .4 * e), c.a); return;
  }
  if(kind==14){color=splitPicture(at);return;}
  if(kind==15){color=splitScreen(at);return;}
  if(kind==13){
    float d=at.x/frame.x+.2*at.y/frame.y-(-.25+1.5*q);
    float m=clamp(.5-d/.1,0.,1.);
    float glow=.9*exp(-pow(d/.08,2.))*sin(PI*q);
    color=mix(mix(A(at),B(at),m),vec4(1.,242./255.,205./255.,1.),glow);return;
  }
  float e = q * q * (3. - 2. * q);
  vec2 mid = frame / 2.;
  if (kind == 1 || kind == 2) {
    bool inward = kind == 1;
    float s = inward ? max(e, .001) : max(1. - e, .001);
    float turn = (inward ? 1. - e : e) * 2. * PI * ${MOVING.spinTurns}.;
    // Turned back (clockwise) out of the picture's anticlockwise turn, then back to its own size.
    vec2 r = at - mid;
    vec2 back = vec2(r.x * cos(turn) - r.y * sin(turn), r.x * sin(turn) + r.y * cos(turn)) + mid;
    vec2 source = inScaled(back, s);
    vec4 spun = inward ? B(source) : A(source);
    vec4 still = inward ? A(at) : B(at);
    color = spun + still * (1. - spun.a);
    return;
  }
  if (kind == 3) {
    // The doors move by whole pixels, as overlay places them.
    float half_ = floor(frame.x / 2.), open = floor(e * frame.x / 2.);
    vec4 behind = B(inScaled(at, ${MOVING.doorBack} + ${(1 - 0.75).toFixed(2)} * e));
    vec4 left = at.x + open < half_ ? A(at + vec2(open, 0.)) : vec4(0.);
    vec4 right = at.x - open >= half_ ? A(at - vec2(open, 0.)) : vec4(0.);
    color = right + (left + behind * (1. - left.a)) * (1. - right.a);
    return;
  }
  if (kind == 4 || kind == 5) {
    bool fromRight = kind == 4;
    float cols = ${MOVING.puzzleCols}., rows = ${MOVING.puzzleRows}.;
    float r = min(floor(at.y / (frame.y / rows)), rows - 1.);
    color = A(at);
    // Pieces laid one after another, latest on top: look from the latest down.
    for (int i = 0; i < ${MOVING.puzzleCols}; i++) {
      float c = fromRight ? float(i) : cols - 1. - float(i);
      float order = (fromRight ? cols - 1. - c : c) + r;
      float p = clamp((q - ${MOVING.puzzleStagger} * order / (cols - 1. + rows - 1.)) / ${(1 - 0.5).toFixed(1)}, 0., 1.);
      float shift = pow(1. - p, 3.) * frame.x * (fromRight ? 1. : -1.);
      float x0 = floor(c * frame.x / cols + .5), x1 = floor((c + 1.) * frame.x / cols + .5);
      float x = at.x - trunc(x0 + shift) + x0;  // overlay's place: towards zero.
      if (x >= x0 && x < x1) { color = B(vec2(x, at.y)); break; }
    }
    return;
  }
  if (kind == 6) {
    float cols = ${MOVING.mosaicCols}., rows = ${MOVING.mosaicRows}., tiles = cols * rows;
    float c = min(floor(at.x / (frame.x / cols)), cols - 1.), r = min(floor(at.y / (frame.y / rows)), rows - 1.);
    float x0 = floor(c * frame.x / cols + .5), x1 = floor((c + 1.) * frame.x / cols + .5), wide = x1 - x0;
    float p = clamp((q - ${MOVING.mosaicStagger} * mod((c + r * cols) * ${MOVING.mosaicStep}. + 3., tiles) / (tiles - 1.)) / ${(1 - 0.6).toFixed(1)}, 0., 1.);
    bool old = p < .5;
    float shown = max(2., floor(wide * (old ? 1. - 2. * p : 2. * p - 1.) / 2.) * 2.);
    float left = x0 + floor((wide - shown) / 2.);
    if (at.x < left || at.x >= left + shown) { color = vec4(0.); return; }
    vec2 source = vec2(x0 + (at.x - left + .5) * wide / shown - .5, at.y);
    color = old ? A(source) : B(source);
    return;
  }
  if (kind == 7) {
    vec2 r = at - mid; float d = length(r);
    float shift = floor(${MOVING.rippleAmp} * frame.y * sin(PI * q) * sin(${MOVING.rippleWaves}. * 2. * PI * d / length(mid) - q * ${MOVING.rippleSpeed}.) * r.x / max(d, 1.) + .5);
    float shiftY = floor(${MOVING.rippleAmp} * frame.y * sin(PI * q) * sin(${MOVING.rippleWaves}. * 2. * PI * d / length(mid) - q * ${MOVING.rippleSpeed}.) * r.y / max(d, 1.) + .5);
    vec2 source = at + vec2(shift, shiftY);
    color = A(source) * (1. - q) + B(source) * q;
    return;
  }
  if (kind == 9 || kind == 10) {
    // Cube and swap: each clip a card in 3D (cardCorners), drawn through its homography; in a swap the new card is
    // behind the old until halfway.
    vec3 sa = cardA * vec3(at + .5, 1.), sb = cardB * vec3(at + .5, 1.);
    vec2 pa = sa.xy / sa.z, pb = sb.xy / sb.z;
    vec4 old = sa.z > 0. && all(greaterThanEqual(pa, vec2(0.))) && all(lessThanEqual(pa, frame)) ? A(pa - .5) : vec4(0.);
    vec4 fresh = sb.z > 0. && all(greaterThanEqual(pb, vec2(0.))) && all(lessThanEqual(pb, frame)) ? B(pb - .5) : vec4(0.);
    bool newOnTop = kind == 9 || q >= .5;
    color = newOnTop ? fresh + old * (1. - fresh.a) : old + fresh * (1. - old.a);
    return;
  }
  if (kind == 11 || kind == 12) {
    // A page turned from the right (or, mirrored, the left): the old picture left of the fold, its back over it from
    // 2·fold − W (the picture mirrored, faint on light paper), the new clip right of it. Whole pixels, as the export.
    bool mirrored = kind == 12;
    float x = mirrored ? frame.x - 1. - at.x : at.x;
    float fold = floor(frame.x * (1. - e)), from = 2. * fold - frame.x;
    float i = floor(x + .5);
    if (i >= fold) { color = B(vec2(mirrored ? frame.x - 1. - i : i, at.y)); return; }
    if (i < from) { color = A(vec2(mirrored ? frame.x - 1. - i : i, at.y)); return; }
    float j = frame.x - 1. - (i - from);
    vec4 back = A(vec2(mirrored ? frame.x - 1. - j : j, at.y));
    vec3 tint = (back.a > 0. ? back.rgb / back.a : vec3(0.)) * ${MOVING.paperShow} + ${MOVING.paper}. / 255.;
    color = vec4(min(tint, vec3(1.)) * back.a, back.a);
    return;
  }
  // Cross zoom: the average of ${MOVING.zoomTaps} sizes along lines from the middle, into the old clip and out of the new, faded.
  vec4 old = vec4(0.), fresh = vec4(0.);
  float streaks = sin(PI * q);
  for (int t = 0; t < ${MOVING.zoomTaps}; t++) {
    float factor = 1. + ${MOVING.zoomBlur} * streaks * float(t) / ${MOVING.zoomTaps - 1}.;
    old += A(inScaled(at, (1. + ${(1.8 - 1).toFixed(1)} * e) * factor));
    fresh += B(inScaled(at, (${MOVING.zoomReach} - ${(1.8 - 1).toFixed(1)} * e) * factor));
  }
  color = old / ${MOVING.zoomTaps}. * (1. - q) + fresh / ${MOVING.zoomTaps}. * q;
}`;
const FRAGMENT = `#version 300 es
precision highp float; in vec2 uv; out vec4 color; uniform sampler2D tex;
uniform float opacity, brightness, contrast, saturation, gamma, fade, blur; uniform int crossMode, crossFlip; uniform float crossShift; uniform int rotation, blendMode, keyType; uniform sampler2D backdrop; uniform vec2 keyColor; uniform float keySimilarity, keySoftness, keySpill; uniform vec2 flip, blurAspect; uniform vec3 tint; uniform int hideMode, hideShape; uniform float hideAmount; uniform vec2 pixelGrid; uniform vec4 fill; uniform int useShape; uniform sampler2D shapeTex; uniform vec2 viewport;
uniform float oldFilm, oldGrain, oldScratches, oldDust, oldWeave, oldSeed;
uniform int signalMode; uniform float signalAmount, signalSplit, signalJitter, signalScanlines, signalNoise;
uniform int lensMode; uniform float lensAmount, lensCount, lensRefraction, lensSoftness;
uniform float splashAmount, splashTolerance, splashSoftness; uniform vec3 splashColor;
uniform float dreamyAmount, dreamySoftness, dreamyWarmth;
// Colour wheels (colourWheels.ts): lift, gamma, gain per channel. useWheels 0 leaves the picture as it is.
uniform int useWheels; uniform vec3 wheelLift, wheelGamma, wheelGain;
uniform int titleParticle; uniform float titleParticleProgress; uniform vec2 dustFrame;
// Mirrored in timeline_service.py: mirror_filters, zoom_blur_filters, tilt_shift_filters, tone_grade_filters (ZOOM_TAPS, TILT_SIGMA).
uniform int mirrorMode; uniform float mirrorSegments, mirrorTurn, picAspect;
uniform float zoomReach; uniform vec2 zoomCenter;
uniform float tiltBlur, tiltFocus, tiltBand, tiltSat; uniform vec2 tiltSigma;
uniform int toneMode; uniform float toneBalance, toneAmount; uniform vec3 toneShadow, toneHigh;
// Keyed-clip compositing, mirrored in timeline_service.py (composited, light_wrap): edge tightening pulls the matte in,
// colour match multiplies by measured gains, light wrap lays the blurred backdrop over a narrow band inside the edge.
uniform vec2 chokeSigma, wrapSigma; uniform float wrapAmount, wrapBlur; uniform vec3 matchGain;
// A clip's crop (timeline_schema.Crop): the part of its picture shown, x0, y0, x1, y1 from the top left. As crop_filters.
uniform vec4 cropBox;
float filmHash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123); }
vec4 pick(vec2 at){
  vec4 c=texture(tex,at);
  if (keyType > 0) {
    // ffmpeg's chromakey: distance in BT.709 limited-range chroma, over the square root of two. Then its despill.
    float l = dot(c.rgb, vec3(.2126, .7152, .0722));
    vec2 chroma = vec2((128. + 224. * (c.b - l) / 1.8556) / 255., (128. + 224. * (c.r - l) / 1.5748) / 255.);
    c.a *= clamp((length(chroma - keyColor) / 1.41421356 - keySimilarity) / keySoftness, 0., 1.);
    if (keyType == 1) c.g -= max(c.g - (c.r + c.b) * .5, 0.) * keySpill;
    else c.b -= max(c.b - (c.r + c.g) * .5, 0.) * keySpill;
  }
  c.rgb*=c.a; return c;
}
// Letters blown away as gold dust, or gathering out of it. Mirrors dust_frame in particle_frames.py and dustKernel in
// gpu_render.swift: ten winds followed back from each pixel, each grain belonging to one. R is the frame, 1920 on its long side.
float dustHash(vec2 p) { vec2 k = fract(p*.1031); float d = k.x*(k.y+33.33)+k.y*(k.x+33.33)+k.x*(k.x+33.33); return fract((k.x+k.y+2.*d)*(k.x+d)); }
vec4 dusted(vec2 uv, vec2 R, float progress){
    float SOFT = max(.5, .5 * fwidth(uv.x * R.x));
    vec2 P = uv * R;
    vec4 total = vec4(0.);
    float gone = 1. - progress;
    for (int i = 0; i < 10; i++) {
        float f = float(i), a = fract(f*.618+.17), b = fract(f*.414+.53), age = 0.;
        vec2 q = P;
        for (int n = 0; n < 4; n++) {
            float order = .62*(1.-smoothstep(.08,.92,q.x/R.x)) + .38*(.5+.25*sin(q.x*.031+q.y*.047+1.7)+.25*sin(q.x*.071-q.y*.039+b*6.28));
            age = clamp((gone-order*.55)/.45, 0., 1.);
            float reach = (.35+1.1*a*a+.2*b)*260.*pow(age,1.5);
            q = P - reach*vec2(1.,.28+.5*b) - age*(vec2(sin(q.y*.024+f*2.4+age*2.),cos(q.x*.021+f*1.7))*38. + vec2(sin(q.y*.11+f*4.1),cos(q.x*.093+f*3.3))*12.);
        }
        vec2 cell = floor(q/2.6);
        if (floor(dustHash(cell+7.)*10.) == f && q.x >= 0. && q.y >= 0. && q.x < R.x && q.y < R.y) {
            vec4 c = pick(q/R);
            float own = dustHash(cell+vec2(31.,53.)), size = 2.6*mix(.80,.30+.35*own,smoothstep(0.,.45,age));
            float cover = age <= 0. ? 1. : (1.-smoothstep(size-SOFT,size+SOFT,length(q-(cell+.5)*2.6)))*(1.-smoothstep(.45+.45*own,1.,age));
            vec3 lit = min(vec3(c.a), mix(c.rgb, vec3(1.,.80,.46)*(.75+.5*own)*c.a, .55*smoothstep(0.,.4,age)));
            total += vec4(lit, c.a)*cover*(1.-total.a);
        }
    }
    return total;
}
// The clip's alpha blurred by about sigma (source share): the centre and two rings, Gaussian weights.
float blurredAlpha(vec2 at, vec2 sigma){
  float total = pick(at).a, weight = 1.;
  for (int i = 0; i < 8; i++) {
    vec2 d = vec2(cos(float(i) * .785398), sin(float(i) * .785398));
    total += pick(at + d * sigma).a * .6065 + pick(at + d * sigma * 2.).a * .1353; weight += .7418;
  }
  return total / weight;
}
// The clip's own picture coordinates (as displayed, after its flip and turn) folded by a mirror or kaleidoscope.
vec2 shaped(vec2 u){
  if (mirrorMode == 4) {
    vec2 d = (u - .5) * vec2(picAspect, 1.);
    float wedge = 6.2831853 / mirrorSegments;
    float folded = mod(atan(d.y, d.x) + mirrorTurn + 25.1327412, wedge);
    float a = min(folded, wedge - folded) - mirrorTurn;
    return .5 + length(d) * vec2(cos(a) / picAspect, sin(a));
  }
  if (mirrorMode == 1 || mirrorMode == 3) u.x = .5 - abs(u.x - .5);
  if (mirrorMode == 2 || mirrorMode == 3) u.y = .5 - abs(u.y - .5);
  return u;
}
vec2 toSource(vec2 u){
  vec2 q = mix(u, 1. - u, flip);
  return rotation==90 ? vec2(q.y, 1.-q.x) : rotation==180 ? 1.-q : rotation==270 ? vec2(1.-q.y, q.x) : q;
}
vec4 pickAt(vec2 u){ return pick(toSource(shaped(u))); }
// A blur box: the picture under it, blurred or in blocks, inside a soft oval or box. Matches blur_filters in timeline_service.py.
vec4 hidden(){
  vec2 size = vec2(textureSize(backdrop, 0));
  vec2 at = gl_FragCoord.xy / size;
  vec3 rgb = vec3(0.);
  if (hideMode == 1) {
    float total = 0.;
    for (int i = 0; i < 64; i++) {
      float r = sqrt((float(i) + .5) / 64.) * 2.5; float a = float(i) * 2.399963;
      float w = exp(-.5 * r * r); rgb += texture(backdrop, at + vec2(cos(a), sin(a)) * r * hideAmount * vec2(size.y / size.x, 1.)).rgb * w; total += w;
    }
    rgb /= total;
  } else {
    vec2 cell = floor(vec2(at.x, 1. - at.y) * pixelGrid);
    for (int i = 0; i < 4; i++) for (int j = 0; j < 4; j++) { vec2 f = (cell + (vec2(i, j) + .5) / 4.) / pixelGrid; rgb += texture(backdrop, vec2(f.x, 1. - f.y)).rgb; }
    rgb /= 16.;
  }
  vec2 d = uv * 2. - 1.;
  float a = clamp((1. - (hideShape == 0 ? length(d) : max(abs(d.x), abs(d.y)))) / ${BLUR_FEATHER}, 0., 1.) * opacity;
  return vec4(rgb * a, a);
}
void main(){
  if (uv.x < cropBox.x || uv.y < cropBox.y || uv.x >= cropBox.z || uv.y >= cropBox.w) { color = vec4(0.); return; }
  if (fill.a > 0.) { color = vec4(fill.rgb * fill.a, fill.a); return; }
  if (hideMode > 0) { color = hidden(); return; }
  vec2 q = mix(shaped(uv), 1. - shaped(uv), flip);
  vec2 s = rotation==90 ? vec2(q.y, 1.-q.x) : rotation==180 ? 1.-q : rotation==270 ? vec2(1.-q.y, q.x) : q;
  float lensMask = 0.; float lensRim = 0.;
  if (lensMode > 0) {
    float cells = mix(5., 12., lensCount); vec2 grid = vec2(cells, cells * .62);
    vec2 cell = floor(s * grid); vec2 local = fract(s * grid);
    vec2 centre = vec2(.18 + .64 * filmHash(cell + 7.), .18 + .64 * filmHash(cell.yx + 29.));
    vec2 delta = local - centre; delta.x *= viewport.x / viewport.y;
    float radius = mix(.08, .20, filmHash(cell + 53.)) * mix(.72, 1.2, lensCount);
    float distanceToDrop = length(delta); float edge = mix(.015, .08, lensSoftness);
    lensMask = 1. - smoothstep(radius - edge, radius + edge, distanceToDrop);
    lensRim = smoothstep(radius - edge * 2., radius, distanceToDrop) * (1. - smoothstep(radius, radius + edge, distanceToDrop));
    if (lensMode == 2 && lensMask > 0.) s += normalize(delta + vec2(.0001)) * lensRefraction * lensAmount * .018 * (1. - distanceToDrop / radius);
    else if (lensMode == 1 && lensMask > 0.) s += delta * lensRefraction * lensAmount * .004;
  }
  if (oldFilm > 0. && oldWeave > 0.) {
    float beat = floor(oldSeed * .5);
    s += (vec2(filmHash(vec2(beat, 3.)), filmHash(vec2(beat, 9.))) - .5) * vec2(.008, .004) * oldWeave * oldFilm;
  }
  if (signalMode > 0 && signalJitter > 0.) {
    float band = floor(s.y * (signalMode == 1 ? 18. : 42.));
    float burst = filmHash(vec2(band, floor(oldSeed / (signalMode == 1 ? 2. : 4.))));
    s.x += (burst - .5) * .055 * signalJitter * signalAmount * step(signalMode == 1 ? .62 : .35, burst);
  }
  float particleHue = 0.;
  if (titleParticle > 0 && titleParticle < 4 && titleParticleProgress < .999) {
    vec2 grid = vec2(150., 90.); vec2 cell = floor(s * grid);
    float rx = filmHash(cell + 13.); float ry = filmHash(cell.yx + 71.);
    float travel = pow(1. - titleParticleProgress, 1.7);
    s += (vec2(rx, ry) - .5) * travel * (titleParticle == 2 ? .20 : .34);
    particleHue = filmHash(cell + 109.);
  }
  vec4 c = titleParticle == 4 && titleParticleProgress < .999 ? dusted(s, dustFrame, titleParticleProgress) : pick(s);
  if (zoomReach > 0.) {
    // The picture averaged with itself scaled up about the centre, in eight even steps.
    vec4 sum = c;
    for (int i = 1; i < 8; i++) { float k = 1. + zoomReach * float(i) / 7.; sum += pickAt(zoomCenter + (uv - zoomCenter) / k); }
    c = sum / 8.;
  }
  if (tiltBlur > 0.) {
    float t = clamp((abs(uv.y - tiltFocus) - .5 * tiltBand) / (.18 + .5 * tiltBand), 0., 1.);
    float m = t * t * (3. - 2. * t);
    if (m > 0.) {
      vec4 sum = c; float total = 1.;
      for (int i = 0; i < 24; i++) {
        float r = sqrt((float(i) + .5) / 24.) * 2.2; float a = float(i) * 2.399963;
        float w = exp(-.5 * r * r); sum += pickAt(uv + vec2(cos(a), sin(a)) * r * tiltSigma) * w; total += w;
      }
      c = mix(c, sum / total, m);
    }
  }
  if (signalMode > 0 && signalSplit > 0.) {
    float split = .012 * signalSplit * signalAmount;
    vec4 left = pick(s - vec2(split, 0.)); vec4 right = pick(s + vec2(split, 0.));
    c.r = right.r; c.b = left.b;
  }
  if (blur > 0.) {
    // A Gaussian-weighted spiral. One pass, and close enough to the export's Gaussian blur for a moving frame.
    float total = 1.; const float tau = 6.2831853;
    for (int i = 0; i < ${BLUR_TAPS}; i++) {
      float r = sqrt((float(i) + .5) / ${BLUR_TAPS}.) * 2.2; float a = float(i) * 2.399963;
      vec2 at = s + vec2(cos(a), sin(a)) * r * blur * blurAspect;
      float w = exp(-.5 * r * r); c += pick(at) * w; total += w;
    }
    c /= total;
  }
  float alpha = c.a; vec3 rgb = alpha > 0. ? c.rgb / alpha : vec3(0.);
  float ownAlpha = alpha;
  if (chokeSigma.x > 0.) alpha *= clamp((blurredAlpha(s, chokeSigma) - ${CHOKE_LOW}) / ${(CHOKE_HIGH - CHOKE_LOW).toFixed(4)}, 0., 1.);
  if (titleParticle > 0 && titleParticleProgress < .999 && titleParticle < 3) {
    vec3 magic = particleHue < .33 ? vec3(.35, .85, 1.) : particleHue < .66 ? vec3(.85, .35, 1.) : vec3(1., .68, .18);
    rgb *= mix(magic, vec3(1.), titleParticleProgress);
    alpha *= smoothstep(particleHue * .72, min(1., particleHue * .72 + .24), titleParticleProgress);
  }
  if (titleParticle == 3 && titleParticleProgress < .999) {
    // Write-on: a soft front sweeping left to right with a slight hand wobble, a warm pen edge behind it.
    // Mirrors write_on_frame in particle_frames.py, same formula and same y-up texture space.
    float wob = .03 * sin(uv.y * 17. + titleParticleProgress * 9.);
    float front = titleParticleProgress * 1.12 + wob;
    float reveal = 1. - smoothstep(front - .10, front, uv.x);
    float band = exp(-pow((uv.x - (front - .05)) / .04, 2.));
    rgb = min(vec3(1.), rgb + vec3(1., .82, .38) * band * .9 * alpha);
    alpha *= reveal;
  }
  rgb = rgb * brightness * tint;
  rgb = pow(max(rgb, 0.), vec3(1. / gamma));
  rgb = rgb * (1. - fade) + fade;
  rgb = (clamp(rgb, 0., 1.) - .5) * contrast + .5;
  float luma = dot(clamp(rgb, 0., 1.), vec3(.2126, .7152, .0722));
  rgb = clamp(mix(vec3(luma), clamp(rgb, 0., 1.), saturation), 0., 1.);
  if (useWheels == 1) rgb = clamp(pow(max(rgb + wheelLift * (1. - rgb), 0.), 1. / wheelGamma) * wheelGain, 0., 1.);
  if (tiltSat > 0.) rgb = clamp(mix(vec3(dot(rgb, vec3(.2126, .7152, .0722))), rgb, 1. + tiltSat), 0., 1.);
  if (splashAmount > 0.) {
    float targetLuma = dot(splashColor, vec3(.2126, .7152, .0722));
    vec2 chroma = vec2((rgb.b - luma) / 1.8556, (rgb.r - luma) / 1.5748);
    vec2 targetChroma = vec2((splashColor.b - targetLuma) / 1.8556, (splashColor.r - targetLuma) / 1.5748);
    float keep = 1. - smoothstep(splashTolerance, splashTolerance + splashSoftness, length(chroma - targetChroma));
    rgb = mix(rgb, vec3(luma), splashAmount * (1. - keep));
  }
  if (dreamyAmount > 0.) {
    vec3 bloom = vec3(0.); float bloomWeight = 0.;
    for (int i = 0; i < 24; i++) {
      float r = sqrt((float(i) + .5) / 24.); float a = float(i) * 2.399963;
      vec2 at = s + vec2(cos(a), sin(a)) * r * mix(.004, .025, dreamySoftness) * blurAspect;
      vec4 sampleColor = pick(at); vec3 sampleRgb = sampleColor.a > 0. ? sampleColor.rgb / sampleColor.a : vec3(0.);
      float highlight = smoothstep(.48, .92, dot(sampleRgb, vec3(.2126, .7152, .0722)));
      float weight = exp(-2. * r * r); bloom += sampleRgb * highlight * weight; bloomWeight += weight;
    }
    bloom /= max(bloomWeight, .001);
    bloom *= vec3(1. + dreamyWarmth * .12, 1. + dreamyWarmth * .035, 1. - dreamyWarmth * .08);
    rgb = clamp(1. - (1. - rgb) * (1. - bloom * dreamyAmount * .72), 0., 1.);
    rgb = mix(rgb, vec3(dot(rgb, vec3(.2126, .7152, .0722))) + rgb * .82, dreamyAmount * dreamySoftness * .08);
  }
  if (toneMode > 0) {
    float t = clamp(dot(rgb, vec3(.2126, .7152, .0722)) + .5 - toneBalance, 0., 1.);
    if (toneMode == 1) rgb = rgb * (1. - toneAmount) + toneAmount * mix(toneShadow, toneHigh, t);
    else rgb = rgb + toneAmount * ((toneShadow - .5) * .55 * (1. - t) * (1. - t) + (toneHigh - .5) * .55 * t * t);
    rgb = clamp(rgb, 0., 1.);
  }
  if (oldFilm > 0.) {
    float flicker = (filmHash(vec2(floor(oldSeed), 17.)) - .5) * .10 * oldFilm;
    vec3 aged = mix(vec3(luma), vec3(luma * 1.08, luma, luma * .82), .42);
    rgb = clamp(mix(rgb, aged, .42 * oldFilm) + flicker, 0., 1.);
    float grainNoise = filmHash(gl_FragCoord.xy + vec2(oldSeed * 19.7, oldSeed * 7.3)) - .5;
    rgb = clamp(rgb + grainNoise * .24 * oldGrain * oldFilm, 0., 1.);
    float scratchCell = floor(gl_FragCoord.x / 3.);
    float scratchLife = filmHash(vec2(scratchCell, floor(oldSeed / 3.)));
    float scratch = step(1. - oldScratches * .035, scratchLife) * (.35 + .65 * filmHash(vec2(scratchCell, floor(gl_FragCoord.y / 19.))));
    rgb = clamp(rgb + vec3(scratch * .48 * oldFilm), 0., 1.);
    vec2 dustCell = floor(gl_FragCoord.xy / 28.);
    vec2 dustAt = fract(gl_FragCoord.xy / 28.) - vec2(filmHash(dustCell + oldSeed), filmHash(dustCell.yx + oldSeed + 31.));
    float dust = step(length(dustAt), .055 + .08 * oldDust) * step(1. - oldDust * .28, filmHash(dustCell + floor(oldSeed / 2.)));
    rgb *= 1. - dust * .65 * oldFilm;
  }
  if (signalMode > 0) {
    float line = sin(gl_FragCoord.y * (signalMode == 2 ? 3.14159265 : 1.5707963));
    rgb *= 1. - signalScanlines * signalAmount * (signalMode == 2 ? .16 : .08) * (.5 + .5 * line);
    float snow = filmHash(gl_FragCoord.xy + vec2(oldSeed * 37., oldSeed * 11.)) - .5;
    rgb = clamp(rgb + snow * signalNoise * signalAmount * (signalMode == 2 ? .28 : .16), 0., 1.);
    if (signalMode == 2) rgb = mix(rgb, vec3(dot(rgb, vec3(.299, .587, .114))), .08 * signalAmount);
  }
  if (lensMode == 1) rgb *= 1. - lensMask * lensAmount * .34;
  if (lensMode == 2) {
    rgb = mix(rgb, rgb * vec3(.86, .94, 1.06), lensMask * lensAmount * .24);
    rgb = clamp(rgb + lensRim * lensAmount * .32, 0., 1.);
  }
  rgb = clamp(rgb * matchGain, 0., 1.);
  if (wrapAmount > 0.) {
    float band = clamp(ownAlpha * (1. - blurredAlpha(s, wrapSigma)) * wrapAmount * ${WRAP_GAIN.toFixed(2)}, 0., 1.);
    vec2 size = vec2(textureSize(backdrop, 0)); vec3 light = texture(backdrop, gl_FragCoord.xy / size).rgb; float weight = 1.;
    for (int i = 0; i < 12; i++) {
      vec2 d = vec2(cos(float(i) * .5236), sin(float(i) * .5236)) * wrapBlur;
      light += texture(backdrop, (gl_FragCoord.xy + d) / size).rgb * .6065 + texture(backdrop, (gl_FragCoord.xy + d * 2.) / size).rgb * .1353; weight += .7418;
    }
    rgb = mix(rgb, light / weight, band);
  }
  float a = alpha * opacity;
  // A drawn shape keeps only part of the frame. The picture has the frame's top at its first row.
  if (useShape == 1) a *= texture(shapeTex, vec2(gl_FragCoord.x / viewport.x, 1. - gl_FragCoord.y / viewport.y)).a;
  if (blendMode > 0) {
    vec3 b = texture(backdrop, gl_FragCoord.xy / vec2(textureSize(backdrop, 0))).rgb;
    if (blendMode == 1) rgb = b * rgb;
    else if (blendMode == 2) rgb = 1. - (1. - b) * (1. - rgb);
    else if (blendMode == 3) rgb = mix(2. * b * rgb, 1. - 2. * (1. - b) * (1. - rgb), step(.5, b));
    else if (blendMode == 6) rgb = min(vec3(1.), b + rgb);
    else if (blendMode == 4) rgb = min(b, rgb);
    else rgb = max(b, rgb);
  }
  if (crossMode > 0) {
    // A circle transition: this clip's share of the pixel, as xfade mixes them (circleWeight in animation.ts).
    float m = smoothstep(0., 1., length(gl_FragCoord.xy - viewport / 2.) / length(viewport / 2.) + crossShift);
    a *= crossFlip == 1 ? 1. - m : m;
  }
  color = vec4(rgb * a, a);
}`;

/** Draws the timeline to a canvas and keeps video in step with one clock. Lives outside React. */
export class PlaybackEngine {
  readonly mixer = new AudioMixer();
  private soundUrl: (sound: Sound) => string | undefined = () => undefined;
  /** The cleaned sound of a video, once it is ready. */
  cleanVoice: (mediaId: number) => string | undefined = () => undefined;
  /** The picture of a clip's drawn shape, once it is ready. */
  shapeUrl: (mask: ShapeMask) => string | undefined = () => undefined;
  private textUrl: (text: TextItem, lit?: number | null, graphicFrame?: number | null) => string | undefined = () => undefined;
  private captionUrl: (layer: CaptionLayer, caption: Caption, lit: number | null) => string | undefined = () => undefined;
  private stopAt = Infinity;
  private loopFrom: number | null = null;
  private gl: WebGL2RenderingContext;
  private backdrop!: WebGLTexture;
  private poseShift = 0;  // Seconds: while motion blur samples the shutter, where in it the pose is taken.
  private shutterProgram!: WebGLProgram;
  private shutterUniforms: Record<string, WebGLUniformLocation | null> = {};
  private shutterBuffer: { frame: WebGLFramebuffer; texture: WebGLTexture; width: number; height: number } | null = null;
  private struggles: number[] = [];
  private warned = false;
  private lastTick = 0;
  onStruggling: () => void = () => {};
  private unkeyedClip: string | null = null;
  private uniforms: Record<string, WebGLUniformLocation | null> = {};
  private main!: WebGLProgram;
  private finishing!: WebGLProgram;
  private finishUniforms: Record<string, WebGLUniformLocation | null> = {};
  private lutTexture: WebGLTexture | null = null;
  private lutId: string | null = null;
  private layers = new Map<string, LayerSlots>();
  private images = new Map<string, { texture: WebGLTexture; ready: boolean; box?: Box | null; measuring?: boolean }>();
  private titleProgram!: WebGLProgram;
  private movingProgram!: WebGLProgram;
  private movingUniforms: Record<string, WebGLUniformLocation | null> = {};
  private movingTextures: WebGLTexture[] = [];
  private shatterProgram!: WebGLProgram;
  private shatterUniforms: Record<string, WebGLUniformLocation | null> = {};
  private shatterTables: { shards: WebGLTexture; poses: WebGLTexture; of: Mesh | null } | null = null;
  private titleUniforms: Record<string, WebGLUniformLocation | null> = {};
  private light: LightWriter;
  private magic: TitleMagic;
  private portals: Partial<Record<TransitionKind, PortalDrawer>> = {};
  private timeline: Timeline | null = null;
  private sources: (mediaId: number, clip?: Clip) => PlaybackSource | undefined = () => undefined;
  private time = 0;
  private rate = 1;
  private clockStart = 0;
  private clockBase = 0;
  private frame = 0;
  private drawQueued = false;
  playing = false;
  onTime: (t: number) => void = () => {};
  onPlayingChange: (playing: boolean) => void = () => {};

  constructor(private canvas: HTMLCanvasElement) {
    const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, preserveDrawingBuffer: true });
    if (!gl) throw new Error('This browser cannot show the preview. Try the latest Chrome.');
    this.gl = gl;
    this.light = new LightWriter(gl, () => this.requestDraw());
    this.magic = new TitleMagic(gl, () => this.requestDraw());
    const shader = (type: number, source: string) => { const s = gl.createShader(type)!; gl.shaderSource(s, source); gl.compileShader(s); return s; };
    const program = gl.createProgram()!;
    gl.attachShader(program, shader(gl.VERTEX_SHADER, VERTEX));
    gl.attachShader(program, shader(gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(program);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
    const position = gl.getAttribLocation(program, 'p');
    gl.enableVertexAttribArray(position);
    gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
    for (const name of ['crossMode', 'crossFlip', 'crossShift', 'box', 'opacity', 'brightness', 'contrast', 'saturation', 'gamma', 'fade', 'rotation', 'flip', 'tint', 'blur', 'blurAspect', 'turn', 'frame', 'blendMode', 'backdrop', 'keyType', 'keyColor', 'keySimilarity', 'keySoftness', 'keySpill', 'hideMode', 'hideShape', 'hideAmount', 'pixelGrid', 'fill', 'useShape', 'shapeTex', 'viewport', 'oldFilm', 'oldGrain', 'oldScratches', 'oldDust', 'oldWeave', 'oldSeed', 'signalMode', 'signalAmount', 'signalSplit', 'signalJitter', 'signalScanlines', 'signalNoise', 'lensMode', 'lensAmount', 'lensCount', 'lensRefraction', 'lensSoftness', 'splashAmount', 'splashTolerance', 'splashSoftness', 'splashColor', 'dreamyAmount', 'dreamySoftness', 'dreamyWarmth', 'titleParticle', 'titleParticleProgress', 'dustFrame', 'mirrorMode', 'mirrorSegments', 'mirrorTurn', 'picAspect', 'zoomReach', 'zoomCenter', 'tiltBlur', 'tiltFocus', 'tiltBand', 'tiltSat', 'tiltSigma', 'toneMode', 'toneBalance', 'toneAmount', 'toneShadow', 'toneHigh', 'useWheels', 'wheelLift', 'wheelGamma', 'wheelGain', 'chokeSigma', 'wrapSigma', 'wrapAmount', 'wrapBlur', 'matchGain', 'cropBox']) this.uniforms[name] = gl.getUniformLocation(program, name);
    this.main = program;
    const finishing = gl.createProgram()!;
    gl.attachShader(finishing, shader(gl.VERTEX_SHADER, FINISH_VERTEX));
    gl.attachShader(finishing, shader(gl.FRAGMENT_SHADER, FINISH_FRAGMENT));
    gl.bindAttribLocation(finishing, position, 'p');
    gl.linkProgram(finishing);
    this.finishing = finishing;
    for (const name of ['backdrop', 'viewport', 'lutTex', 'useLut', 'lutAmount', 'grade', 'glow', 'vignette', 'grain', 'bars', 'barColour', 'seed']) this.finishUniforms[name] = gl.getUniformLocation(finishing, name);
    const titles = gl.createProgram()!;
    gl.attachShader(titles, shader(gl.VERTEX_SHADER, FINISH_VERTEX));
    gl.attachShader(titles, shader(gl.FRAGMENT_SHADER, TITLE_FRAGMENT));
    gl.bindAttribLocation(titles, position, 'p');
    gl.linkProgram(titles);
    this.titleProgram = titles;
    for (const name of ['tex', 'toPicture', 'frame', 'viewport', 'bounds', 'opacity', 'shade', 'letters', 'wipe', 'copies', 'lineColour', 'labels', 'letterCount', 'letterA', 'letterB', 'streak', 'material', 'matte', 'glint', 'surfaceReveal']) this.titleUniforms[name] = gl.getUniformLocation(titles, name);
    const moving = gl.createProgram()!;
    gl.attachShader(moving, shader(gl.VERTEX_SHADER, FINISH_VERTEX));
    gl.attachShader(moving, shader(gl.FRAGMENT_SHADER, TRANSITION_FRAGMENT));
    gl.bindAttribLocation(moving, position, 'p');
    gl.linkProgram(moving);
    this.movingProgram = moving;
    for (const name of ['a0', 'a1', 'b0', 'b1', 'under', 'frame', 'viewport', 'kind', 'q', 'cardA', 'cardB', 'splitRect', 'splitMove', 'splitShadow', 'screenA', 'screenB', 'screenMoves']) this.movingUniforms[name] = gl.getUniformLocation(moving, name);
    const breaking = gl.createProgram()!;
    gl.attachShader(breaking, shader(gl.VERTEX_SHADER, SHATTER_VERTEX));
    gl.attachShader(breaking, shader(gl.FRAGMENT_SHADER, SHATTER_FRAGMENT));
    gl.linkProgram(breaking);
    this.shatterProgram = breaking;
    for (const name of ['shards', 'poses', 'frame', 'box', 'turn', 'tex', 'onWhite', 'hit', 'cracked', 'opacity', 'title']) this.shatterUniforms[name] = gl.getUniformLocation(breaking, name);
    const shutter = gl.createProgram()!;
    gl.attachShader(shutter, shader(gl.VERTEX_SHADER, FINISH_VERTEX));
    gl.attachShader(shutter, shader(gl.FRAGMENT_SHADER, SHUTTER_FRAGMENT));
    gl.bindAttribLocation(shutter, position, 'p');
    gl.linkProgram(shutter);
    this.shutterProgram = shutter;
    for (const name of ['tex', 'viewport']) this.shutterUniforms[name] = gl.getUniformLocation(shutter, name);
    this.backdrop = this.newTexture();
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  private newTexture(): WebGLTexture {
    const { gl } = this;
    const texture = gl.createTexture()!;
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return texture;
  }

  private newSlot(): Slot {
    const video = document.createElement('video');
    video.playsInline = true;
    video.preload = 'auto';
    const slot: Slot = { video, texture: this.newTexture(), clipId: null, url: null, fresh: false };
    const watch = () => { slot.fresh = true; this.requestDraw(); video.requestVideoFrameCallback(watch); };
    video.requestVideoFrameCallback(watch);
    video.addEventListener('loadeddata', () => { slot.fresh = true; this.requestDraw(); });
    video.addEventListener('seeked', () => { slot.fresh = true; this.requestDraw(); });
    return slot;
  }

  private slotsFor(layer: VideoLayer): LayerSlots {
    let entry = this.layers.get(layer.id);
    if (!entry) { entry = { slots: [this.newSlot(), this.newSlot()] }; this.layers.set(layer.id, entry); }
    return entry;
  }

  setTimeline(timeline: Timeline, sources: (mediaId: number, clip?: Clip) => PlaybackSource | undefined, soundUrl: (sound: Sound) => string | undefined, textUrl: (text: TextItem, lit?: number | null, graphicFrame?: number | null) => string | undefined = () => undefined, captionUrl: (layer: CaptionLayer, caption: Caption, lit: number | null) => string | undefined = () => undefined) {
    this.timeline = timeline;
    this.light.prepare(timeline);
    this.magic.prepare(timeline);
    if ((timeline.lut ?? null) !== this.lutId) this.loadLut(timeline.lut ?? null);
    this.textUrl = textUrl;
    this.captionUrl = captionUrl;
    this.sources = sources;
    this.soundUrl = soundUrl;
    const { width, height } = timeline.format;
    const shrink = Math.min(1, MAX_BUFFER_SIDE / Math.max(width, height));
    this.canvas.width = Math.round(width * shrink);
    this.canvas.height = Math.round(height * shrink);
    this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    if (this.time > duration(timeline)) this.time = duration(timeline);
    this.syncSlots();
    this.requestDraw();
  }

  private loadLut(id: string | null) {
    this.lutId = id; this.lutTexture = null;
    if (!id) { this.requestDraw(); return; }
    const image = new Image();
    image.onload = () => {
      if (this.lutId !== id) return;
      const { gl } = this; const texture = gl.createTexture()!;
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      // Unflipped: the atlas's top row is green 0, as lookup() reads it. Its numbers are the LUT's own, so no colour management.
      gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
      gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.BROWSER_DEFAULT_WEBGL);
      this.lutTexture = texture; gl.activeTexture(gl.TEXTURE0); this.requestDraw();
    };
    image.src = lutAtlasUrl(id);
  }

  get currentTime() { return this.time; }

  private videoLayers(): VideoLayer[] {
    return (this.timeline?.layers ?? []).filter((layer): layer is VideoLayer => layer.kind === 'video' && !layer.hidden);
  }

  private clipFor(layer: VideoLayer, t: number): { clip?: Clip; next?: Clip } {
    const clips = layer.items.filter((clip) => clip.enabled !== false).sort((a, b) => a.start - b.start);
    const index = clips.findIndex((clip) => t >= clip.start && t < clip.start + clipLength(clip));
    if (index >= 0) return { clip: clips[index], next: clips[index + 1] };
    const last = clips[clips.length - 1];
    if (last && t >= duration(this.timeline!) && last.start + clipLength(last) >= t - 0.001) return { clip: last };
    return { next: clips.find((clip) => clip.start > t) };
  }

  private sorted(layer: VideoLayer) { return layer.items.filter((clip) => clip.enabled !== false).sort((a, b) => a.start - b.start); }

  private crossing(layer: VideoLayer, t: number): Crossing | null {
    const clips = this.sorted(layer);
    for (let index = 1; index < clips.length; index += 1) {
      const half = transitionHalf(clips[index - 1], clips[index], this.timeline!.format.fps) / this.timeline!.format.fps;
      if (half && t >= clips[index].start - half && t < clips[index].start + half) return { before: clips[index - 1], after: clips[index], p: (t - clips[index].start + half) / (2 * half) };
    }
    return null;
  }

  private sourceTime(clip: Clip, t: number, inside = true) {
    if (clip.freeze != null) return clip.freeze;
    const local = t - clip.start;
    const at = inside ? Math.max(0, Math.min(local, clipLength(clip) - 0.001)) : local;
    const into = clip.ramp ? rampShare(clip.ramp, at / clipLength(clip)) * (clip.out - clip.in) : at * clip.speed;
    const source = this.sources(clip.media_id, clip);
    // The reversed copy runs from the source's end, so in..out is the mirrored stretch of it.
    if (source?.reversed) return Math.max(0, (source.duration ?? clip.out) - clip.out + into);
    return Math.max(0, clip.in + into);
  }

  /** How fast the source plays at `t`: the clip's speed, shaped by its ramp. */
  private rateAt(clip: Clip, t: number) {
    return clip.speed * (clip.ramp ? rampSpeed(clip.ramp, Math.min(1, Math.max(0, (t - clip.start) / clipLength(clip)))) : 1);
  }

  private load(slot: Slot, clip: Clip, url: string, at: number) {
    if (slot.url !== url) { slot.url = url; slot.video.src = url; }
    // A quarter frame in, as the export reads, so a time right on a frame's edge can't show the frame before.
    const target = at + SEEK_NUDGE_SECONDS;
    if (slot.clipId !== clip.id || Math.abs(slot.video.currentTime - target) > 0.04) slot.video.currentTime = target;
    slot.clipId = clip.id;
  }

  private syncSlots() {
    const t = this.time;
    for (const layer of this.videoLayers()) {
      const { slots } = this.slotsFor(layer);
      const { clip, next } = this.clipFor(layer, t);
      const crossing = this.crossing(layer, t);
      const wanted = crossing ? [crossing.before, crossing.after] : clip ? [clip] : [];
      const used: Slot[] = [];
      for (const item of wanted) {
        const source = this.sources(item.media_id, item);
        if (source?.kind === 'image') this.imageTexture(source.url);
        if (source?.kind !== 'video') continue;
        const slot = slots.find((entry) => entry.clipId === item.id) ?? slots.find((entry) => !used.includes(entry) && !wanted.some((other) => other.id === entry.clipId) && entry.clipId !== next?.id) ?? slots.find((entry) => !used.includes(entry))!;
        used.push(slot);
        const at = this.sourceTime(item, t, !crossing);
        if (slot.clipId !== item.id || !this.playing) this.load(slot, item, source.url, at);
        slot.video.muted = false;
        // A clip with Clean voice is heard from its cleaned copy, played by the mixer, so the video itself stays silent.
        const cleaned = Boolean(item.clean_voice && this.cleanVoice(item.media_id));
        if (this.playing) this.mixer.setVideoGain(slot.video, item === clip && !cleaned ? this.mixer.clipGain(item, t, Boolean(layer.muted)) : 0, item.audio_presets);
        // While playing, keepInStep owns the rate. Setting it here too would undo each nudge.
        if (slot.video.paused) slot.video.playbackRate = Math.min(16, Math.max(0.0625, this.rateAt(item, t) * this.rate));
        const finished = slot.video.duration > 0 && at >= slot.video.duration - 0.05;
        const still = item.freeze != null;
        if (this.playing && slot.video.paused && !finished && !still) void slot.video.play().catch(() => {});
        if ((!this.playing || still) && !slot.video.paused) slot.video.pause();
        if (still && this.playing && Math.abs(slot.video.currentTime - at) > 0.02) slot.video.currentTime = at;
      }
      const spare = slots.find((entry) => !used.includes(entry));
      if (spare && !spare.video.paused) spare.video.pause();
      const nextSource = next && this.sources(next.media_id, next);
      if (spare && next && nextSource?.kind === 'video' && spare.clipId !== next.id) {
        spare.video.muted = true;
        const half = clip ? transitionHalf(clip, next, this.timeline!.format.fps) / this.timeline!.format.fps : 0;
        this.load(spare, next, nextSource.url, Math.max(0, this.sourceTime(next, next.start - half, false)));
      }
    }
  }

  private imageTexture(url: string, measureTitle = false) {
    let entry = this.images.get(url);
    if (!entry) {
      entry = { texture: this.newTexture(), ready: false };
      this.images.set(url, entry);
      const image = new Image();
      image.onload = () => {
        const cached = this.images.get(url)!;
        this.gl.bindTexture(this.gl.TEXTURE_2D, cached.texture);
        this.gl.texImage2D(this.gl.TEXTURE_2D, 0, this.gl.RGBA, this.gl.RGBA, this.gl.UNSIGNED_BYTE, image);
        // Text images are fetched as blob: URLs, so their URL cannot identify their origin. The caller explicitly
        // requests measurement; without this box the 3D path used by cinematic reveals has nothing to draw.
        if (measureTitle) cached.box = pictureBox(image);
        cached.ready = true;
        this.requestDraw();
      };
      image.src = url;
    } else if (measureTitle && entry.ready && entry.box === undefined && !entry.measuring) {
      // A title may first be shown flat and only become 3D after the user picks a cinematic reveal. Its texture is
      // already cached then, so measure the cached title on demand instead of waiting for an image reload that never occurs.
      entry.measuring = true;
      const image = new Image();
      image.onload = () => {
        const cached = this.images.get(url);
        if (!cached) return;
        cached.box = pictureBox(image);
        cached.measuring = false;
        this.requestDraw();
      };
      image.onerror = () => { const cached = this.images.get(url); if (cached) cached.measuring = false; };
      image.src = url;
    }
    return entry;
  }

  private requestDraw() {
    if (this.playing || this.drawQueued) return;
    this.drawQueued = true;
    requestAnimationFrame(() => { this.drawQueued = false; this.draw(); });
  }

  private bindClip(layer: VideoLayer, clip: Clip, source: PlaybackSource): boolean {
    const { gl } = this;
    if (source.kind === 'video') {
      const slot = this.slotsFor(layer).slots.find((entry) => entry.clipId === clip.id);
      if (!slot || slot.video.readyState < 2) return false;
      gl.bindTexture(gl.TEXTURE_2D, slot.texture);
      if (slot.fresh) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, slot.video); slot.fresh = false; }
      return true;
    }
    const image = this.imageTexture(source.url);
    if (!image.ready) return false;
    gl.bindTexture(gl.TEXTURE_2D, image.texture);
    return true;
  }

  private drawClip(layer: VideoLayer, clip: Clip, { look = REST, opacity = 1, scale: zoom = 1, sideways = false, bound }: Pose) {
    const { gl, uniforms } = this;
    gl.uniform1i(uniforms.titleParticle, 0);
    const { format } = this.timeline!;
    const source = bound ? undefined : this.sources(clip.media_id, clip);
    // A foreground copy used by "Behind people" must never fall back to the opaque original while its transparent
    // person copy is being made: that would cover both the title and the main video and look like the title vanished.
    if (source?.pendingCutout && layer !== this.videoLayers()[0]) return;
    if (bound) gl.bindTexture(gl.TEXTURE_2D, bound);
    else if (!source || !this.bindClip(layer, clip, source)) return;
    const local = this.time - clip.start;
    const at = local + this.poseShift;  // Motion blur samples the pose across the shutter; the rest stays at this frame.
    const frame = look.scale * zoom;
    const moved = look.scale !== 1 || look.dx !== 0 || look.dy !== 0;
    const pulse = clip.beat_pulse;
    const interval = pulse ? 60 / pulse.bpm : 1;
    const phase = pulse && at >= pulse.offset ? (at - pulse.offset) % interval : 1;
    const beatZoom = pulse ? 1 + pulse.size * pulse.strength * Math.max(0, 1 - phase / 0.18) : 1;
    const scale = valueAt(clip.transform, 'scale', at) * frame * beatZoom;
    const fitted = source ? fittedSize(source, clip.adjust.rotation, format, clip.stretch ?? 1) : { width: format.width, height: format.height };
    const [red, green, blue, contrast, saturation] = LOOKS[clip.look ?? 'none'];
    const height = fitted.height * scale;
    // The clip is cropped to the frame, and that whole frame moves, as in the export.
    const centerX = 0.5 + look.dx; const centerY = 0.5 + look.dy;
    // A before / after divider shows this clip only to its right, stepped exactly as the export cuts it.
    const divider = dividerFor(this.timeline!, clip.id);
    const split = divider ? splitAt(divider.graphic!, this.time - divider.start, format.fps) : null;
    if (moved || split != null) {
      const { width: w, height: h } = this.canvas;
      gl.enable(gl.SCISSOR_TEST);
      const left = Math.max(0, (centerX - frame / 2) * w, split == null ? 0 : Math.round(split * w)); const right = Math.min(w, (centerX + frame / 2) * w);
      const top = Math.max(0, (centerY - frame / 2) * h); const bottom = Math.min(h, (centerY + frame / 2) * h);
      gl.scissor(Math.round(left), Math.round(h - bottom), Math.max(0, Math.round(right - left)), Math.max(0, Math.round(bottom - top)));
    }
    gl.uniform4f(uniforms.box, centerX + (valueAt(clip.transform, 'x', at) - 0.5) * frame, centerY + (valueAt(clip.transform, 'y', at) - 0.5) * frame, (fitted.width * scale) / format.width, height / format.height);
    gl.uniform1f(uniforms.turn, (valueAt(clip.transform, 'rotation', at) * Math.PI) / 180);
    const key = clip.id === this.unkeyedClip ? null : clip.chroma;
    gl.uniform1i(uniforms.keyType, key ? keyKind(key.color) : 0);
    if (key) {
      gl.uniform2f(uniforms.keyColor, ...keyChroma(key.color));
      gl.uniform1f(uniforms.keySimilarity, key.similarity);
      gl.uniform1f(uniforms.keySoftness, key.softness);
      gl.uniform1f(uniforms.keySpill, key.spill);
    }
    gl.uniform2f(uniforms.frame, format.width, format.height);
    gl.uniform2f(uniforms.viewport, this.canvas.width, this.canvas.height);
    const composite = clip.composite; const clipWidth = (fitted.width * scale) || 1;
    const chokeFrame = composite?.choke ? Math.max(.3, CHOKE_REACH * composite.choke * format.height) : 0;
    gl.uniform2f(uniforms.chokeSigma, chokeFrame / clipWidth, chokeFrame / (height || 1));
    const wrapFrame = WRAP_EDGE * format.height;
    gl.uniform2f(uniforms.wrapSigma, wrapFrame / clipWidth, wrapFrame / (height || 1));
    gl.uniform1f(uniforms.wrapAmount, composite?.wrap ?? 0);
    gl.uniform1f(uniforms.wrapBlur, WRAP_BLUR * this.canvas.height);
    gl.uniform3f(uniforms.matchGain, ...matchGain(composite));
    gl.uniform1f(uniforms.opacity, Math.max(0, Math.min(1, valueAt(clip.transform, 'opacity', local))) * look.opacity * opacity);
    gl.uniform1f(uniforms.brightness, clip.adjust.brightness);
    gl.uniform1f(uniforms.contrast, clip.adjust.contrast * contrast);
    gl.uniform1f(uniforms.saturation, clip.adjust.saturation * saturation);
    gl.uniform1f(uniforms.gamma, clip.adjust.gamma);
    gl.uniform1f(uniforms.fade, clip.adjust.fade);
    const old = clip.old_film;
    gl.uniform1f(uniforms.oldFilm, old?.intensity ?? 0);
    gl.uniform1f(uniforms.oldGrain, old?.grain ?? 0);
    gl.uniform1f(uniforms.oldScratches, old?.scratches ?? 0);
    gl.uniform1f(uniforms.oldDust, old?.dust ?? 0);
    gl.uniform1f(uniforms.oldWeave, old?.weave ?? 0);
    gl.uniform1f(uniforms.oldSeed, Math.floor(this.time * format.fps) % 997);
    const signal = clip.signal_damage;
    gl.uniform1i(uniforms.signalMode, signal ? (signal.mode === 'glitch' ? 1 : 2) : 0);
    gl.uniform1f(uniforms.signalAmount, signal?.intensity ?? 0);
    gl.uniform1f(uniforms.signalSplit, signal?.rgb_split ?? 0);
    gl.uniform1f(uniforms.signalJitter, signal?.jitter ?? 0);
    gl.uniform1f(uniforms.signalScanlines, signal?.scanlines ?? 0);
    gl.uniform1f(uniforms.signalNoise, signal?.noise ?? 0);
    const lens = clip.lens_surface;
    gl.uniform1i(uniforms.lensMode, lens ? (lens.mode === 'dirt' ? 1 : 2) : 0);
    gl.uniform1f(uniforms.lensAmount, lens?.intensity ?? 0);
    gl.uniform1f(uniforms.lensCount, lens?.amount ?? 0);
    gl.uniform1f(uniforms.lensRefraction, lens?.refraction ?? 0);
    gl.uniform1f(uniforms.lensSoftness, lens?.softness ?? 0);
    const splash = clip.colour_splash;
    const splashRgb = splash ? [1, 3, 5].map((at) => parseInt(splash.color.slice(at, at + 2), 16) / 255) : [0, 0, 0];
    gl.uniform1f(uniforms.splashAmount, splash?.intensity ?? 0);
    gl.uniform1f(uniforms.splashTolerance, splash?.tolerance ?? 0);
    gl.uniform1f(uniforms.splashSoftness, splash?.softness ?? 0.001);
    gl.uniform3f(uniforms.splashColor, splashRgb[0], splashRgb[1], splashRgb[2]);
    const wheels = wheelVectors(clip.wheels);
    gl.uniform1i(uniforms.useWheels, wheels ? 1 : 0);
    if (wheels) { gl.uniform3f(uniforms.wheelLift, ...wheels.lift); gl.uniform3f(uniforms.wheelGamma, ...wheels.gamma); gl.uniform3f(uniforms.wheelGain, ...wheels.gain); }
    const dreamy = clip.dreamy_glow;
    gl.uniform1f(uniforms.dreamyAmount, dreamy?.intensity ?? 0);
    gl.uniform1f(uniforms.dreamySoftness, dreamy?.softness ?? 0);
    gl.uniform1f(uniforms.dreamyWarmth, dreamy?.warmth ?? 0);
    const hex = (colour: string) => [1, 3, 5].map((at) => parseInt(colour.slice(at, at + 2), 16) / 255) as [number, number, number];
    const mirror = clip.mirror;
    gl.uniform1i(uniforms.mirrorMode, mirror ? { left: 1, top: 2, quad: 3, kaleido: 4 }[mirror.mode] : 0);
    gl.uniform1f(uniforms.mirrorSegments, mirror?.segments ?? 6);
    gl.uniform1f(uniforms.mirrorTurn, ((mirror?.angle ?? 0) * Math.PI) / 180);
    gl.uniform1f(uniforms.picAspect, fitted.width / fitted.height);
    const zoomBlur = clip.zoom_blur;
    gl.uniform1f(uniforms.zoomReach, zoomBlur ? 0.22 * zoomBlur.intensity : 0);
    gl.uniform2f(uniforms.zoomCenter, zoomBlur?.center_x ?? 0.5, zoomBlur?.center_y ?? 0.5);
    const tilt = clip.tilt_shift;
    // The export blurs by TILT_SIGMA of the frame's short side; here that is a share of the picture across and down.
    const sigma = 0.012 * (tilt?.blur ?? 0) * Math.min(format.width, format.height);
    gl.uniform1f(uniforms.tiltBlur, tilt && tilt.blur > 0 ? 1 : 0);
    gl.uniform2f(uniforms.tiltSigma, sigma / fitted.width, sigma / fitted.height);
    gl.uniform1f(uniforms.tiltFocus, tilt?.focus_y ?? 0.5);
    gl.uniform1f(uniforms.tiltBand, tilt?.band ?? 0.2);
    gl.uniform1f(uniforms.tiltSat, tilt ? 0.6 * tilt.saturation : 0);
    const tone = clip.tone_grade;
    gl.uniform1i(uniforms.toneMode, tone ? (tone.mode === 'duotone' ? 1 : 2) : 0);
    gl.uniform1f(uniforms.toneBalance, tone?.balance ?? 0.5);
    gl.uniform1f(uniforms.toneAmount, tone?.intensity ?? 0);
    gl.uniform3f(uniforms.toneShadow, ...hex(tone?.shadow ?? '#000000'));
    gl.uniform3f(uniforms.toneHigh, ...hex(tone?.highlight ?? '#ffffff'));
    gl.uniform3f(uniforms.tint, red * clip.adjust.temperature, green * clip.adjust.tint, blue * (2 - clip.adjust.temperature));
    gl.uniform1f(uniforms.blur, Math.max(look.blur, valueAt(clip.transform, 'blur', local)) * (format.height / height));  // An entrance's blur or the clip's own soft focus (a camera's depth blur), as the export.
    gl.uniform2f(uniforms.blurAspect, height / (fitted.width * scale), sideways ? 0 : 1);
    gl.uniform1i(uniforms.rotation, clip.adjust.rotation);
    gl.uniform2f(uniforms.flip, clip.adjust.flip_horizontal ? 1 : 0, clip.adjust.flip_vertical ? 1 : 0);
    const crop = clip.crop; gl.uniform4f(uniforms.cropBox, crop?.x0 ?? 0, crop?.y0 ?? 0, crop?.x1 ?? 1, crop?.y1 ?? 1);
    const shapeUrl = clip.shape_mask && this.shapeUrl(clip.shape_mask);
    const shape = shapeUrl ? this.imageTexture(shapeUrl) : null;
    // Until its shape picture arrives, a shaped clip draws nothing rather than the whole frame.
    if (clip.shape_mask && !shape?.ready) { gl.uniform1f(uniforms.oldFilm, 0); gl.uniform1i(uniforms.signalMode, 0); gl.uniform1i(uniforms.lensMode, 0); gl.uniform1f(uniforms.splashAmount, 0); gl.uniform1f(uniforms.dreamyAmount, 0); gl.uniform1i(uniforms.useWheels, 0); this.clearShaping(); if (moved || split != null) gl.disable(gl.SCISSOR_TEST); return; }
    if (shape) {
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, shape.texture); gl.activeTexture(gl.TEXTURE0);
      gl.uniform1i(uniforms.shapeTex, 2); gl.uniform2f(uniforms.viewport, this.canvas.width, this.canvas.height);
    }
    gl.uniform1i(uniforms.useShape, shape ? 1 : 0);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.uniform1f(uniforms.oldFilm, 0);
    gl.uniform1i(uniforms.signalMode, 0);
    gl.uniform1i(uniforms.lensMode, 0);
    gl.uniform1f(uniforms.splashAmount, 0);
    gl.uniform1f(uniforms.dreamyAmount, 0);
    gl.uniform1i(uniforms.useWheels, 0);
    this.clearShaping();
    gl.uniform1i(uniforms.useShape, 0);
    if (moved || split != null) gl.disable(gl.SCISSOR_TEST);
  }

  /** Mirror, zoom blur, tilt-shift and tone grade off again, so the next thing drawn with this program is plain. */
  private clearShaping() {
    const { gl } = this; const uniforms = this.uniforms;
    gl.uniform1i(uniforms.mirrorMode, 0); gl.uniform1f(uniforms.zoomReach, 0); gl.uniform1f(uniforms.tiltBlur, 0); gl.uniform1f(uniforms.tiltSat, 0); gl.uniform1i(uniforms.toneMode, 0);
  }

  /** The shards of a picture `q` of the way through breaking: a title's own texture, or a clip kept on black and on white. */
  private drawShards(made: Mesh, q: number, picture: { unit: number; onWhite?: number }, place: { box: [number, number, number, number]; turn: number; opacity: number }) {
    const { gl } = this; const u = this.shatterUniforms;
    gl.activeTexture(gl.TEXTURE8);  // Before the tables are made: making one binds it, and unit 0 holds the words' picture.
    if (!this.shatterTables) {
      const [shards, poses] = [this.newTexture(), this.newTexture()];
      for (const texture of [shards, poses]) {
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      }
      this.shatterTables = { shards, poses, of: null };
    }
    const kept = this.shatterTables, rows = poses(made, q), count = rows.length / POSE;
    gl.bindTexture(gl.TEXTURE_2D, kept.shards);
    if (kept.of !== made) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, SHARD / 4, made.shards.length, 0, gl.RGBA, gl.FLOAT, table(made)); kept.of = made; }
    gl.activeTexture(gl.TEXTURE9); gl.bindTexture(gl.TEXTURE_2D, kept.poses);
    if (count) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, POSE / 4, count, 0, gl.RGBA, gl.FLOAT, rows);
    gl.activeTexture(gl.TEXTURE0);
    if (!count) return;
    gl.useProgram(this.shatterProgram);
    gl.uniform1i(u.shards, 8); gl.uniform1i(u.poses, 9); gl.uniform1i(u.tex, picture.unit); gl.uniform1i(u.onWhite, picture.onWhite ?? picture.unit);
    gl.uniform2f(u.frame, made.width, made.height); gl.uniform2f(u.hit, ...made.at); gl.uniform1f(u.cracked, cracked(made, q));
    gl.uniform4f(u.box, ...place.box); gl.uniform1f(u.turn, place.turn); gl.uniform1f(u.opacity, place.opacity); gl.uniform1i(u.title, made.title ? 1 : 0);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, 18, count);
    gl.useProgram(this.main);
  }

  /**
   * A transition that moves pixels (TRANSITION_FRAGMENT; moving_transitions.py in the export). What is under the layer is
   * kept; each clip is drawn alone on black and on white, so its colour and see-through are both known; then the frame is
   * put back and the transition laid over it.
   */
  private drawMoving(layer: VideoLayer, { before, after, p }: Crossing, kind: TransitionKind) {
    const { gl, canvas } = this; const u = this.movingUniforms;
    if (!this.movingTextures.length) this.movingTextures = [0, 1, 2, 3, 4].map(() => this.newTexture());
    const [a0, a1, b0, b1, under] = this.movingTextures;
    const keep = (texture: WebGLTexture, unit: number) => {
      gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGB, 0, 0, canvas.width, canvas.height, 0);
      gl.activeTexture(gl.TEXTURE0);
    };
    keep(under, 7);
    for (const [clip, onBlack, onWhite, unit] of [[before, a0, a1, 3], [after, b0, b1, 5]] as const) {
      for (const [texture, shade, slot] of [[onBlack, 0, unit], [onWhite, 1, unit + 1]] as const) {
        gl.clearColor(shade, shade, shade, 1); gl.clear(gl.COLOR_BUFFER_BIT);
        this.drawClip(layer, clip, {});
        keep(texture, slot);
      }
    }
    gl.clearColor(0, 0, 0, 1);
    gl.useProgram(this.movingProgram);
    for (const [name, unit] of [['a0', 3], ['a1', 4], ['b0', 5], ['b1', 6], ['under', 7]] as const) gl.uniform1i(u[name], unit);
    gl.uniform2f(u.frame, this.timeline!.format.width, this.timeline!.format.height);
    gl.uniform2f(u.viewport, canvas.width, canvas.height);
    gl.uniform1f(u.q, p);
    if (kind === 'split') {
      const tr=after.transition_in!, {width,height}=this.timeline!.format;const panels=splitPanels(p,tr.split_panels??2,tr.split_direction??'horizontal',width,height,tr.split_style??'clean');
      while(panels.length<4)panels.push({rect:[0,0,0,0],move:[0,0,0,0]});
      gl.uniform4fv(u.splitRect,new Float32Array(panels.flatMap(x=>x.rect)));gl.uniform4fv(u.splitMove,new Float32Array(panels.flatMap(x=>x.move)));gl.uniform1f(u.splitShadow,tr.split_style==='shadow'?Math.max(2,Math.round(height*.012)):0);
    }
    if (kind === 'split-screen') {
      const { width, height } = this.timeline!.format;
      const { a, b } = splitScreenParts(p, after.transition_in?.direction, width, height);
      gl.uniform4f(u.screenA, a[0], a[1], a[2], a[3]); gl.uniform4f(u.screenB, b[0], b[1], b[2], b[3]); gl.uniform4f(u.screenMoves, a[4], a[5], b[4], b[5]);
    }
    if (kind === 'cube' || kind === 'swap') {
      // Frame (pixel edges) back to each clip's picture: the inverse of the homography taking its corners where they land.
      const { width, height } = this.timeline!.format;
      const picture: Point[] = [[0, 0], [width, 0], [width, height], [0, height]];
      for (const [which, name] of [['a', 'cardA'], ['b', 'cardB']] as const) {
        const [tl, tr, bl, br] = cardCorners(kind, which, p, width, height);
        try {
          const back = invert(homography(picture, [tl, tr, br, bl]));
          gl.uniformMatrix3fv(u[name], false, [back[0][0], back[1][0], back[2][0], back[0][1], back[1][1], back[2][1], back[0][2], back[1][2], back[2][2]]);
        } catch { gl.uniformMatrix3fv(u[name], false, [0, 0, 0, 0, 0, 0, 0, 0, -1]); }
      }
    }
    gl.blendFunc(gl.ONE, gl.ZERO);
    gl.uniform1i(u.kind, 0);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    if (kind === 'portal' || kind === 'dream') (this.portals[kind] ??= new PortalDrawer(gl, kind)).draw(portalSettings(after.transition_in!, this.timeline!.format, p, canvas.width), [a0, a1], [b0, b1], canvas);
    else { gl.uniform1i(u.kind, MOVING_KINDS.indexOf(kind) + 1); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); }
    if (kind === 'shatter') this.drawShards(mesh(this.timeline!.format.width, this.timeline!.format.height), p, { unit: 3, onWhite: 4 }, { box: [0.5, 0.5, 1, 1], turn: 0, opacity: 1 });
    gl.useProgram(this.main);
  }

  private drawCrossing(layer: VideoLayer, crossing: Crossing) {
    const { gl, canvas } = this;
    const { before, after, p } = crossing;
    const kind = after.transition_in!.kind;
    if (MOVING_KINDS.includes(kind)) { this.drawMoving(layer, crossing, kind); return; }
    const remaining = 1 - p;
    const direction = after.transition_in!.direction ?? 'left';
    if (kind === 'wipe') {
      // The new clip is uncovered from the far side as the edge travels the chosen way, as xfade's wipes are.
      gl.enable(gl.SCISSOR_TEST);
      const { width: w, height: h } = canvas;
      const across = direction === 'left' || direction === 'right';
      const edge = Math.round((across ? w : h) * (direction === 'left' || direction === 'up' ? remaining : p));
      // GL's scissor counts y from the bottom; 'up' and 'down' are about the picture, top first.
      const [oldBox, newBox]: [number, number, number, number][] = direction === 'left' ? [[0, 0, edge, h], [edge, 0, w - edge, h]]
        : direction === 'right' ? [[edge, 0, w - edge, h], [0, 0, edge, h]]
          : direction === 'up' ? [[0, h - edge, w, edge], [0, 0, w, h - edge]]
            : [[0, 0, w, h - edge], [0, h - edge, w, edge]];
      gl.scissor(...oldBox);
      this.drawClip(layer, before, {});
      gl.scissor(...newBox);
      this.drawClip(layer, after, {});
      gl.disable(gl.SCISSOR_TEST);
      return;
    }
    if (kind === 'slide' || kind === 'whip') {
      // A whip is a slide with a sideways blur that peaks halfway, as the export blurs the joined frames. A slide goes
      // the chosen way (xfade's slides): the old clip leaves that way and the new one follows it in.
      const blur = kind === 'whip' ? WHIP_BLUR * Math.sin(Math.PI * p) : 0;
      const way = kind === 'whip' ? 'left' : direction;
      const [x, y] = way === 'left' ? [-1, 0] : way === 'right' ? [1, 0] : way === 'up' ? [0, -1] : [0, 1];
      this.drawClip(layer, before, { look: { ...REST, dx: x * p, dy: y * p, blur }, sideways: true });
      this.drawClip(layer, after, { look: { ...REST, dx: -x * remaining, dy: -y * remaining, blur }, sideways: true });
      return;
    }
    if (kind === 'circle-open' || kind === 'circle-close') {
      // Both clips weighted per pixel by xfade's soft circle, adding to one, on black.
      const { uniforms } = this;
      gl.blendFunc(gl.ONE, gl.ONE);
      gl.uniform2f(uniforms.viewport, canvas.width, canvas.height);
      gl.uniform1i(uniforms.crossMode, 1);
      gl.uniform1f(uniforms.crossShift, kind === 'circle-open' ? (remaining - 0.5) * 3 : (p - 0.5) * 3);
      gl.uniform1i(uniforms.crossFlip, kind === 'circle-open' ? 0 : 1);
      this.drawClip(layer, before, {});
      gl.uniform1i(uniforms.crossFlip, kind === 'circle-open' ? 1 : 0);
      this.drawClip(layer, after, {});
      gl.uniform1i(uniforms.crossMode, 0);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      return;
    }
    if (kind === 'flash' || kind === 'dip') {
      const [old, fresh, colour] = dipWeights(p);
      gl.blendFunc(gl.ONE, gl.ONE);
      this.drawClip(layer, before, { opacity: old });
      this.drawClip(layer, after, { opacity: fresh });
      this.drawFill(dipColour(after.transition_in!), colour);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      return;
    }
    // Two weights that add to one, on black, as xfade mixes them.
    gl.blendFunc(gl.ONE, gl.ONE);
    if (kind === 'crossfade' || kind === 'cross-blur') {
      // A cross blur: a crossfade blurred every way, peaking halfway, as the export blurs the mixed frames.
      const blur = kind === 'cross-blur' ? CROSS_BLUR * Math.sin(Math.PI * p) : 0;
      this.drawClip(layer, before, { opacity: remaining, look: { ...REST, blur } });
      this.drawClip(layer, after, { opacity: p, look: { ...REST, blur } });
    } else {
      const weight = smoothstep(0, 0.5, remaining);
      this.drawClip(layer, before, { opacity: weight, scale: 1 / Math.max(MIN_ZOOM, smoothstep(0.5, 1, remaining)) });
      this.drawClip(layer, after, { opacity: 1 - weight });
    }
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  /** The shader needs what is under the layer so far. */
  private copyBackdrop() {
    const { gl, uniforms } = this;
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.backdrop);
    gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGB, 0, 0, this.canvas.width, this.canvas.height, 0);
    gl.activeTexture(gl.TEXTURE0);
    gl.uniform1i(uniforms.backdrop, 1);
  }

  /** A flat colour over the whole frame, `amount` strong. */
  private drawFill([red, green, blue]: [number, number, number], amount: number) {
    const { gl, uniforms } = this;
    gl.uniform4f(uniforms.box, 0.5, 0.5, 1, 1);
    gl.uniform1f(uniforms.turn, 0);
    gl.uniform4f(uniforms.fill, red, green, blue, amount);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.uniform4f(uniforms.fill, 0, 0, 0, 0);
  }

  private drawLayer(layer: VideoLayer) {
    const { gl, uniforms } = this;
    const mode = BLEND_NUMBERS[layer.blend ?? 'normal'];
    if (mode || layer.items.some((clip) => clip.composite?.wrap)) this.copyBackdrop();
    gl.uniform1i(uniforms.blendMode, mode);
    this.drawLayerClips(layer);
    gl.uniform1i(uniforms.blendMode, 0);
  }

  private drawLayerClips(layer: VideoLayer) {
    const crossing = this.crossing(layer, this.time);
    if (crossing) { this.drawCrossing(layer, crossing); return; }
    const { clip } = this.clipFor(layer, this.time);
    if (!clip) return;
    const { format } = this.timeline!;
    const clips = this.sorted(layer);
    const index = clips.findIndex((item) => item.id === clip.id);
    const opensWithTransition = index > 0 && transitionHalf(clips[index - 1], clip, format.fps) > 0;
    const closesWithTransition = index + 1 < clips.length && transitionHalf(clip, clips[index + 1], format.fps) > 0;
    const enter = opensWithTransition ? null : clip.enter, exit = closesWithTransition ? null : clip.exit;
    const look = animatedLook(enter, exit, this.time - clip.start + this.poseShift, clipLength(clip));
    this.drawClip(layer, clip, { look: this.poseShift ? { ...look, opacity: animatedLook(enter, exit, this.time - clip.start, clipLength(clip)).opacity } : look });
  }

  /** The caption on now, with the word being spoken lit. Drawn from the export's own text images. */
  private drawCaptions(layer: CaptionLayer) {
    const { gl, uniforms } = this;
    const item = layer.items.find((entry) => this.time >= entry.start && this.time < entry.start + entry.length);
    if (!item) return;
    const url = this.captionUrl(layer, item, layer.highlight ? litWord(item, this.time - item.start) : null);
    const image = url && this.imageTexture(url);
    if (!image || !image.ready) return;
    gl.bindTexture(gl.TEXTURE_2D, image.texture);
    gl.uniform1i(uniforms.titleParticle, 0);
    gl.uniform4f(uniforms.box, 0.5, 0.5, 1, 1);
    gl.uniform1f(uniforms.turn, 0);
    gl.uniform1i(uniforms.keyType, 0);
    gl.uniform1f(uniforms.opacity, 1);
    gl.uniform1f(uniforms.brightness, 1); gl.uniform1f(uniforms.contrast, 1); gl.uniform1f(uniforms.saturation, 1); gl.uniform1f(uniforms.gamma, 1); gl.uniform1f(uniforms.fade, 0);
    gl.uniform3f(uniforms.tint, 1, 1, 1);
    gl.uniform1f(uniforms.blur, 0);
    gl.uniform1i(uniforms.rotation, 0);
    gl.uniform2f(uniforms.flip, 0, 0); gl.uniform4f(uniforms.cropBox, 0, 0, 1, 1);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  private drawText(layer: TextLayer) {
    const { gl, uniforms } = this;
    const item = layer.items.find((entry) => this.time >= entry.start && this.time < entry.start + entry.length);
    // A karaoke line shows the picture with the words sung so far lit, or the plain one until that picture is in.
    const local = item ? this.time - item.start : 0;
    const lit = item ? karaokeLit(item, local) : null;
    const graphicFrame = item ? graphicState(item, local, this.timeline?.format.fps ?? 24) : null;
    const url = item && ((graphicFrame !== null && this.textUrl(item, null, graphicFrame)) || (lit !== null && this.textUrl(item, lit)) || this.textUrl(item));
    if (!item || !url) return;
    const image = this.imageTexture(url, true);
    if (!image.ready) return;
    gl.bindTexture(gl.TEXTURE_2D, image.texture);
    // Keep the ordinary title visible while its letter bounds are being measured. Once ready, redraw it through the
    // perspective path. A failed measurement must not make a perfectly valid title disappear.
    if (!item.graphic && is3d(item) && image.box) { this.drawTitle3d(item, local, image.box, image.texture); return; }
    const writing = this.light.draw(item, this.timeline!.format, local, image.texture, this.canvas);  // Written in light: the words so far, and the light on them.
    if (writing) gl.bindTexture(gl.TEXTURE_2D, writing);
    const made = this.magic.draw(item, this.timeline!.format, local, writing ?? image.texture, this.canvas);  // Of liquid gold, lightning or flowers.
    if (made) gl.bindTexture(gl.TEXTURE_2D, made);
    const entrance = item.graphic && item.enter?.preset === 'reveal' ? null : item.enter;
    const at = local + this.poseShift;  // Motion blur samples the pose across the shutter; the rest stays at this frame.
    const look = animatedLook(entrance, item.exit, at, item.length);
    const seenLook = this.poseShift ? animatedLook(entrance, item.exit, local, item.length) : look;
    const { width, height } = this.timeline!.format;
    // The title's own move first, then its animation moves that whole frame, as the export's pose() does.
    const transform = item.transform ?? REST_TRANSFORM;
    const enterMagic = item.enter && (item.enter.preset === 'particle-form' || item.enter.preset === 'magic-form' || item.enter.preset === 'write-on' || item.enter.preset === 'dust' || item.enter.preset === 'shatter') && local < item.enter.duration;
    const exitMagic = item.exit && (item.exit.preset === 'particle-form' || item.exit.preset === 'magic-vanish' || item.exit.preset === 'dust' || item.exit.preset === 'shatter') && local > item.length - item.exit.duration;
    const magic = enterMagic ? item.enter! : exitMagic ? item.exit! : null;
    const magicProgress = enterMagic ? Math.min(1, local / magic!.duration) : exitMagic ? Math.min(1, (item.length - local) / magic!.duration) : 1;
    gl.uniform1i(uniforms.titleParticle, magic ? (magic.preset === 'particle-form' ? 1 : magic.preset === 'write-on' ? 3 : magic.preset === 'dust' ? 4 : magic.preset === 'shatter' ? 5 : 2) : 0);
    gl.uniform2f(uniforms.dustFrame, width * 1920 / Math.max(width, height), height * 1920 / Math.max(width, height));
    gl.uniform1f(uniforms.titleParticleProgress, magicProgress);
    const size = valueAt(transform, 'scale', at) * look.scale;
    const ty=item.graphic?.kind==='source' ? .5+Math.round((valueAt(transform,'y',at)-.5)*height)/height:valueAt(transform,'y',at);
    gl.uniform4f(uniforms.box, 0.5 + look.dx + (valueAt(transform, 'x', at) - 0.5) * look.scale, 0.5 + look.dy + (ty - 0.5) * look.scale, size, size);
    gl.uniform1f(uniforms.turn, (valueAt(transform, 'rotation', at) * Math.PI) / 180);
    gl.uniform2f(uniforms.frame, width, height);
    gl.uniform1i(uniforms.keyType, 0);
    gl.uniform1f(uniforms.opacity, seenLook.opacity * Math.max(0, Math.min(1, valueAt(transform, 'opacity', local))));
    gl.uniform1f(uniforms.brightness, 1); gl.uniform1f(uniforms.contrast, 1); gl.uniform1f(uniforms.saturation, 1); gl.uniform1f(uniforms.gamma, 1); gl.uniform1f(uniforms.fade, 0);
    gl.uniform3f(uniforms.tint, 1, 1, 1);
    gl.uniform1f(uniforms.blur, look.blur / size);
    gl.uniform2f(uniforms.blurAspect, height / width, 1);
    gl.uniform1i(uniforms.rotation, 0);
    gl.uniform2f(uniforms.flip, 0, 0); gl.uniform4f(uniforms.cropBox, 0, 0, 1, 1);
    if (magic?.preset === 'shatter' && magicProgress < 0.999) {
      this.drawShards(mesh(width, height, item.position), 1 - magicProgress, { unit: 0 }, {
        box: [0.5 + look.dx + (valueAt(transform, 'x', at) - 0.5) * look.scale, 0.5 + look.dy + (ty - 0.5) * look.scale, size, size],
        turn: (valueAt(transform, 'rotation', at) * Math.PI) / 180, opacity: seenLook.opacity * Math.max(0, Math.min(1, valueAt(transform, 'opacity', local))) });
    } else gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.uniform1i(uniforms.titleParticle, 0);
    if (item.knockout) {
      // Video inside the words: the card's colour fills the frame beyond its edges too, wherever the title is moved or
      // however small it is, as the exports draw it (zoom_reveal.py). Four bands around the card, a pixel into it.
      const cx = 0.5 + look.dx + (valueAt(transform, 'x', local) - 0.5) * look.scale, cy = 0.5 + look.dy + (ty - 0.5) * look.scale;
      const [px, py] = [1 / width, 1 / height];
      const left = cx - size / 2 + px, right = cx + size / 2 - px, top = cy - size / 2 + py, bottom = cy + size / 2 - py;
      const colour = [1, 3, 5].map((at) => parseInt(item.knockout!.slice(at, at + 2), 16) / 255) as [number, number, number];
      const seen = look.opacity * Math.max(0, Math.min(1, valueAt(transform, 'opacity', local))) * (item.knockout_wash ?? 1);  // Fades with the title; soft is a wash.
      const band = (x0: number, y0: number, x1: number, y1: number) => {
        [x0, y0, x1, y1] = [Math.max(0, x0), Math.max(0, y0), Math.min(1, x1), Math.min(1, y1)];
        if (x1 <= x0 || y1 <= y0) return;
        gl.uniform4f(uniforms.box, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0); gl.uniform1f(uniforms.turn, 0);
        gl.uniform4f(uniforms.fill, ...colour, seen); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      };
      band(0, 0, 1, top); band(0, bottom, 1, 1); band(0, top, left, bottom); band(right, top, 1, bottom);
      gl.uniform4f(uniforms.fill, 0, 0, 0, 0);
    }
  }

  /** A title with tilt, depth or a pin: each depth layer from back to front, warped through its homography (title3d.ts). */
  private drawTitle3d(item: TextItem, local: number, box: Box, texture: WebGLTexture) {
    const { gl } = this; const u = this.titleUniforms;
    const { width, height } = this.timeline!.format;
    const letters: Box = [box[0] * width, box[1] * height, box[2] * width, box[3] * height];
    const frameBox = trickBounds(item, letters, [width, height]);
    const { pose, look } = poseAt(item, local);
    const pin = this.titlePin(item);
    // Placed in the scene: fades as it nears the camera, before it can smear across the frame (pinFade).
    const opacity = look.opacity * Math.max(0, Math.min(1, valueAt(item.transform ?? REST_TRANSFORM, 'opacity', local))) * (pin && item.pin?.region ? pinFade(pin, pose.cx * width, pose.cy * height) : 1);
    if (opacity <= 0) return;
    const source: Point[] = [[frameBox[0], frameBox[1]], [frameBox[2], frameBox[1]], [frameBox[2], frameBox[3]], [frameBox[0], frameBox[3]]];
    const depth = item.depth && (item.depth.amount > 0 || item.depth.material) ? item.depth : null;
    const shades = layers(depth, height);
    const colour = depth ? [1, 3, 5].map((at) => parseInt(depth.color.slice(at, at + 2), 16) / 255) : [0, 0, 0];
    gl.useProgram(this.titleProgram);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.uniform1i(u.tex, 0);
    gl.uniform2f(u.frame, width, height);
    gl.uniform2f(u.viewport, this.canvas.width, this.canvas.height);
    gl.uniform4f(u.bounds, ...frameBox);
    gl.uniform1f(u.opacity, opacity);
    const tricks = { ...PICTURE_REST, ...look };
    gl.uniform4f(u.letters, ...letters);
    gl.uniform4f(u.wipe, tricks.reveal, tricks.soft, tricks.rise, tricks.line);
    gl.uniform2f(u.copies, tricks.split, tricks.trick);
    gl.uniform1f(u.streak, tricks.streak);
    gl.uniform3f(u.lineColour, ...hexColour(item.color));
    gl.uniform1f(u.glint,item.glint ? local : -1);
    const excess = Math.max(1, ((item.enter?.duration ?? 0) + (item.exit?.duration ?? 0)) / item.length);
    gl.uniform2f(u.surfaceReveal, 0, 1);
    for (const [move, elapsed] of [[item.enter, local], [item.exit, item.length-local]] as const) {
      const kind = move ? ['ink-reveal','smoke-reveal','ember-reveal'].indexOf(move.preset) + 1 : 0;
      if (kind && move && elapsed * excess < move.duration) {
        gl.uniform2f(u.surfaceReveal, kind, Math.max(0, elapsed * excess / move.duration));
        break;
      }
    }
    this.setLetters(item, local, letters);
    const fly=flyState(item,local);
    gl.uniform2f(u.matte,0,0);
    if(fly){
      const m=invert(homography(source,corners(pose,frameBox,[width,height],0,0,pin)));
      gl.uniformMatrix3fv(u.toPicture,false,[m[0][0],m[1][0],m[2][0],m[0][1],m[1][1],m[2][1],m[0][2],m[1][2],m[2][2]]);
      gl.uniform2f(u.matte,1,fly[0]);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);gl.uniform2f(u.matte,0,0);
      gl.uniform1f(u.opacity,opacity*fly[1]);
    }
    for (let index = shades.length - 1; index >= 0; index -= 1) {
      const share = shades[index];
      let toPicture: Matrix;
      try { toPicture = invert(homography(source, corners(pose, frameBox, [width, height], share, depth?.amount ?? 0, pin, depth?.angle ?? DEFAULT_DEPTH_ANGLE))); } catch { continue; }
      gl.uniformMatrix3fv(u.toPicture, false, [toPicture[0][0], toPicture[1][0], toPicture[2][0], toPicture[0][1], toPicture[1][1], toPicture[2][1], toPicture[0][2], toPicture[1][2], toPicture[2][2]]);
      // The front layer is the title itself; layers behind it are its sides, in the depth colour, darker further back.
      if (index === 0 || !depth) gl.uniform4f(u.shade, 0, 0, 0, 0);
      else { const light = layerShade(depth, share); gl.uniform4f(u.shade, colour[0] * light, colour[1] * light, colour[2] * light, 1); }
      gl.uniform4f(u.material, MATERIAL_LOOKS.findIndex((look) => look.id === depth?.material) + 1, depth?.bevel ?? 0, depth?.shine ?? 0, sweepAt(item, local));
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    gl.useProgram(this.main);
  }

  /** Letter by letter: each letter's middle, move, size and opacity now, and its letter map on texture unit 1. None until the map has loaded. */
  private setLetters(item: TextItem, local: number, letters: Box) {
    const { gl } = this; const u = this.titleUniforms;
    const map = [item.enter, item.exit].some((animation) => animation && LETTER_PRESETS.has(animation.preset)) ? this.letterMap?.(item) : null;
    const labels = map && this.labelTexture(map.labels);
    if (!map || !labels || !map.boxes.length) { gl.uniform1i(u.letterCount, 0); return; }
    const middle = (letters[0] + letters[2]) / 2, wide = Math.max(1, letters[2] - letters[0]), tall = letters[3] - letters[1];
    const boxes = map.boxes.slice(0, MAX_LETTERS);
    const looks = letterLooks(item.enter, item.exit, local, item.length, boxes.map((box) => ((box[0] + box[2]) / 2 - middle) / wide), map.words, item.karaoke?.words);
    const a = new Float32Array(MAX_LETTERS * 4), b = new Float32Array(MAX_LETTERS * 4);
    boxes.forEach((box, index) => {
      a.set([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, looks[index].dx * wide, looks[index].dy * tall], index * 4);
      b.set([looks[index].scale, box[2] > box[0] ? looks[index].opacity : 0, 0, 0], index * 4);
    });
    gl.uniform4fv(u.letterA, a); gl.uniform4fv(u.letterB, b);
    gl.uniform1i(u.letterCount, boxes.length);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, labels); gl.activeTexture(gl.TEXTURE0);
    gl.uniform1i(u.labels, 1);
  }

  private labels = new Map<string, { texture: WebGLTexture; ready: boolean }>();
  /** A letter map as a texture read exactly (nearest), once loaded; null until then. */
  private labelTexture(url: string): WebGLTexture | null {
    let entry = this.labels.get(url);
    if (!entry) {
      const { gl } = this;
      const texture = gl.createTexture()!;
      entry = { texture, ready: false };
      this.labels.set(url, entry);
      const image = new Image();
      image.onload = () => {
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
        for (const [name, value] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]] as const) gl.texParameteri(gl.TEXTURE_2D, name, value);
        entry!.ready = true;
        this.requestDraw();
      };
      image.src = url;
    }
    return entry.ready ? entry.texture : null;
  }

  /** Set by the editor: a title's letter boxes and letter map, once fetched (/api/text-letters). */
  letterMap: ((item: TextItem) => { boxes: [number, number, number, number][]; labels: string; words?: number[] } | null) | null = null;

  /** The scene track a pinned title follows, as a matrix from the pin moment's frame to this one; null when not pinned or not ready. */
  private titlePin(item: TextItem): Matrix | null {
    return item.pin ? this.pinMatrix?.(item, this.time) ?? null : null;
  }

  /** A title's letter box as shares of its picture, once its picture has loaded and been measured; null until then. */
  titleBox(text: TextItem): Box | null {
    const url = this.textUrl(text);
    if (!url) return null;
    const entry = this.imageTexture(url, true);
    return entry.ready ? entry.box ?? null : null;
  }

  /** Set by the editor once a pinned title's scene track has loaded. */
  pinMatrix: ((item: TextItem, time: number) => Matrix | null) | null = null;

  private drawBlur(layer: BlurLayer) {
    const { gl, uniforms } = this;
    const item = layer.items.find((entry) => this.time >= entry.start && this.time < entry.start + entry.length);
    if (!item) return;
    const local = this.time - item.start;
    const scale = valueAt(item.transform, 'scale', local);
    this.copyBackdrop();
    gl.uniform4f(uniforms.box, valueAt(item.transform, 'x', local), valueAt(item.transform, 'y', local), item.width * scale, item.height * scale);
    gl.uniform1f(uniforms.turn, 0);
    gl.uniform2f(uniforms.frame, this.timeline!.format.width, this.timeline!.format.height);
    // A blur box can fade in and out by its opacity keys, as the export's pose() fades its mask.
    gl.uniform1f(uniforms.opacity, Math.max(0, Math.min(1, valueAt(item.transform, 'opacity', local))));
    gl.uniform1i(uniforms.hideMode, item.style === 'pixelate' ? 2 : 1);
    gl.uniform1i(uniforms.hideShape, item.shape === 'oval' ? 0 : 1);
    gl.uniform1f(uniforms.hideAmount, item.amount * BLUR_REACH);
    gl.uniform2f(uniforms.pixelGrid, ...blurGrid(item.amount, this.timeline!.format));
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.uniform1i(uniforms.hideMode, 0);
  }

  private adjustTexture: WebGLTexture | null = null;

  /** An adjustment span: the picture so far, graded with the span's look, colour and glow through the clip shader and
   * laid back over itself at the span's fade strength. Matches adjust_layer.py. */
  private drawAdjust(layer: AdjustLayer) {
    const span = layer.items.find((item) => this.time >= item.start && this.time < item.start + item.length);
    const strength = span ? adjustStrength(span, this.time) : 0;
    if (!span || strength <= 0) return;
    this.drawGrade(span, strength);
    // Its cinema bars, over the graded picture: black strips at the top and bottom (adjust_layer.bar_height).
    const bar = cinemaBarHeight(span, this.time, this.timeline!.format, this.canvas.height);
    if (bar > 0) {
      const { gl } = this;
      gl.enable(gl.SCISSOR_TEST);
      gl.clearColor(0, 0, 0, 1);
      for (const y of [0, this.canvas.height - bar]) { gl.scissor(0, y, this.canvas.width, bar); gl.clear(gl.COLOR_BUFFER_BIT); }
      gl.disable(gl.SCISSOR_TEST);
    }
  }

  private drawGrade(span: AdjustItem, strength: number) {
    const plain = (span.look ?? 'none') === 'none' && !span.dreamy_glow && !span.wheels && (Object.keys(DEFAULT_ADJUST) as (keyof Adjust)[]).every((key) => key === 'rotation' || span.adjust[key] === DEFAULT_ADJUST[key]);
    if (plain) return;  // Bars only: nothing to grade.
    const { gl } = this;
    this.adjustTexture ??= this.newTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.adjustTexture);
    gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGB, 0, 0, this.canvas.width, this.canvas.height, 0);  // The canvas has no alpha.
    // The copy has the frame's bottom row first: flipped upright, as a picture is.
    const graded: Clip = { id: span.id, media_id: -1, start: span.start, in: 0, out: span.length, speed: 1, volume: 0, muted: true, fade_in: 0, fade_out: 0,
      transform: { x: 0.5, y: 0.5, scale: 1, opacity: strength, rotation: 0 }, adjust: { ...span.adjust, rotation: 0, flip_horizontal: false, flip_vertical: true },
      look: span.look, dreamy_glow: span.dreamy_glow, wheels: span.wheels };
    this.drawClip(this.videoLayers()[0], graded, { bound: this.adjustTexture });
  }

  /** The cinematic finish over everything drawn so far, as the export does it, before the captions. */
  private drawFinish() {
    const finish = this.timeline?.finish;
    const lut = Boolean(this.timeline?.lut && this.lutTexture && (this.timeline.lut_amount ?? 1) > 0);
    if ((!finish || !(finish.letterbox || finish.grade || finish.glow || finish.vignette || finish.grain)) && !lut) return;
    const { gl } = this;
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.backdrop);
    gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGB, 0, 0, this.canvas.width, this.canvas.height, 0);
    gl.activeTexture(gl.TEXTURE0);
    gl.useProgram(this.finishing);
    const u = this.finishUniforms;
    gl.uniform1i(u.backdrop, 1);
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, this.lutTexture); gl.uniform1i(u.lutTex, 2); gl.uniform1i(u.useLut, lut ? 1 : 0); gl.uniform1f(u.lutAmount, this.timeline?.lut_amount ?? 1); gl.activeTexture(gl.TEXTURE0);
    gl.uniform2f(u.viewport, this.canvas.width, this.canvas.height);
    gl.uniform1f(u.grade, finish?.grade ?? 0); gl.uniform1f(u.glow, finish?.glow ?? 0); gl.uniform1f(u.vignette, finish?.vignette ?? 0); gl.uniform1f(u.grain, finish?.grain ?? 0);
    const [side, top] = finish?.letterbox ? barShares(this.timeline!.format, finish.bars_ratio) : [0, 0];
    gl.uniform2f(u.bars, side, top);
    const colour = finish?.bars_colour ?? '#000000';
    gl.uniform3f(u.barColour, ...([1, 3, 5].map((at) => parseInt(colour.slice(at, at + 2), 16) / 255) as [number, number, number]));
    gl.uniform1f(u.seed, Math.floor(this.time * this.timeline!.format.fps) % 997);
    gl.disable(gl.BLEND);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.enable(gl.BLEND);
    gl.useProgram(this.main);
  }

  /** Where the shutter samples a layer now (offsets in frames), or [0] when it is drawn sharp: blur on fast moves is on, the
   *  layer is plain (no blend mode, light wrap, transition, 3D or knockout title) and what is on it moves enough. The
   *  pose is the export's: its middle as pose() places it and its size (gpu_render.swift shutterTaps). */
  private shutterFor(layer: VideoLayer | TextLayer): number[] {
    const timeline = this.timeline!;
    if (!timeline.shutter_blur) return [0];
    const { fps, width, height } = timeline.format;
    if (layer.kind === 'text') {
      const item = layer.items.find((entry) => this.time >= entry.start && this.time < entry.start + entry.length);
      if (!item || isTitle3d(item) || item.knockout) return [0];
      const transform = item.transform ?? REST_TRANSFORM;
      const entrance = item.graphic && item.enter?.preset === 'reveal' ? null : item.enter;
      return shutterTaps((offset) => {
        const at = this.time - item.start + offset / fps;
        const look = animatedLook(entrance, item.exit, at, item.length);
        return [0.5 + look.dx + (valueAt(transform, 'x', at) - 0.5) * look.scale, 0.5 + look.dy + (valueAt(transform, 'y', at) - 0.5) * look.scale, valueAt(transform, 'scale', at) * look.scale];
      }, width, height);
    }
    if ((layer.blend ?? 'normal') !== 'normal' || this.crossing(layer, this.time)) return [0];
    const { clip } = this.clipFor(layer, this.time);
    if (!clip || clip.composite?.wrap) return [0];
    const clips = this.sorted(layer);
    const index = clips.findIndex((item) => item.id === clip.id);
    const enter = index > 0 && transitionHalf(clips[index - 1], clip, fps) > 0 ? null : clip.enter;
    const exit = index + 1 < clips.length && transitionHalf(clip, clips[index + 1], fps) > 0 ? null : clip.exit;
    const pulse = clip.beat_pulse;
    return shutterTaps((offset) => {
      const at = this.time - clip.start + offset / fps;
      const look = animatedLook(enter, exit, at, clipLength(clip));
      const phase = pulse && at >= pulse.offset ? (at - pulse.offset) % (60 / pulse.bpm) : 1;
      const beat = pulse ? 1 + pulse.size * pulse.strength * Math.max(0, 1 - phase / 0.18) : 1;
      return [0.5 + look.dx + (valueAt(clip.transform, 'x', at) - 0.5) * look.scale, 0.5 + look.dy + (valueAt(clip.transform, 'y', at) - 0.5) * look.scale, valueAt(clip.transform, 'scale', at) * look.scale * beat];
    }, width, height);
  }

  /** A layer drawn once per shutter sample into a float buffer at 1/N each, then laid over the frame. */
  private drawShuttered(taps: number[], drawOnce: () => void) {
    const { gl, canvas } = this;
    const { width, height } = canvas;
    if (!this.shutterBuffer || this.shutterBuffer.width !== width || this.shutterBuffer.height !== height) {
      if (this.shutterBuffer) { gl.deleteFramebuffer(this.shutterBuffer.frame); gl.deleteTexture(this.shutterBuffer.texture); }
      const float = Boolean(gl.getExtension('EXT_color_buffer_float'));
      const texture = this.newTexture();
      gl.texImage2D(gl.TEXTURE_2D, 0, float ? gl.RGBA16F : gl.RGBA8, width, height, 0, gl.RGBA, float ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE, null);
      const frame = gl.createFramebuffer()!;
      gl.bindFramebuffer(gl.FRAMEBUFFER, frame);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
      this.shutterBuffer = { frame, texture, width, height };
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.shutterBuffer.frame);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.blendColor(0, 0, 0, 1 / taps.length);
    gl.blendFunc(gl.CONSTANT_ALPHA, gl.ONE);
    const fps = this.timeline!.format.fps;
    try {
      for (const offset of taps) { this.poseShift = offset / fps; drawOnce(); }
    } finally {
      this.poseShift = 0;
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    }
    gl.useProgram(this.shutterProgram);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.shutterBuffer.texture);
    gl.uniform1i(this.shutterUniforms.tex, 0);
    gl.uniform2f(this.shutterUniforms.viewport, width, height);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.useProgram(this.main);
  }

  private draw() {
    const { gl } = this;
    gl.clearColor(0, 0, 0, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    if (!this.timeline) return;
    let finished = false;
    const brand: VideoLayer[] = [];
    for (const layer of this.timeline.layers) {
      if (layer.hidden) continue;
      if (layer.kind === 'video' && isBrandLayer(layer)) { brand.push(layer); continue; }
      if (layer.kind === 'captions' && !finished) { this.drawFinish(); this.drawBrand(brand); finished = true; }
      if (layer.kind === 'video' || layer.kind === 'text') {
        const taps = this.shutterFor(layer);
        const drawOnce = () => (layer.kind === 'video' ? this.drawLayer(layer) : this.drawText(layer));
        if (taps.length > 1) this.drawShuttered(taps, drawOnce); else drawOnce();
      }
      else if (layer.kind === 'blur') this.drawBlur(layer);
      else if (layer.kind === 'adjust') this.drawAdjust(layer);
      else if (layer.kind === 'captions') this.drawCaptions(layer);
    }
    if (!finished) { this.drawFinish(); this.drawBrand(brand); }
  }

  /** Brand watermarks over the cinematic finish (including its bars), under the captions. Matches timeline_service.py. */
  private drawBrand(layers: VideoLayer[]) {
    for (const layer of layers) this.drawLayer(layer);
  }

  /** Where the playhead really is while skimming shows another moment; null when not skimming. */
  private skimHome: number | null = null;

  /** Shows the frame at `t` without moving the playhead (skimming the timeline); null goes back to the playhead. */
  skim(t: number | null) {
    if (this.playing) return;
    if (t === null) {
      if (this.skimHome === null) return;
      this.time = this.skimHome; this.skimHome = null;
    } else {
      this.skimHome ??= this.time;
      this.time = Math.max(0, Math.min(t, this.timeline ? duration(this.timeline) : 0));
    }
    this.syncSlots();
    this.requestDraw();
  }

  seek(t: number) {
    this.skimHome = null;  // A real move of the playhead ends any skim.
    this.time = Math.max(0, Math.min(t, this.timeline ? duration(this.timeline) : 0));
    if (this.playing) this.startClock();
    this.syncSlots();
    this.syncSound();
    this.requestDraw();
    this.onTime(this.time);
  }

  private syncSound() {
    if (!this.timeline) return;
    // Clips with Clean voice join the mix as sounds at their own place and speed, from their cleaned copies.
    const voices: Sound[] = this.videoLayers().flatMap((layer) => layer.items.filter((clip) => clip.enabled !== false && clip.clean_voice && clip.freeze == null && !clip.reverse && !clip.ramp && this.cleanVoice(clip.media_id)).map((clip) => ({
      id: `${clip.id}:voice`, media_id: clip.media_id, start: clip.start, in: clip.in, out: clip.out, speed: clip.speed, volume: clip.volume, muted: clip.muted || Boolean(layer.muted),
      fade_in: clip.fade_in, fade_out: clip.fade_out, duck: false, name: '', clean_voice: true })));
    const timeline = voices.length ? { ...this.timeline, layers: [...this.timeline.layers, { id: 'clean-voices', kind: 'audio' as const, items: voices }] } : this.timeline;
    this.mixer.sync(timeline, this.time, this.playing, this.rate, (sound) => (sound.id.endsWith(':voice') && sound.media_id !== undefined ? this.cleanVoice(sound.media_id) : this.soundUrl(sound)));
  }

  /** While picking a colour, this clip shows unkeyed, so the colour under the click is its own. */
  showUnkeyed(clipId: string | null) { this.unkeyedClip = clipId; this.requestDraw(); }

  /** The average colour around a point in the preview, from 0 to 1 across and down. */
  sampleColor(x: number, y: number) {
    const { gl, canvas } = this;
    this.draw();
    const size = 5;
    const left = Math.max(0, Math.min(canvas.width - size, Math.round(x * canvas.width) - 2));
    const bottom = Math.max(0, Math.min(canvas.height - size, Math.round((1 - y) * canvas.height) - 2));
    const pixels = new Uint8Array(size * size * 4);
    gl.readPixels(left, bottom, size, size, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    const total = [0, 0, 0];
    pixels.forEach((value, index) => { if (index % 4 < 3) total[index % 4] += value; });
    return toHex(total.map((value) => value / (size * size)));
  }

  private struggled() {
    const now = performance.now();
    this.struggles = [...this.struggles.filter((time) => now - time < STRUGGLE_WINDOW_MS), now];
    if (this.struggles.length >= STRUGGLE_EVENTS && !this.warned) { this.warned = true; this.onStruggling(); }
  }

  private startClock() {
    this.clockStart = performance.now();
    this.clockBase = this.time;
  }

  /** The cut-out token when this slot plays a see-through people/objects copy, else null. */
  private cutoutToken(slot: Slot): string | null {
    const query = slot.url?.split('?')[1];
    if (!query) return null;
    return new URLSearchParams(query).get('cutout');
  }

  /** Where the base video element for this clip actually is, as an offset from its expected source time.
   * Cut-out overlays ride on the base element's real position, so a layer can never drift against the one under it. */
  private anchorOffset(item: Clip, above: VideoLayer): number | undefined {
    const layers = this.videoLayers();
    for (const layer of layers.slice(0, layers.indexOf(above))) {
      const { clip } = this.clipFor(layer, this.time);
      if (!clip || clip.media_id !== item.media_id) continue;
      const slot = this.slotsFor(layer).slots.find((entry) => entry.clipId === clip.id);
      if (slot && !slot.video.paused) return slot.video.currentTime - this.sourceTime(clip, this.time);
    }
    return undefined;
  }

  private keepInStep() {
    for (const layer of this.videoLayers()) {
      const crossing = this.crossing(layer, this.time);
      const { clip } = this.clipFor(layer, this.time);
      for (const item of crossing ? [crossing.before, crossing.after] : clip ? [clip] : []) {
        const slot = this.slotsFor(layer).slots.find((entry) => entry.clipId === item.id);
        if (!slot || slot.video.paused) continue;
        const at = this.sourceTime(item, this.time, !crossing);
        // A silent cut-out overlay is held to the base element (tight), not just to the master clock.
        const anchor = this.cutoutToken(slot) ? this.anchorOffset(item, layer) : undefined;
        const target = anchor === undefined ? at : at + anchor;
        const drift = slot.video.currentTime - target;
        if (Math.abs(drift) > (anchor === undefined ? DRIFT_RESEEK_SECONDS : OVERLAY_RESEEK_SECONDS) * this.rate) {
          slot.video.currentTime = Math.max(0, target);
          if (anchor === undefined) this.struggled();
        } else {
          const nudge = Math.abs(drift) > DRIFT_NUDGE_SECONDS ? -Math.sign(drift) * Math.min(anchor === undefined ? MAX_NUDGE : OVERLAY_NUDGE, Math.abs(drift)) : 0;
          const wanted = Math.min(16, Math.max(0.0625, this.rateAt(item, this.time) * this.rate * (1 + nudge)));
          if (Math.abs(slot.video.playbackRate - wanted) > 0.001) slot.video.playbackRate = wanted;
        }
      }
    }
  }

  /** Plays one stretch and stops, to show what a preset does. */
  playRange(start: number, end: number, loop = false) {
    this.seek(start);
    this.play();
    this.stopAt = end;
    this.loopFrom = loop ? start : null;
  }

  play(rate = 1) {
    if (!this.timeline || duration(this.timeline) === 0) return;
    if (this.skimHome !== null) { this.time = this.skimHome; this.skimHome = null; }  // Plays from the playhead, not the skim.
    this.stopAt = Infinity;
    this.loopFrom = null;
    this.lastTick = 0;
    this.rate = rate;
    if (this.time >= duration(this.timeline) - 0.01) this.time = 0;
    this.startClock();
    this.mixer.resume();
    if (!this.playing) {
      this.playing = true;
      this.onPlayingChange(true);
      this.frame = requestAnimationFrame(this.tick);
    }
    this.syncSlots();
  }

  pause() {
    if (!this.playing) return;
    this.playing = false;
    this.rate = 1;
    cancelAnimationFrame(this.frame);
    this.syncSlots();
    this.syncSound();
    this.onPlayingChange(false);
    this.requestDraw();
  }

  private tick = () => {
    if (!this.playing || !this.timeline) return;
    const stamp = performance.now();
    const gap = stamp - this.lastTick;
    if (this.lastTick && gap > SLOW_FRAME_MS && gap < THROTTLED_FRAME_MS) this.struggled();
    this.lastTick = stamp;
    const end = duration(this.timeline);
    this.time = this.clockBase + ((performance.now() - this.clockStart) / 1000) * this.rate;
    if (this.time >= this.stopAt) {
      if (this.loopFrom === null) { this.onTime(this.time); this.pause(); return; }
      this.seek(this.loopFrom);
    }
    if (this.time >= end) { this.time = end; this.onTime(end); this.pause(); return; }
    this.syncSlots();
    this.syncSound();
    this.keepInStep();
    this.draw();
    this.onTime(this.time);
    this.frame = requestAnimationFrame(this.tick);
  };

  destroy() {
    this.pause();
    this.mixer.destroy();
    for (const { slots } of this.layers.values()) for (const slot of slots) { slot.video.pause(); slot.video.removeAttribute('src'); slot.video.load(); }
    this.layers.clear();
  }
}
