// What the looks drawn by both the preview and the GPU engine share (title-magic.glsl, portal.glsl): put before each of
// them. Only what GLSL and Metal both know; see title-magic.glsl.

// Luck, the same on every machine: whole numbers stirred, no sine.
float dice(vec2 at) {
  uvec2 q = uvec2(uint(int(at.x) + 32768), uint(int(at.y) + 32768)) * uvec2(1597334673u, 3812015801u);
  uint n = (q.x ^ q.y) * 1597334673u; n = (n ^ (n >> 15u)) * 2246822519u; n = n ^ (n >> 13u);
  return float(n >> 8u) / 16777215.0;
}
float noise(vec2 at) {
  vec2 i = floor(at), f = at - i, u = f * f * (3.0 - 2.0 * f);
  return mix(mix(dice(i), dice(i + vec2(1.0, 0.0)), u.x), mix(dice(i + vec2(0.0, 1.0)), dice(i + vec2(1.0, 1.0)), u.x), u.y);
}
float clouds(vec2 at) { return 0.53 * noise(at) + 0.27 * noise(at * 2.03 + 17.0) + 0.13 * noise(at * 4.1 + 5.0) + 0.07 * noise(at * 8.3 + 31.0); }
vec2 turned(vec2 v, float by) { float c = cos(by), s = sin(by); return vec2(v.x * c - v.y * s, v.x * s + v.y * c); }
float angleOf(vec2 v) {  // atan, without the two languages' two names for it. -pi to pi.
  float a = min(abs(v.x), abs(v.y)) / max(max(abs(v.x), abs(v.y)), 1e-6), s = a * a;
  float r = ((-0.0464964749 * s + 0.15931422) * s - 0.327622764) * s * a + a;
  if (abs(v.y) > abs(v.x)) r = 1.57079637 - r;
  if (v.x < 0.0) r = 3.14159274 - r;
  return v.y < 0.0 ? -r : r;
}
float erfOf(float x) { float a = abs(x), v = 1.0 + a * (0.278393 + a * (0.230389 + a * (0.000972 + a * 0.078108))); return sign(x) * (1.0 - 1.0 / (v * v * v * v)); }
float most(vec3 c) { return max(c.r, max(c.g, c.b)); }
