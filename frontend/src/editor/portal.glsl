// How a portal looks: a transition in which sparks draw a circle in the air, the next scene shows through it, and the
// camera flies on into it. Written once for both: the preview (portal.ts) compiles it as GLSL and the GPU engine
// (portalPicture in backend/native/gpu_render.swift) as Metal, each with its own few lines and look-helpers.glsl before it.
// Only what both languages know may be used; title-magic.glsl says what that is.
//
// Everything follows from how far through it is, `q` from 0 to 1. The ring lies in the old picture's plane: the camera
// comes nearer to that plane (`zoomed`), so the old picture and the ring grow together until the ring has passed the
// frame's corners. First the sparks are drawn in the air (`sparkCorner`, `sparkDrawn`), then `portal` is the frame.

struct Door { vec2 frame; float q; float secs; float side; float px; vec3 color; };
Door doorOf(vec4 a, vec4 b, vec4 c) {
  Door door;
  door.frame = a.xy; door.q = a.z; door.secs = a.w; door.side = b.x; door.px = b.y; door.color = c.rgb;
  return door;
}

/** Where it opens: the middle, or a little to one side (`side` -1 or 1), just above half way down. */
vec2 middleOf(Door door) { return door.frame * vec2(0.5 + 0.19 * door.side, 0.47); }
float sizeOf(Door door) { return min(0.34 * door.frame.y, 0.40 * door.frame.x); }
/** How much of the circle is drawn, how large it is, how much of it is open, and how near the camera has come. */
float drawnBy(float q) { return smoothstep(0.0, 0.25, q); }
float ringBy(Door door, float q) { return sizeOf(door) * (0.62 + 0.38 * smoothstep(0.04, 0.36, q)); }
float openBy(float q) { float o = clamp((q - 0.19) / 0.17, 0.0, 1.0); return 1.0 - (1.0 - o) * (1.0 - o) * (1.0 - o); }
float zoomBy(Door door, float q) {
  vec2 at = middleOf(door);
  float corner = length(max(at, door.frame - at)), needs = log(1.12 * corner / sizeOf(door)), going = max(0.0, (q - 0.34) / 0.44);
  return exp(0.10 * smoothstep(0.08, 0.5, q) + needs * pow(going, 2.1));
}

/** The light's colour at a strength of 0 to about 2: a deep ember, its own colour, then nearly white at its heart. */
vec3 burning(vec3 color, float e) {
  vec3 deep = color * color * sqrt(color), c = deep * smoothstep(0.0, 0.45, e);
  c = mix(c, color * sqrt(color) * 1.7, smoothstep(0.30, 0.95, e));
  return mix(c, mix(color, vec3(1.0), 0.45) * 2.5, smoothstep(0.95, 1.9, e));
}

// ---- Sparks

/** One spark's streak just now: where it was a moment ago (xy) and where it is (zw). `wide` is how thick; `bright` 0 when it isn't there. */
vec4 sparkLine(Door door, float one, OUT(float) wide, OUT(float) bright) {
  float now = door.q * door.secs, life = 0.28 + 0.5 * dice(vec2(one, 1.0)), offset = dice(vec2(one, 2.0)), turn = floor(now / life - offset), born = (turn + offset) * life;
  float age = now - born, qb = born / door.secs, done = drawnBy(qb);
  vec2 luck = vec2(dice(vec2(one, 10.0 + 7.0 * turn)), dice(vec2(one, 11.0 + 7.0 * turn))), more = vec2(dice(vec2(one, 12.0 + 7.0 * turn)), dice(vec2(one, 13.0 + 7.0 * turn)));
  wide = 0.0; bright = 0.0;
  if (born < 0.0 || qb > 0.74) return vec4(0.0);
  // While the circle is being drawn they fly from the point that draws it; then from all round.
  float at = 6.2831853 * (done < 0.995 ? done - 0.09 * luck.x * luck.x : luck.x) - 1.5707963, size = sizeOf(door), from = ringBy(door, qb);
  vec2 away = vec2(cos(at), sin(at)), along = vec2(-away.y, away.x), middle = middleOf(door);
  float quick = size * (1.3 + 2.4 * luck.y * luck.y), aside = size * (-0.12 + 0.95 * more.x * more.x), near = 0.9 * more.y * more.y;
  float before = max(0.0, age - 0.024), e0 = (1.0 - exp(-2.4 * before)) / 2.4, e1 = (1.0 - exp(-2.4 * age)) / 2.4;
  vec2 was = away * (from + aside * e0) + along * quick * e0 + vec2(0.0, 0.5 * size * before * before);
  vec2 is = away * (from + aside * e1) + along * quick * e1 + vec2(0.0, 0.5 * size * age * age);
  float z0 = zoomBy(door, (now - age + before) / door.secs) * (1.0 + near * before), z1 = zoomBy(door, door.q) * (1.0 + near * age);
  float left = 1.0 - age / life;
  wide = max(0.55 * door.px, 0.00085 * door.frame.y * (0.8 + 2.2 * more.y * more.y * more.y) * pow(z1, 0.75));
  bright = pow(left, 1.3) * (0.55 + 0.9 * luck.y) * (0.75 + 0.5 * dice(vec2(one, floor(now * 24.0)))) * smoothstep(1.0, 0.9, door.q) * smoothstep(0.0, 0.03, door.q);
  return vec4(middle + was * z0, middle + is * z1);
}
/** A corner (0 or 1 each way) of the box a spark is drawn in, in the frame's pixels; z is 0 when it isn't there. */
vec3 sparkCorner(Door door, float one, vec2 corner) {
  float wide, bright;
  vec4 line = sparkLine(door, one, wide, bright);
  if (bright <= 0.0) return vec3(0.0);
  vec2 way = line.zw - line.xy; float reach = length(way), room = 5.0 * wide;
  way = reach > 1e-3 ? way / reach : vec2(1.0, 0.0);
  vec2 at = mix(line.xy - way * room, line.zw + way * room, corner.x) + vec2(-way.y, way.x) * room * (2.0 * corner.y - 1.0);
  return vec3(at, 1.0);
}
vec4 sparkDrawn(Door door, float one, vec2 p) {
  float wide, bright;
  vec4 line = sparkLine(door, one, wide, bright);
  vec2 way = line.zw - line.xy; float share = clamp(dot(p - line.xy, way) / max(dot(way, way), 1e-4), 0.0, 1.0), off = length(p - line.xy - way * share) / wide;
  float e = bright * (0.35 + 0.65 * share) * (exp(-off * off) + 0.16 * exp(-off * 0.9));
  return vec4(burning(door.color, 1.5 * e) * min(1.0, 2.0 * e), 0.0);
}

// ---- The frame

/** A picture at a place in the frame, turned back at its edges as a mirror would. */
vec4 pictureAt(Door door, TEX from, vec2 p) {
  vec2 uv = p / door.frame;
  uv = 1.0 - abs(1.0 - abs(uv));
  return SEE(from, SPOT(clamp(uv, vec2(0.0), vec2(1.0))));
}
vec4 portal(Door door, vec2 p, TEX before, TEX after, TEX air) {
  float q = door.q, now = q * door.secs, zoom = zoomBy(door, q), size = sizeOf(door);
  vec2 middle = middleOf(door), rel = p - middle;
  float far = max(length(rel), 1e-3), ring = ringBy(door, q) * zoom, open = openBy(q), hole = ring * open, done = drawnBy(q);
  vec2 away = rel / far;
  float lit = smoothstep(0.02, 0.30, q);  // How much light there is to fall on anything.

  // The old picture, streaming past as the camera goes; the air shimmers near the ring.
  float outside = max(0.0, far - ring) / (size * zoom), reach = log(zoom / zoomBy(door, max(0.0, q - 0.022 / door.secs)));
  float haze = (noise(turned(away, 0.6 * now) * 5.0 + vec2(0.0, 2.2 * now)) - 0.5) * exp(-outside / 0.22) * lit;
  vec4 old = vec4(0.0);
  for (int k = 0; k < 14; k++) old += pictureAt(door, before, middle + rel * (1.0 + 0.035 * haze) / (zoom * exp(-reach * (float(k) + 0.5) / 14.0)));
  old /= 14.0;
  float warm = exp(-outside / 0.55) * lit * (0.9 + 0.2 * noise(vec2(9.0 * now, 3.0)));
  old.rgb = old.rgb * (mix(1.0, 0.58, lit) + 1.25 * (1.0 - 0.6 * most(old.rgb)) * warm * door.color) + 0.07 * warm * door.color * old.a;

  // The new one through it: far off at first, bent at the rim as by a lens.
  float into = (hole - far) / max(ring, 1.0), rim = exp(-max(into, 0.0) / 0.055) * smoothstep(1.0, 0.86, q);
  float ahead = 1.0 - clamp((q - 0.16) / 0.84, 0.0, 1.0);
  vec4 next = pictureAt(door, after, middle + rel / (1.0 - 0.20 * pow(ahead, 2.2)) * (1.0 - 0.16 * rim));
  next.rgb = next.rgb * mix(1.0, 0.82, ahead) + (0.55 * rim + 0.10 * exp(-max(into, 0.0) / 0.3) * ahead) * door.color * next.a;
  float soft = max(door.px, 0.010 * ring);
  vec4 c = mix(old, next, smoothstep(-soft, soft, hole - far) * step(0.001, open));

  // The ring itself: strands of fire flung round it and outward, hot at its heart, ragged outside.
  float thick = 0.040 * size * pow(zoom, 0.85), y = (far - ring) / thick;
  vec2 round_ = turned(away, -5.2 * now - 0.05 * y), other = turned(away, -3.1 * now - 0.11 * y);
  float strands = clouds(round_ * (5.6 + 2.1 * y) + vec2(3.0, 0.7 * now)) * 0.6 + clouds(other * (9.0 + 3.7 * y) + 11.0) * 0.4;
  strands = smoothstep(0.36, 0.66, strands);
  float wisps = smoothstep(0.42, 0.78, clouds(other * (3.3 + 0.55 * y) + 21.0));
  float fire = exp(-y * y * 0.8) * (0.16 + 1.5 * strands) + (0.25 + 0.75 * strands) * wisps * (y > 0.0 ? 1.5 * exp(-0.45 * y) : 0.8 * exp(1.1 * y));
  // While it is being drawn: only as far as the point that draws it, which is the brightest.
  float share = fract((angleOf(rel) + 1.5707963) / 6.2831853), back = done - share, drawing = 1.0 - smoothstep(0.20, 0.25, q);
  float past = 6.2831853 * min(max(-back, 0.0), 1.0 - share), missing = (back > 0.0 ? 0.0 : past) * ring / thick;  // How far from what is drawn, either end.
  float there = mix(1.0, exp(-missing * missing * 0.8) * smoothstep(0.0, 0.05, done), drawing), near = mix(1.0, exp(-missing / 7.0) * smoothstep(0.0, 0.2, done), drawing);
  fire = fire * there * (1.0 + 1.5 * drawing * exp(-max(back, 0.0) / 0.04));
  vec3 light = burning(door.color, fire) * min(1.0, 1.4 * fire);
  light += door.color * sqrt(door.color) * near * lit * (0.34 * exp(-abs(y) / 4.0) + 0.12 * exp(-abs(y) / 15.0));
  // A breath of its light as the camera goes through.
  float through = (q - 0.74) / 0.085;
  light += door.color * 0.20 * exp(-through * through);
  light += SEE(air, SPOT(p / door.frame)).rgb;
  light = (1.0 - exp(-1.25 * light)) * smoothstep(0.0, 0.02, q) * smoothstep(1.0, 0.94, q);
  c.rgb += light * (1.0 - clamp(c.rgb, vec3(0.0), vec3(1.0)));
  c.a = max(c.a, most(light));
  return c;
}
