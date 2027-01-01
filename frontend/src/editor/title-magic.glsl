// How titles made of liquid gold, lightning and flowers look. Written once for both: the preview (title-magic.ts) compiles
// it as GLSL and the GPU engine (magicPicture in backend/native/gpu_render.swift) as Metal, each putting its own few lines
// and look-helpers.glsl before it. So only what both languages know may be used here: no arrays, no global variables, every
// number with its point, TEX for a picture, SEE to sample one, SPOT for a place (0..1 from the top left) in a picture drawn here, WORDS for
// the title's own picture (its colour times how solid it is), and OUT(T) for a result.
// backend/app/services/title_magic.py decides what happens and says what each number of a bit is.
//
// A frame is drawn in steps: `bitAt` / `bitDrawn` lay the bits (streams, bolts, flowers) in the air; `lit` is what
// shines of them and of the letters, softened by `softened` near and wide; `finished` is the title.

struct All { vec2 frame; float t; float length; float tall; float nib; float unit; float end; float kind; float leaving; float dressed; float opened; vec4 box; vec4 strike; float stage; float px; vec2 step; };
All allOf(vec4 a, vec4 b, vec4 c, vec4 d, vec4 e, vec4 f) {
  All all;
  all.frame = a.xy; all.t = a.z; all.length = a.w; all.tall = b.x; all.nib = b.y; all.unit = b.z; all.end = b.w;
  all.kind = c.x; all.leaving = c.y; all.dressed = c.z; all.opened = c.w; all.box = d; all.strike = e; all.stage = f.x; all.px = f.y; all.step = f.zw;
  return all;
}

/** The field at a point of the frame: how far inside the letters, which way their surface faces, when it is reached. */
vec4 fieldAt(All all, TEX field, vec2 p) {
  vec2 uv = (p - all.box.xy) / all.box.zw, held = clamp(uv, vec2(0.0), vec2(1.0));
  vec4 f = SEE(field, held);
  f.x -= length((uv - held) * all.box.zw);  // Beyond the box it only gets further.
  return f;
}

// ---- Gold

/** What gold gives off at a heat of 0 (set) to 1 (from the ladle). */
vec3 glowing(float heat) {
  vec3 c = mix(vec3(0.30, 0.02, 0.0), vec3(1.0, 0.24, 0.02), smoothstep(0.05, 0.42, heat));
  c = mix(c, vec3(1.25, 0.62, 0.10), smoothstep(0.36, 0.70, heat));
  c = mix(c, vec3(1.55, 1.22, 0.58), smoothstep(0.68, 1.0, heat));
  return c * smoothstep(0.0, 0.16, heat);
}
/** Set gold facing `n` (across, down, at us): a dark room with a warm floor, a bright window above and a rim of light. */
vec3 plated(All all, vec2 p, vec3 n) {
  vec2 lean = (p - all.box.xy - 0.5 * all.box.zw) / all.frame.y;
  float up = clamp(-n.y * 1.25 + 0.5 * n.z * (-lean.y * 1.6 + 0.36) + 0.16 * n.x, -1.0, 1.0);
  vec3 c = mix(vec3(0.27, 0.11, 0.015), vec3(0.70, 0.39, 0.07), smoothstep(-0.95, -0.25, up));
  c = mix(c, vec3(1.0, 0.74, 0.25), smoothstep(-0.22, 0.12, up));
  c = mix(c, vec3(1.0, 0.93, 0.60), smoothstep(0.24, 0.62, up));
  c += vec3(0.60, 0.56, 0.44) * exp(-(up - 0.70) * (up - 0.70) / 0.016);
  c *= 1.0 - 0.30 * exp(-(up + 0.12) * (up + 0.12) / 0.006);  // The horizon, dark across the middle of each curve.
  return c * (0.94 + 0.12 * noise(p / (0.9 * all.tall)));
}
/** A bar of light that passes over the set gold as the last letter cools, and again every five seconds. */
float sweep(All all, vec2 p) {
  float since = all.t - all.end - 0.55, turn = since - 5.0 * floor(since / 5.0);
  if (since < 0.0 || all.leaving > 0.5) return 0.0;
  float at = (p.x - all.box.x + 0.45 * (p.y - all.box.y)) / (all.box.z + 0.45 * all.box.w), far = at + 0.15 - 1.3 * turn / 1.1;
  return exp(-far * far / 0.0022) + 0.35 * exp(-(far + 0.09) * (far + 0.09) / 0.0004);
}

/** One place on the letters, in gold: what it gives off (hot) apart from what it only reflects. */
void golden(All all, vec2 p, vec4 f, float age, OUT(vec3) own, OUT(vec3) hot) {
  vec2 q = p / all.tall;
  float thick = clamp(f.x / all.nib, 0.0, 1.0), life = all.leaving > 0.5 ? mix(all.dressed > 0.5 ? 0.0 : 0.35, 1.0, smoothstep(0.0, 0.3 * all.end, all.t)) : exp(-age / 0.95);
  // Skin forms first where it is thin and along drifting plates; the seams between them stay hot longest.
  vec2 flow = vec2(clouds(q * 2.6 + vec2(0.0, -0.5 * all.t)), clouds(q * 2.6 + vec2(9.0, 0.35 * all.t)));
  float plates = clouds(q * 5.0 + 1.6 * flow), seam = 1.0 - smoothstep(0.0, 0.16, abs(plates - 0.5));
  float heat = clamp(life * (1.0 + 0.10 * thick) + (seam - 0.42) * 0.62 * life * (1.0 - life) * 2.4 - (1.0 - thick) * 0.22 * (1.0 - life) * life, 0.0, 1.0);
  float liquid = smoothstep(0.15, 0.7, life);
  vec2 ripple = (flow - 0.5) * 1.5 * liquid + vec2(noise(q * 7.0 + 2.0 * all.t) - 0.5, noise(q * 7.0 + 40.0 - 2.0 * all.t) - 0.5) * 0.7 * liquid;
  vec3 n = normalize(vec3(f.yz + ripple, sqrt(max(0.05, 1.0 - dot(f.yz, f.yz)))));
  float cold = 1.0 - smoothstep(0.10, 0.62, heat);
  own = plated(all, p, n) * mix(0.35, 1.0, cold);
  own += vec3(1.0, 0.93, 0.72) * sweep(all, p) * (0.35 + 0.65 * n.z) * cold;
  hot = glowing(heat) * (1.0 - 0.75 * cold) * (0.86 + 0.5 * max(0.0, -n.y) + 0.3 * n.z - 0.25);
}

/** How far a stream has come down and where its tail is, in the frame's pixels from the top. */
vec2 pouring(All all, vec4 r0, vec4 r1) {
  float fall = max(0.05, r1.y - r1.x), down = clamp((all.t - r1.x) / fall, 0.0, 1.0), gone = max(0.0, all.t - r1.z) / (1.2 * fall);
  float full = clamp((all.t - r1.y) / max(0.05, r1.z - r1.y), 0.0, 1.0);
  float surface = r0.w - (r0.w - r0.z) * pow(full, 0.87);  // Where the gold in the letter stands, as title_magic.py fills it.
  return vec2(min(down * down * r0.w, surface), gone * gone * r0.w);
}
vec4 streamDrawn(All all, vec4 r0, vec4 r1, vec4 r2, vec2 p, TEX field) {
  vec2 ends = pouring(all, r0, r1);
  float s = p.y / all.tall, wide = r1.w, seed = r2.y * 40.0;
  float loose = smoothstep(0.0, 2.5, abs(r0.z - p.y) / all.tall);  // It swings more the higher up, and lands where it should.
  float middle = r0.x + wide * (loose * 1.5 * sin(s * 0.9 - all.t * 4.2 + seed) + 0.40 * sin(s * 2.3 - all.t * 8.0 + seed) + 0.20 * sin(s * 5.1 - all.t * 15.0 + seed * 2.0));
  float w = wide * (1.18 - 0.34 * p.y / max(1.0, r0.w)) * (1.0 + 0.20 * sin(s * 3.1 - all.t * 21.0 + seed) + 0.13 * sin(s * 7.0 - all.t * 34.0 + 2.0 * seed));
  float foot = ends.x - p.y;
  w *= smoothstep(-0.2 * wide, 2.2 * wide, foot + (all.t < r1.y ? 0.0 : 6.0 * wide)) * smoothstep(0.0, 5.0 * wide, p.y - ends.y + (ends.y <= 0.0 ? 6.0 * wide : 0.0));
  if (all.t < r1.y) w += 0.75 * wide * exp(-(foot - 1.5 * wide) * (foot - 1.5 * wide) / (1.6 * wide * wide));  // A heavy drop leads.
  if (all.t >= r1.y) w += 1.7 * wide * exp(-max(0.0, foot) / (0.8 * wide)) * (1.0 - smoothstep(r1.z, r1.z + 0.15, all.t));  // It piles up a little where it lands.
  float x = (p.x - middle) / max(w, 0.01), cover = smoothstep(0.0, 1.3 * all.px, w - abs(p.x - middle)) * smoothstep(-0.5 * wide, 0.0, foot);
  if (cover <= 0.0) return vec4(0.0);
  float round = sqrt(max(0.0, 1.0 - x * x)), streak = noise(vec2(x * 2.0 + seed, s * 3.0 - all.t * 16.0));
  vec3 c = glowing(0.66 + 0.30 * round + 0.12 * (streak - 0.5)) * (0.72 + 0.42 * round) + vec3(0.9, 0.8, 0.5) * exp(-(x + 0.35) * (x + 0.35) / 0.02) * 0.55;
  // The gold for a line below passes behind the letters above it.
  if (r2.z > 0.5) { vec4 f = fieldAt(all, field, p); if (p.y < r0.z) cover *= 1.0 - smoothstep(-all.px, all.px, f.x); }
  if (all.opened < 0.5) cover *= smoothstep(0.02 * all.frame.y, 0.16 * all.frame.y, p.y);
  return vec4(c, 1.0) * cover;
}

// ---- Flowers. Each is drawn on -1..1; `soft` is a pixel there.

/** Rings of petals, the outer ones first: how light each point is (x), which ring (y), and whether it is on the flower (z). */
vec3 rings(vec2 q, float many, float petals, float ruffled, float soft, float seed) {
  float r = length(q), a = angleOf(q), light = 0.0, ring = 0.0, on = 0.0;
  for (int i = 0; i < 6; i++) {
    float n = float(i);
    if (n >= many) break;
    float out_ = 1.0 - n / many * 0.94, count = max(3.0, floor(petals * (1.0 - 0.5 * n / many) + 0.5));
    float turn = a * count / 6.2831853 + n * 0.618 + seed * 7.0, one = floor(turn), f = abs(turn - one - 0.5) * 2.0;
    float edge = out_ * (0.985 - ruffled * f * f - 0.05 * dice(vec2(one + 20.0 * n, floor(seed * 900.0))));
    float here = smoothstep(edge + soft, edge - soft, r);
    float deep = clamp((edge - r) / (1.35 / many), 0.0, 1.0);  // 0 at the petal's tip, 1 where the ring above lies on it.
    float shade = (1.0 - 0.62 * deep * deep) * (1.0 - 0.26 * f * f * f) * (0.93 + 0.14 * dice(vec2(one, n + 3.0)));
    light = mix(light, shade, here); ring = mix(ring, n / many, here); on = max(on, here);
  }
  return vec3(light, ring, on);
}
vec4 marigoldDrawn(vec2 q, float soft, float seed) {
  vec3 f = rings(q, 6.0, 15.0, 0.10, soft, seed);
  float kind = step(0.36, seed);  // Some yellow among the orange, as they are strung.
  vec3 tip = mix(vec3(1.0, 0.80, 0.10), vec3(1.0, 0.56, 0.04), kind), base = mix(vec3(0.86, 0.42, 0.0), vec3(0.74, 0.17, 0.0), kind);
  vec3 c = mix(base, tip, smoothstep(0.35, 1.0, f.x)) * (0.72 + 0.36 * f.x);
  return vec4(c, f.z);
}
vec4 roseDrawn(vec2 q, float soft, float seed) {
  vec3 f = rings(q, 5.0, 5.4, 0.13, soft, seed);
  float kind = step(0.30, seed);
  vec3 tip = mix(vec3(1.0, 0.50, 0.60), vec3(0.90, 0.09, 0.15), kind), base = mix(vec3(0.66, 0.13, 0.27), vec3(0.30, 0.0, 0.035), kind);
  vec3 c = mix(base, tip, smoothstep(0.38, 0.98, f.x));
  c += vec3(0.30, 0.16, 0.16) * smoothstep(0.93, 1.0, f.x) * (1.0 - f.y);  // Light along the lip of each petal.
  return vec4(c * (1.0 - 0.25 * f.y), f.z);
}
vec4 jasmineDrawn(vec2 q, float soft, float seed) {
  float r = length(q), a = angleOf(q) * 6.0 / 6.2831853 + seed * 3.0, one = floor(a), f = (a - one - 0.5) * 2.0;
  float edge = 0.97 * pow(max(0.0, 1.0 - f * f), 0.55) * (0.92 + 0.08 * dice(vec2(one, floor(seed * 900.0))));
  edge = max(edge, 0.24);
  float on = smoothstep(edge + soft, edge - soft, r), deep = smoothstep(0.75, 0.05, r);
  vec3 c = mix(vec3(1.0, 0.995, 0.97), vec3(0.84, 0.88, 0.78), 0.85 * deep) * (0.94 + 0.10 * f) * (1.0 - 0.18 * abs(f) * abs(f));
  c = mix(c, vec3(0.90, 0.80, 0.36), smoothstep(0.17, 0.08, r));
  return vec4(c, on);
}
vec4 petalDrawn(float kind, vec2 q, float soft, float seed) {
  float y = q.y * 0.5 + 0.5, slim = kind > 3.5 ? 0.42 : kind > 2.5 ? 0.86 : 0.52;  // y: 0 where it grew, 1 at its tip.
  float w = slim * sqrt(max(0.0, sin(3.14159 * pow(clamp(y, 0.0, 1.0), 0.72)))) , on = smoothstep(soft, -soft, abs(q.x) - w) * step(abs(q.y), 1.0);
  float fold = 0.82 + 0.26 * q.x / max(w, 0.05) * (seed > 0.5 ? 1.0 : -1.0), vein = 0.95 + 0.05 * cos(q.x * 26.0);
  vec3 tip = kind > 3.5 ? vec3(1.0, 1.0, 0.97) : kind > 2.5 ? mix(vec3(1.0, 0.42, 0.52), vec3(0.88, 0.07, 0.13), step(0.3, seed)) : mix(vec3(1.0, 0.80, 0.10), vec3(1.0, 0.52, 0.03), step(0.36, seed));
  vec3 base = kind > 3.5 ? vec3(0.78, 0.84, 0.70) : tip * (kind > 2.5 ? vec3(0.50, 0.3, 0.3) : vec3(0.82, 0.45, 0.2));
  return vec4(mix(base, tip, smoothstep(0.0, 0.65, y)) * fold * vein, on);
}
vec4 flowerDrawn(float kind, vec2 q, float soft, float seed) {
  if (kind > 3.5) return jasmineDrawn(q, soft, seed);
  return kind > 2.5 ? roseDrawn(q, soft, seed) : marigoldDrawn(q, soft, seed);
}
/** Where a flower is: x, y, its size and its turn; and how much it is seen (x), how flat it tumbles (y), how far off it is (z). */
void flying(All all, vec4 r0, vec4 r1, vec4 r2, OUT(vec4) at, OUT(vec3) more) {
  float seed = r1.z, age = all.leaving > 0.5 ? 1.0 - (all.t - r1.x) / r1.y : (all.t - r1.x + r1.y) / r1.y;
  float e = clamp(age, 0.0, 1.0), off = pow(1.0 - e, all.leaving > 0.5 ? 1.9 : 1.55), since = max(0.0, all.t - r1.x);
  vec2 away = turned(r2.yz * off, r2.w * 1.7 * off) + vec2(sin(e * 7.0 + seed * 30.0), cos(e * 6.0 + seed * 50.0)) * 0.05 * all.frame.y * off * (1.0 - off) * 4.0;
  float settle = all.leaving > 0.5 || age < 1.0 ? 0.0 : exp(-since * 8.0) * cos(since * 24.0);
  float breeze = 0.05 * sin(all.t * 1.5 + r0.x * 0.012 + seed * 2.0);
  at = vec4(r0.xy + away, r0.z * (1.0 + 1.5 * off * (0.4 + seed)) * (1.0 + 0.14 * settle), r0.w + (seed - 0.5) * 16.0 * off + (off > 0.0 ? 0.0 : breeze));
  more = vec3(age <= 0.0 ? 0.0 : all.leaving > 0.5 ? smoothstep(0.0, 0.25, age) : smoothstep(0.0, 0.16, age), off > 0.0 ? mix(1.0, 0.25 + 0.75 * abs(cos(e * 9.0 + seed * 20.0)), smoothstep(0.0, 0.10, off)) : 1.0, off);
}
/** Where a loose petal is, and its turn. */
vec4 drifting(All all, vec4 r0, vec4 r1, vec4 r2) {
  float age = all.t - r1.x, seed = r1.w * 60.0;
  vec2 at = r0.xy + r0.zw * age + vec2(sin(age * 2.3 + seed) * 0.9, 0.45 * cos(age * 4.6 + 2.0 * seed)) * r1.z * (r2.y > 0.5 ? 1.6 : 2.6) * min(1.0, age * 1.5);
  return vec4(at, seed + age * 1.7 * (r1.w > 0.5 ? 1.0 : -1.0), 0.3 + 0.7 * abs(cos(age * 3.1 + seed)));
}

// ---- Bits

/** Where a drop, an ember or a spark is, and how fast (zw). */
vec4 thrown(All all, vec4 r0, vec4 r1, float kind) {
  float age = max(0.0, all.t - r1.x), drag = kind < 1.5 ? 0.5 : kind < 2.5 ? 0.7 : 2.4, fall = (kind < 1.5 ? 1150.0 : kind < 2.5 ? -14.0 : 760.0) * all.unit, slow = exp(-drag * age);
  vec2 v = r0.zw * slow + vec2(0.0, fall * age), at = r0.xy + r0.zw * (1.0 - slow) / drag + vec2(0.0, 0.5 * fall * age * age);
  if (kind > 1.5 && kind < 2.5) at.x += sin(age * 3.0 + r1.w * 40.0) * 7.0 * all.unit;
  return vec4(at, v);
}
/** What a bolt's light is worth now: it strikes, catches again twice, and is gone. */
float struck(float since) { return since < 0.0 ? 0.0 : 1.35 * exp(-since / 0.055) + step(0.09, since) * 0.95 * exp(-(since - 0.09) / 0.06) + step(0.21, since) * 0.6 * exp(-(since - 0.21) / 0.09); }

/** A corner (0..1 each way) of the piece of the frame one bit is drawn on, and whether it is drawn now (z). */
vec3 bitAt(All all, vec4 r0, vec4 r1, vec4 r2, vec2 corner) {
  float kind = r2.x, age = all.t - r1.x;
  vec2 from = vec2(0.0), to = vec2(0.0);
  bool seen = false, over = kind > 5.5 && kind < 7.5;  // Flowers in two turns: those that lie still, then those in the air over them.
  if (kind < 0.5) {
    vec2 ends = pouring(all, r0, r1);
    seen = age > 0.0 && ends.y < ends.x && all.stage < 0.5;
    from = vec2(r0.x - 5.0 * r1.w, max(0.0, ends.y - r1.w)); to = vec2(r0.x + 5.0 * r1.w, ends.x + r1.w);
  } else if (kind < 2.5 || (kind > 4.5 && kind < 5.5)) {
    vec4 at = thrown(all, r0, r1, kind);
    float room = r1.z * (kind < 1.5 ? 2.0 : 6.0) + 0.03 * length(at.zw);
    seen = age >= 0.0 && age < r1.y && all.stage < 0.5; from = at.xy - room; to = at.xy + room;
  } else if (kind < 3.5) {
    seen = age >= 0.0 && age < r1.y && all.stage < 0.5; from = r0.xy - r1.z; to = r0.xy + r1.z;
  } else if (kind < 4.5) {
    float room = 13.0 * r1.z;
    seen = age >= 0.0 && struck(all.t - r1.y) + step(all.t, r1.y) > 0.004 && all.stage < 0.5; from = min(r0.xy, r0.zw) - room; to = max(r0.xy, r0.zw) + room;
  } else if (kind < 6.5) {
    vec4 at; vec3 more;
    flying(all, r0, r1, r2, at, more);
    seen = more.x > 0.0 && (more.z > 0.0) == (all.stage > 0.5);
    from = at.xy - 1.45 * at.z; to = at.xy + 1.45 * at.z;
  } else if (kind > 9.5) {  // A board, or where a word's paint goes on it.
    seen = all.stage < 0.5; from = r0.xy - 2.0 * all.px; to = r0.zw + 2.0 * all.px;
  } else if (kind > 8.5) {
    seen = (age >= 0.0 || all.leaving > 0.5) && all.stage < 0.5; from = r0.xy - 1.6 * r1.z; to = r0.xy + 1.6 * r1.z;
  } else if (kind > 7.5) {
    seen = age > 0.0 && all.stage < 0.5; from = min(r0.xy, r0.zw) - 1.3 * r1.z; to = max(r0.xy, r0.zw) + 1.3 * r1.z;
    if (all.leaving > 0.5) seen = age < r1.y && all.stage < 0.5;  // There until it is wiped away.
  } else {
    vec4 at = drifting(all, r0, r1, r2);
    seen = age >= 0.0 && age < r1.y && all.stage > 0.5; from = at.xy - 1.5 * r1.z; to = at.xy + 1.5 * r1.z;
  }
  if (!over && all.stage > 0.5) seen = false;
  return vec3(mix(from, to, corner), seen ? 1.0 : 0.0);
}

/** A brush's stroke behind the words: its bristles leave lines, start and end raggedly, and run dry towards the end. */
vec4 strokeDrawn(All all, vec4 r0, vec4 r1, vec4 r2, vec2 p) {
  vec2 e = r0.zw - r0.xy, o = p - r0.xy; float len = max(length(e), 1.0); vec2 u = e / len;
  float s = dot(o, u) / r1.z, whole = len / r1.z, d = (o.y * u.x - o.x * u.y) / r1.z, luck = 60.0 * r1.w;  // Both in half widths of the brush.
  float at = clamp(s / whole, 0.0, 1.0), q = clamp((all.t - r1.x) / r1.y, 0.0, 1.0), soft = 1.2 * all.px / r1.z;
  d += r2.z * 4.0 * at * (1.0 - at);
  float thick = noise(vec2(d * 5.0 + luck, 0.22 * s + luck)), fine = noise(vec2(d * 24.0 + luck, 0.30 * s + 3.0 * luck)), hair = 0.6 * thick + 0.4 * fine;
  float begins = 0.05 + 0.42 * hair, ends = whole - 0.04 - 0.62 * (1.0 - hair), front = (1.0 - (1.0 - q) * (1.0 - q)) * (whole + 0.6) - 0.5 * hair;
  float width = 0.96 - 0.10 * noise(vec2(1.1 * s + luck, step(0.0, d) * 9.0 + luck)) - 0.22 * exp(-3.0 * max(0.0, s)) - 0.10 * smoothstep(0.6, 1.0, at);
  float here = smoothstep(width + soft, width - soft, abs(d)) * smoothstep(begins - soft, begins + 0.05 + soft, s) * smoothstep(ends + soft, ends - 0.05 - soft, s);
  here *= all.leaving > 0.5 ? smoothstep(front - 0.04 - soft, front + soft, s) : smoothstep(front + soft, front - 0.06 - soft, s);
  float dry = smoothstep(0.62, 1.0, at) * 0.52 + 0.20 * smoothstep(0.55, 1.0, abs(d));  // Where the brush leaves gaps.
  here *= smoothstep(dry - 0.10, dry + 0.05, 0.35 * thick + 0.65 * fine + 0.10);
  vec3 c = all.strike.xyz * (0.90 + 0.24 * (fine - 0.5) + 0.12 * (thick - 0.5) - 0.10 * d);
  c *= 1.0 - 0.16 * smoothstep(0.16, 0.0, width - abs(d));  // Paint gathers at the rim, and is wet where the brush is now.
  if (all.leaving < 0.5) c += 0.16 * exp(-6.0 * abs(front - s)) * (1.0 - q);
  return vec4(clamp(c, vec3(0.0), vec3(1.0)), 1.0) * here;
}
/** A drop that flew off the brush and stays where it fell. */
vec4 splashDrawn(All all, vec4 r0, vec4 r1, vec2 p) {
  vec2 o = turned(p - r0.xy, 6.283 * r1.w); float age = all.t - r1.x, soft = 1.2 * all.px / r1.z;
  float far = length(o * vec2(1.0, 0.8 + 0.4 * r1.w)) / r1.z + 0.16 * noise(o / r1.z * 1.7 + 40.0 * r1.w), grown = smoothstep(0.0, 1.0, age / r1.y);
  float here = all.leaving > 0.5 ? 1.0 - grown : smoothstep(grown + soft, grown - soft, far) * step(0.01, grown);
  if (all.leaving > 0.5) here *= smoothstep(1.0 + soft, 1.0 - soft, far);
  return vec4(all.strike.xyz * (0.96 - 0.10 * o.y / r1.z), 1.0) * here;
}

/** Where a board is: straight planks cut by hand, so no edge is quite true. Its wood is painted in `wooden`. */
vec4 boardDrawn(All all, vec4 r0, vec4 r1, vec4 r2, vec2 p) {
  float rough = 0.05 * all.tall, luck = 40.0 * r1.w + 7.0 * r2.y;
  vec2 q = p + rough * (vec2(noise(vec2(p.y / (0.9 * all.tall), luck)), noise(vec2(p.x / (1.6 * all.tall), luck + 5.0))) - 0.5);
  vec2 far = abs(q - 0.5 * (r0.xy + r0.zw)) - 0.5 * (r0.zw - r0.xy) + r1.z;
  float out_ = length(max(far, vec2(0.0))) + min(max(far.x, far.y), 0.0) - r1.z;
  return vec4(0.0, 0.0, 0.0, 1.0) * smoothstep(0.7 * all.px, -0.7 * all.px, out_);
}

/** One bit at a point of the frame: its colour times how solid it is, and how solid. Light alone is not solid at all. */
vec4 bitDrawn(All all, vec4 r0, vec4 r1, vec4 r2, vec2 p, TEX field) {
  float kind = r2.x, age = all.t - r1.x;
  if (kind < 0.5) return streamDrawn(all, r0, r1, r2, p, field);
  if (kind < 2.5 || (kind > 4.5 && kind < 5.5)) {
    vec4 at = thrown(all, r0, r1, kind);
    float q = clamp(age / r1.y, 0.0, 1.0), fast = length(at.zw);
    vec2 u = fast > 1e-3 ? at.zw / fast : vec2(1.0, 0.0), o = p - at.xy;
    float s = dot(o, u), d = o.y * u.x - o.x * u.y;
    if (kind < 1.5) {  // A drop of gold, drawn out by its speed, cooling as it goes.
      float size = r1.z * (1.0 - 0.45 * q), far = length(vec2(s / (1.0 + min(1.2, 0.0016 * fast / all.unit)), d)) / size, on = smoothstep(1.0, 1.0 - 1.4 * all.px / size, far);
      float round = sqrt(max(0.0, 1.0 - far * far));
      vec3 c = mix(plated(all, p, normalize(vec3(o / size, 0.35 + round))), glowing(1.0 - 0.45 * q) * (0.6 + 0.5 * round), smoothstep(0.95, 0.35, q));
      return vec4(c, 1.0) * on * smoothstep(1.0, 0.86, q);
    }
    float long_ = kind > 4.5 ? min(0.016 * fast, 15.0 * all.unit) : 0.0, a = max(0.0, abs(s) - 0.5 * long_), d2 = (a * a + d * d) / (r1.z * r1.z);
    float shine = pow(1.0 - q, 1.2) * (kind < 2.5 ? smoothstep(0.0, 0.1, q) * (0.7 + 0.3 * sin(age * 17.0 + r1.w * 60.0)) : 1.5);
    vec3 c = kind < 2.5 ? mix(vec3(1.0, 0.30, 0.03), vec3(1.0, 0.72, 0.24), 1.0 - q) : mix(vec3(0.30, 0.48, 1.0), vec3(0.92, 0.97, 1.0), 1.0 - q);
    return vec4(c * shine * (1.6 * exp(-d2) + 0.18 * exp(-d2 / 9.0)), 0.0);
  }
  if (kind < 3.5) {  // A star where the gold catches the light.
    float q = age / r1.y, shine = pow(sin(3.14159 * clamp(q, 0.0, 1.0)), 2.0);
    vec2 o = turned(p - r0.xy, 0.25 * (q - 0.5)); float reach = r1.z * (0.5 + 0.5 * shine), thin = 1.2 * all.unit;
    float rays = exp(-abs(o.x) / (0.17 * reach) - o.y * o.y / (thin * thin)) + exp(-abs(o.y) / (0.17 * reach) - o.x * o.x / (thin * thin));
    return vec4(vec3(1.0, 0.92, 0.70) * shine * (rays + 1.2 * exp(-dot(o, o) / (6.0 * thin * thin)) + 0.10 * exp(-length(o) / (0.16 * reach))) * smoothstep(r1.z, 0.6 * r1.z, length(p - r0.xy)), 0.0);
  }
  if (kind < 4.5) {
    float since = all.t - r1.y, bright = r1.w * max(struck(since), since < 0.0 ? 0.45 : 0.0);
    bright *= 0.82 + 0.36 * dice(vec2(floor(all.t * 40.0), r2.z));  // It trembles.
    vec2 e = r0.zw - r0.xy, o = p - r0.xy; float len = length(e); vec2 u = len > 1e-4 ? e / len : vec2(1.0, 0.0);
    float s = dot(o, u), d = o.y * u.x - o.x * u.y, core = r1.z * (0.55 + 0.45 * min(1.0, bright)), near = 3.4 * r1.z, wide = 5.2 * r1.z;
    vec3 c = vec3(0.90, 0.95, 1.0) * 2.3 * exp(-d * d / (core * core)) * 0.5 * (erfOf(s / core) - erfOf((s - len) / core))
           + vec3(0.30, 0.45, 1.0) * 0.62 * exp(-d * d / (near * near)) * 0.5 * (erfOf(s / near) - erfOf((s - len) / near))
           + vec3(0.22, 0.22, 0.95) * 0.20 * exp(-d * d / (wide * wide)) * 0.5 * (erfOf(s / wide) - erfOf((s - len) / wide));
    return vec4(c * bright * (all.opened < 0.5 ? smoothstep(0.0, 0.16 * all.frame.y, p.y) : 1.0), 0.0);
  }
  if (kind < 6.5) {
    vec4 at; vec3 more;
    flying(all, r0, r1, r2, at, more);
    vec2 o = p - at.xy, q = turned(o, -at.w) / at.z, dark = o / at.z - vec2(0.10, 0.22) * (1.0 + 2.0 * more.z);
    q.y /= max(0.25, more.y);
    float soft = clamp(1.1 * all.px / at.z, 0.02, 0.5) + 0.28 * smoothstep(0.35, 1.0, more.z);  // Near the lens it is out of focus.
    vec4 f = flowerDrawn(all.kind, q, soft, r1.z);
    f.rgb *= 1.0 - 0.10 * (o.x + o.y) / at.z;  // The light comes from the upper left.
    float shade = 0.34 * smoothstep(1.35, 0.55, length(dark)) * (1.0 - smoothstep(0.0, 0.25, more.z)), alpha = f.a + shade * (1.0 - f.a);
    return vec4(f.rgb * f.a, alpha) * more.x;
  }
  if (kind > 10.5) return vec4(0.2 + 0.8 * vec3(r1.zw, r2.y), 0.0) * step(r0.x, p.x) * step(p.x, r0.z);  // Only its colour: how far it has got is in the field.
  if (kind > 9.5) return boardDrawn(all, r0, r1, r2, p);
  if (kind > 8.5) return splashDrawn(all, r0, r1, p);
  if (kind > 7.5) return strokeDrawn(all, r0, r1, r2, p);
  vec4 at = drifting(all, r0, r1, r2);
  float q = age / r1.y, far = smoothstep(9.0 * all.unit, 24.0 * all.unit, r1.z);
  vec2 o = turned(p - at.xy, -at.z) / r1.z;
  o.x /= at.w;
  vec4 f = petalDrawn(all.kind, o, clamp(1.1 * all.px / r1.z, 0.03, 0.6) + 0.2 * far, r1.w);
  return vec4(f.rgb, 1.0) * f.a * smoothstep(0.0, 0.12, q) * smoothstep(1.0, 0.75, q);
}

// ---- The whole title

/** How much of a point has been reached by gold (its liquid edge waves until it is full). */
float poured(All all, vec2 p, vec4 f) {
  float filling = 1.0 - smoothstep(all.end * 0.9, all.end + 0.5, all.t), wave = sin(p.x / all.tall * 15.0 + all.t * 12.0) * 0.5 + sin(p.x / all.tall * 27.0 - all.t * 17.0) * 0.3;
  float since = all.t - f.w + 0.030 * wave * filling;
  return all.leaving > 0.5 ? 1.0 - smoothstep(0.0, 0.03, since) : smoothstep(0.0, 0.02, since) * step(0.0001, all.t);
}
/** Electricity running round the letters: thin lines that keep a changing distance from their edge, in patches. */
float crackling(All all, vec2 p, float out_) {
  float total = 0.0, beat = floor(all.t * 15.0);
  if (out_ < -0.8 * all.nib || out_ > 5.0 * all.nib + 0.3 * all.tall) return 0.0;
  for (int i = 0; i < 3; i++) {
    float n = float(i); vec2 q = p / all.tall;
    float far = (clouds(q * (3.2 + 1.3 * n) + vec2(7.0 * n + 3.1 * beat, 5.3 * beat - 11.0 * n)) - 0.5) * (1.3 * all.nib + 0.16 * all.tall) + 0.10 * all.nib;
    float patches = smoothstep(0.54, 0.70, noise(q * (0.8 + 0.3 * n) + vec2(0.9 * floor(all.t * 5.0) + 31.0 * n, 13.0 * n)));
    float d = (out_ - far) / (1.15 * all.unit);
    total += patches * (exp(-d * d) + 0.16 * exp(-d * d / 26.0));
  }
  return total;
}
/** How strong it is: wild as the words are struck, then only now and then. */
float charged(All all) {
  if (all.leaving > 0.5) return smoothstep(0.0, 0.2 * all.end, all.t) * (1.0 - smoothstep(0.55 * all.end, 0.95 * all.end, all.t)) * 1.2;
  float since = all.t - all.strike.x, now = all.t * 0.55, rest = 0.30 + 0.55 * smoothstep(0.62, 0.85, noise(vec2(now * 2.0, 4.0)));
  return smoothstep(0.0, 0.1, all.t) * mix(0.55, rest + 1.25 * exp(-max(0.0, since) / 0.5), smoothstep(-0.05, 0.02, since));
}

/** Lightning in the title's own colour (title_magic.kind_of): the colour, and how far a letter struck `age` ago has turned to it. */
vec3 hued(All all) { return clamp(abs(fract(vec3((all.kind - 1.01) / 0.48) + vec3(0.0, 2.0 / 3.0, 1.0 / 3.0)) * 6.0 - 3.0) - 1.0, vec3(0.0), vec3(1.0)); }
float turning(All all, float age) { return step(1.005, all.kind) * step(all.kind, 1.5) * (all.leaving > 0.5 ? 1.0 : smoothstep(0.12, 0.85, age)); }
/** One of lightning's own blues, turned to the title's colour by `much`. */
vec3 charge(All all, vec3 cool, float much) { return mix(cool, (hued(all) + 0.10) * most(cool), much); }

/** The letters at a point: the title's own picture turned to what it is made of. `own` is solid; `hot` is light it gives off. */
void lettered(All all, vec2 p, vec4 words, vec4 f, OUT(vec4) own, OUT(vec3) hot) {
  float ink = smoothstep(-0.55 * all.px, 0.55 * all.px, f.x), age = all.t - f.w;
  vec3 plain = words.a > 0.0 ? words.rgb / words.a : vec3(0.0);
  hot = vec3(0.0);
  if (all.kind < 0.5) {
    float here = poured(all, p, f);
    vec3 set_, glow;
    golden(all, p, f, max(0.0, age), set_, glow);
    float dress = all.leaving > 0.5 && all.dressed < 0.5 ? smoothstep(0.0, 0.3 * all.end, all.t) : 1.0;
    float rim = smoothstep(-2.4 * all.unit - all.px, -0.4 * all.px, f.x) * dress;  // A dark seam where the mould was, in place of the letters' own colour.
    vec4 under = vec4(mix(plain, vec3(0.20, 0.085, 0.01), rim), words.a);
    float later = all.leaving > 0.5 ? here : smoothstep(0.0, 0.5, age);  // The letters' own shadow follows the gold, with no edge of its own.
    own = vec4(under.rgb * under.a, under.a) * mix(later, here, rim);
    own = mix(own, vec4(mix(plain, min(set_, vec3(1.0)), dress), 1.0) * here, ink);
    hot = glow * ink * here * dress;
  } else if (all.kind < 1.5) {
    float cover = all.leaving > 0.5 ? 1.0 - smoothstep(0.0, 0.10 * all.end, age) : smoothstep(0.0, 0.025, age), heat = exp(-max(0.0, age) / (all.leaving > 0.5 ? 0.06 : 0.42)) * step(0.0, age);
    float into = clamp(f.x / all.nib, 0.0, 1.0), still = all.leaving > 0.5 && all.dressed < 0.5 ? smoothstep(0.0, 0.2 * all.end, all.t) : 1.0;
    float edge = exp(-into * into / 0.10), pulse = 0.85 + 0.15 * sin(all.t * 2.1) + 0.25 * (dice(vec2(floor(all.t * 24.0), 9.0)) - 0.5) * charged(all);
    float much = turning(all, age);
    pulse *= 1.0 + much * 0.35 * sin(all.t * 4.4);  // Turned, they glow and dim like embers.
    vec3 c = mix(plain, vec3(0.92, 0.97, 1.0), max(heat, 0.18 * still * (1.0 - much)) * step(0.12, most(plain)));
    c = mix(c, mix(vec3(0.42, 0.62, 1.0), min(hued(all) + 0.28, vec3(1.0)), much), 0.75 * edge * still * step(0.12, most(plain)) * (1.0 - heat));
    own = vec4(c * words.a, words.a) * cover;
    hot = (vec3(0.75, 0.86, 1.0) * 1.5 * heat + charge(all, vec3(0.16, 0.30, 1.0), much) * (0.55 + 0.5 * edge) * pulse * still) * ink * cover;
  } else if (all.kind > 4.5) {  // Painted: the letters as they are, left behind by the brush as it passes.
    own = words * (all.leaving > 0.5 ? 1.0 - smoothstep(-0.02, 0.05, age) : smoothstep(-0.01, 0.06, age));
  } else {
    // Under the flowers the words are dark leaves, so the shape of every letter holds.
    vec3 leaf = all.kind > 3.5 ? vec3(0.05, 0.19, 0.08) : all.kind > 2.5 ? vec3(0.07, 0.15, 0.05) : vec3(0.10, 0.20, 0.03);
    leaf *= 0.45 + 1.1 * clouds(p / (0.45 * all.nib));
    float cover = all.leaving > 0.5 ? 1.0 - smoothstep(-0.05, 0.16, age) : smoothstep(-0.12, 0.22, age), dress = all.leaving > 0.5 && all.dressed < 0.5 ? smoothstep(0.0, 0.2 * all.end, all.t) : 1.0;
    own = vec4(mix(plain, leaf, smoothstep(0.10, 0.5, most(plain)) * dress) * words.a, words.a) * cover * mix(0.62, 1.0, smoothstep(-2.0 * all.unit, 0.0, f.x));
  }
}

/** What shines, before it is softened. */
vec4 lit(All all, vec2 p, TEX words, TEX field, TEX air) {
  if (all.kind > 1.5) return vec4(0.0);
  vec4 f = fieldAt(all, field, p), own, bits = SEE(air, SPOT(p / all.frame)); vec3 hot;
  lettered(all, p, WORDS(words, SPOT(p / all.frame)), f, own, hot);
  vec3 c = hot * (1.0 - bits.a);
  if (all.kind < 0.5) c += max(bits.rgb - 0.55, vec3(0.0)) * 1.1;
  else c += bits.rgb + charge(all, vec3(0.45, 0.62, 1.0), turning(all, all.t - f.w)) * 1.3 * crackling(all, p, -f.x) * charged(all);
  return vec4(c, 1.0);
}
/** Softened along `step` (in 0..1 of the picture), out to about three of them each way. */
vec4 softened(TEX from, vec2 uv, vec2 step_) {
  vec3 total = vec3(0.0); float whole = 0.0;
  for (int i = -10; i <= 10; i++) { float at = float(i) * 0.3, w = exp(-0.5 * at * at); total += w * SEE(from, uv + at * step_).rgb; whole += w; }
  return vec4(total / whole, 1.0);
}
vec3 eased(vec3 c) { vec3 over = max(c - 0.78, vec3(0.0)); return min(c, vec3(0.78)) + 0.22 * (1.0 - exp(-over / 0.22)); }  // Bright light rolls off instead of clipping.

/** The board is set down in five poses and taken up in three, twelve a second: how far off it is held, its turn, how much of it shows. */
vec3 held(All all) {
  if (all.leaving > 0.5) {
    float n = floor(3.0 * all.t / max(all.end, 0.01));
    return n < 0.5 ? vec3(-0.010, 0.0, 0.85) : n < 1.5 ? vec3(-0.020, 0.0, 0.55) : n < 2.5 ? vec3(-0.030, 0.0, 0.22) : vec3(0.0);
  }
  float n = floor(all.t * 12.0 + 0.001);
  return n < 0.5 ? vec3(0.050, -0.050, 0.55) : n < 1.5 ? vec3(0.020, 0.026, 1.0) : n < 2.5 ? vec3(-0.006, -0.014, 1.0) : n < 3.5 ? vec3(0.003, 0.007, 1.0) : vec3(0.0, 0.0, 1.0);
}
/** Pale wood you can just see through, with the letters carved in it and filled with thick paint. */
vec4 wooden(All all, vec2 p, TEX field, TEX air) {
  vec3 pose = held(all);
  vec2 middle = all.box.xy + 0.5 * all.box.zw, q = middle + turned(p - middle, -pose.y) - vec2(0.0, pose.x * all.frame.y);
  float u = max(all.unit, 0.025 * all.tall), thick = 0.10 * all.tall;
  vec4 here = SEE(air, SPOT(q / all.frame));
  float board = here.a, side = SEE(air, SPOT((q - vec2(0.0, thick)) / all.frame)).a, shade = 0.0;
  for (int i = 0; i < 12; i++) {  // Its shadow on whatever is behind.
    float a = 2.4 * float(i), far = 0.30 * all.tall * sqrt((float(i) + 0.5) / 12.0);
    shade += SEE(air, SPOT((q - vec2(0.0, 0.24 * all.tall) + far * vec2(cos(a), sin(a))) / all.frame)).a / 12.0;
  }
  vec2 g = q / all.tall;
  float bend = noise(g * vec2(0.35, 1.3)), lines = noise(vec2(0.55 * g.x + 3.0 * bend, 15.0 * g.y + 2.5 * bend)), fine = noise(vec2(1.4 * g.x, 46.0 * g.y));
  vec3 wood = mix(vec3(0.93, 0.87, 0.76), vec3(0.80, 0.71, 0.57), 0.55 * smoothstep(0.35, 0.85, lines) + 0.18 * fine);
  float up = SEE(air, SPOT((q - vec2(0.0, 1.8 * u)) / all.frame)).a, down = SEE(air, SPOT((q + vec2(0.0, 1.8 * u)) / all.frame)).a;
  vec3 face = wood * (1.0 + 0.16 * (1.0 - up) - 0.20 * (1.0 - down));
  vec4 f = fieldAt(all, field, q);
  float ink = smoothstep(-0.6 * all.px, 0.6 * all.px, f.x), edge = smoothstep(-2.2 * u, 0.0, f.x) * (1.0 - ink), light = dot(f.yz, vec2(-0.45, -0.89));
  face *= 1.0 + 0.10 * edge * clamp(-2.0 * light + 0.4, -1.0, 1.0);
  // Unpainted, the letters are hollows: dark where the wood hangs over them, paler at the foot.
  vec3 carved = wood * vec3(0.42, 0.38, 0.36) * (1.0 - 0.45 * clamp(light, -1.0, 1.0));
  vec3 paint = clamp((here.rgb - 0.2) / 0.8, vec3(0.0), vec3(1.0));
  float brushed = 0.6 * noise(vec2(q.x / (0.5 * all.nib), q.y / (0.12 * all.nib))) + 0.4 * noise(q / (0.35 * all.nib));
  vec3 wet = paint * (0.84 + 0.18 * brushed) * (1.0 + 0.26 * clamp(light, -1.0, 1.0)) + 0.22 * pow(clamp(light, 0.0, 1.0), 6.0);
  float age = all.t - f.w + 0.05 * (brushed - 0.5), done = all.leaving > 0.5 ? 1.0 : smoothstep(0.0, 0.03, age);
  vec3 letter = mix(carved, wet, done * step(0.15, most(here.rgb)));
  vec4 c = vec4(mix(face, letter, ink), 1.0) * mix(0.78, 1.0, max(ink, 0.6 * edge)) * board;
  vec4 below = vec4(wood * 0.50, 1.0) * 0.92 * side * (1.0 - board);
  c += below;
  c += vec4(vec3(0.05, 0.03, 0.02), 1.0) * 0.40 * shade * (1.0 - c.a) * (1.0 - board);
  return vec4(min(c.rgb, vec3(c.a)), c.a) * pose.z;
}

/** Written by hand: each letter comes along its own strokes, the ink wet and bright where the pen has just been, and dries
 * to the title's own colour. Going, the words leave from the first to the last: they come apart like dust on a light wind. */
vec4 inked(All all, vec2 p, TEX words, TEX field, TEX air) {
  vec4 f = fieldAt(all, field, p), bits = SEE(air, SPOT(p / all.frame));
  vec2 q = p, facing = f.yz;
  float fell = 0.0, came = f.w, left = 1.0;
  if (all.leaving > 0.5) {  // The field holds when it goes, and when it was written: the last words may still be coming.
    float takes = min(0.42 * all.end, 0.6), gone = 0.42 * max(all.t - f.w, 0.0) / max(takes, 0.01);
    q = p - all.tall * vec2(2.6, -1.1) * gone * gone - all.tall * 0.7 * gone * (vec2(noise(p / (0.55 * all.tall)), noise(p / (0.55 * all.tall) + 17.0)) - 0.5);
    f = fieldAt(all, field, q); came = f.y; facing = vec2(0.0);
    fell = clamp((all.t - f.w) / max(takes, 0.01), 0.0, 1.0);
    float grain = 0.65 * noise(q / (0.20 * all.tall)) + 0.35 * noise(q / (0.07 * all.tall) + 9.0);
    left = (1.0 - smoothstep(grain * 0.55, grain * 0.55 + 0.45, fell)) * (1.0 - fell * fell);
  }
  vec4 seen = WORDS(words, SPOT(q / all.frame));
  float age = all.t - came, ink = smoothstep(-0.55 * all.px, 0.55 * all.px, f.x), since = max(age, 0.0), here = smoothstep(-0.008, 0.03, age);
  float wet = exp(-since / 0.55) * ink, light = clamp(dot(facing, vec2(-0.45, -0.89)), 0.0, 1.0);
  vec3 plain = seen.a > 0.0 ? seen.rgb / seen.a : vec3(0.0), fresh = min(all.strike.xyz * (1.0 + 0.25 * light) + 0.35 * exp(-since / 0.07), vec3(1.0));
  plain = mix(plain, min(all.strike.xyz + 0.25, vec3(1.0)), 0.8 * smoothstep(0.0, 0.5, fell) * ink);  // Lit as they go.
  vec4 own = vec4(mix(plain, fresh, wet) * seen.a, seen.a) * mix(smoothstep(0.0, 0.30, age) * (1.0 - smoothstep(0.0, 0.28, fell)), here * left, ink);  // A shadow comes up softly behind, and is gone first, or the crumbs look burnt.
  float tip = 0.75 * here * exp(-since / 0.09) * exp(min(f.x, 0.0) / (0.11 * all.tall)) * (1.0 - ink) * left;  // The pen's own light on what is round it.
  own = vec4(own.rgb + all.strike.xyz * tip, clamp(max(own.a, tip), 0.0, 1.0));
  return own * (1.0 - bits.a) + bits;
}

/** The title: its colour times how solid it is, and how solid. */
vec4 finished(All all, vec2 p, TEX words, TEX field, TEX air, TEX near, TEX wide) {
  if (all.kind > 6.5) return inked(all, p, words, field, air);
  if (all.kind > 5.5) return wooden(all, p, field, air);
  vec2 uv = SPOT(p / all.frame);
  vec4 f = fieldAt(all, field, p), own, bits = SEE(air, uv); vec3 hot;
  lettered(all, p, WORDS(words, uv), f, own, hot);
  if (all.kind > 4.5) return own + bits * (1.0 - own.a);
  vec3 light = hot, c;
  if (all.kind > 1.5) light = vec3(0.0);
  else {
    vec3 soft = SEE(near, uv).rgb, far = SEE(wide, uv).rgb;
    if (all.kind < 0.5) light += soft * vec3(0.62, 0.42, 0.26) + far * vec3(0.85, 0.42, 0.16);
    else {
      float much = turning(all, all.t - f.w);
      light += mix(vec3(0.80, 0.90, 1.0), min(hued(all) + 0.35, vec3(1.0)), much) * 1.5 * crackling(all, p, -f.x) * charged(all) + soft * mix(vec3(0.55, 0.62, 0.85), vec3(0.85), much) + far * mix(vec3(0.55, 0.60, 1.10), vec3(1.05), much);
      // The great stroke lights the air of the whole frame for a moment, most where it falls. One soft pulse, not a flicker.
      float since = all.t - all.strike.x, flash = since < 0.0 ? 0.0 : exp(-since / 0.16) * smoothstep(0.0, 0.02, since);
      vec2 o = (p - all.strike.yz) / all.frame.y;
      vec2 rim = min(p, all.frame - p) / all.frame.y;  // Gone before the title's own edge, or a title out of the middle shows it as a box.
      light += vec3(0.50, 0.62, 1.0) * flash * smoothstep(0.0, 0.32, min(rim.x, rim.y)) * (0.16 + 0.42 * exp(-1.6 * abs(o.x) - 0.7 * abs(o.y)));
    }
  }
  c = own.rgb * (1.0 - bits.a) + bits.rgb + light * (1.0 - 0.8 * bits.a);
  c = eased(c);
  float solid = bits.a + own.a * (1.0 - bits.a), alpha = clamp(max(solid, most(c)), 0.0, 1.0);
  return vec4(c, alpha);
}
