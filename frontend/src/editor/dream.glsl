// How the dream wave looks: a transition in which the picture begins to sway like something under water, goes soft and
// warm, and melts into the next one, which comes to rest. Written once for both, as portal.glsl is, and drawn by the same
// passes: the preview (portal.ts) and the GPU engine (portalPicture in backend/native/gpu_render.swift). It has no sparks.
//
// Everything follows from how far through it is, `q` from 0 to 1, and is still at both ends.

struct Door { vec2 frame; float q; float secs; float side; float px; vec3 color; };
Door doorOf(vec4 a, vec4 b, vec4 c) {
  Door door;
  door.frame = a.xy; door.q = a.z; door.secs = a.w; door.side = b.x; door.px = b.y; door.color = c.rgb;
  return door;
}
vec3 sparkCorner(Door door, float one, vec2 corner) { return vec3(0.0); }
vec4 sparkDrawn(Door door, float one, vec2 p) { return vec4(0.0); }

/** A picture at a place in the frame, turned back at its edges as a mirror would, so no edge ever shows. */
vec4 pictureAt(Door door, TEX from, vec2 p) {
  vec2 uv = p / door.frame;
  uv = 1.0 - abs(1.0 - abs(uv));
  return SEE(from, SPOT(clamp(uv, vec2(0.0), vec2(1.0))));
}
/** Out of focus: the middle of 28 places in a circle. */
vec4 softAt(Door door, TEX from, vec2 p, float wide) {
  if (wide < 0.5 * door.px) return pictureAt(door, from, p);
  vec4 all = vec4(0.0);
  for (int k = 0; k < 28; k++) {
    float at = 2.39996323 * float(k);
    all += pictureAt(door, from, p + wide * sqrt((float(k) + 0.5) / 28.0) * vec2(cos(at), sin(at)));
  }
  return all / 28.0;
}
vec4 portal(Door door, vec2 p, TEX before, TEX after, TEX air) {
  float q = door.q, now = q * door.secs, tall = min(door.frame.y, door.frame.x), still = max(sin(3.14159265 * q), 0.0), sway = still * still, moves = still * sqrt(max(still, 0.0));  // It sways before it goes soft.
  // Long waves running up the picture, a slower swell across it, and a little nearer so its sides stay out of sight.
  vec2 rel = p - 0.5 * door.frame, at = rel / tall;
  float wave = sin(21.0 * at.y + 4.2 * now + 0.9 * sin(3.1 * at.x + 1.3 * now)), swell = sin(9.0 * at.y - 2.6 * now + 1.0), lift = sin(7.0 * at.x + 2.9 * now);
  vec2 by = tall * moves * vec2(0.026 * wave + 0.016 * swell, 0.010 * lift);
  float near = 1.0 + 0.06 * moves, wide = 0.016 * tall * sway;
  vec2 place = 0.5 * door.frame + rel / near + by;
  // It melts along the waves: their crests let the next picture through first.
  float turn = smoothstep(0.27, 0.73, q + 0.07 * sway * (0.7 * wave + 0.3 * swell));
  vec4 c = vec4(0.0);
  if (turn < 1.0) c += softAt(door, before, place, wide) * (1.0 - turn);
  if (turn > 0.0) c += softAt(door, after, place, wide) * turn;
  // A warm breath of light, more where it is light already.
  vec3 light = door.color * sway * (0.10 + 0.34 * most(c.rgb) + 0.05 * wave) * c.a;
  c.rgb += light * (1.0 - clamp(c.rgb, vec3(0.0), vec3(1.0)));
  return c;
}
