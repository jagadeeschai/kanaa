// A storybook on the GPU (storybook_service.py): a book lies on a table under a lamp. Its cover opens, its pages turn by
// themselves, each with a photo on it, and at the end they run back and the book closes.
// A page is a sheet that bends but never stretches: it turns about the spine by an angle that changes along it, and its
// shape is that angle added up. Every frame is the average of many moments, each seen from another point of the lens and
// lit from another point of the lamp, so what moves, what is out of focus and every shadow's edge are soft as in a camera.
// Usage: storybook SPEC.json, RGBA frames on stdout.
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import Metal
import MetalPerformanceShaders

func fail(_ words: String) -> Never { FileHandle.standardError.write((words + "\n").data(using: .utf8)!); exit(2) }

struct Page: Decodable { let picture: String?; let wide: Double; let tall: Double; let up: Double; let lean: Double; let note: String; let writes: Double }  // Its photo: size, how far above the middle, how crooked; its caption and when that is written.
struct Moment: Decodable {  // One frame. `cameras`: x, y, z, yaw, pitch and roll at each moment its shutter is open; `turns`: how far the cover and each sheet have turned then.
    let cameras: [[Double]], turns: [[Double]]
    let focus: Double, lens: Double, fade: Double, seconds: Double
}
struct Spec: Decodable {
    let width: Int, height: Int, seed: Double, style: String
    let fonts: [String], latin: [String], tamil: String, hand: String
    let page: [Double], thick: Double, foot: Double  // Of a page: width and height; of all of them; the room for a caption.
    let pages: [Page], title: [String]
    let bulbs: [[Double]], strewn: Int
    let frames: [Moment]
}
guard CommandLine.arguments.count == 2, let raw = FileManager.default.contents(atPath: CommandLine.arguments[1]) else { fail("usage: storybook SPEC.json") }
let decoded: Spec
do { decoded = try JSONDecoder().decode(Spec.self, from: raw) } catch { fail("The book could not be read: \(error)") }
let spec = decoded, width = spec.width, height = spec.height

let source = """
#include <metal_stdlib>
using namespace metal;
struct Cam { float4 at; /* x y z, how much a thing at distance 1 is enlarged */ float4 turn; /* yaw pitch roll seconds */ float4 lens; /* offset x y, focus, blur between two places on the lens */ float4 size; /* w h aspect style */ float4 nudge; /* part of a pixel x y, seed */ float4 lamp; /* where the light comes from */ float4 book; /* page w h, right pile, left pile */ };
struct Face { float4 photo; /* half its size, up, lean */ float4 more; /* photo there, caption written, room for one, kind: 0 page, 1 end page */ };
struct Leaf { float4 way; /* how far turned, its number, 1 moving, how high among the others it lies */ Face front, back; };
struct Board { float4 at; /* height of its middle, angle, half as thick, 1 the spine */ float4 size; /* w h, 1 the front cover */ };
constexpr sampler smooth(filter::linear, mip_filter::linear, address::clamp_to_edge);
constexpr sampler shade(filter::linear, address::clamp_to_edge, compare_func::less_equal);
static float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
static float hash2(float2 p) { p = fract(p * float2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
static float noise(float2 p) { float2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(hash2(i), hash2(i + float2(1, 0)), f.x), mix(hash2(i + float2(0, 1)), hash2(i + float2(1, 1)), f.x), f.y); }
static float cloud(float2 p) { return 0.5 * noise(p) + 0.27 * noise(p * 2.1 + 7.3) + 0.15 * noise(p * 4.3 + 1.7) + 0.08 * noise(p * 8.7); }

static float3 toCamera(float3 p, constant Cam &c) {
    float3 d = p - c.at.xyz; float cy = cos(c.turn.x), sy = sin(c.turn.x), cp = cos(c.turn.y), sp = sin(c.turn.y);
    float x = d.x * cy - d.z * sy, z = d.x * sy + d.z * cy;
    return float3(x, d.y * cp - z * sp, d.y * sp + z * cp);
}
static float4 seen(float3 q, constant Cam &c) {
    float2 s = c.at.w * (q.xy - c.lens.xy + c.lens.xy * q.z / c.lens.z);
    float a = c.turn.z; s = float2(s.x * cos(a) - s.y * sin(a), s.x * sin(a) + s.y * cos(a));
    return float4(s.x / c.size.z + c.nudge.x * q.z, s.y + c.nudge.y * q.z, q.z - 0.06, q.z);
}
static float softness(float ahead, constant Cam &c) { return abs(1.0 / ahead - 1.0 / c.lens.z) * c.lens.w * ahead + 0.9 * ahead / (c.at.w * c.size.y * 0.5); }
// As the lamp sees it: across, up and how far, for its shadows.
static float3 litFrom(float3 p, constant Cam &c) {
    float3 l = normalize(c.lamp.xyz), r = normalize(cross(float3(0, 0, 1), l)), u = cross(l, r);
    return float3(dot(p, r) / 2.5, dot(p, u) / 2.5, 0.5 - dot(p, l) / 8.0);
}
static float shadowed(float3 p, float3 n, constant Cam &c, depth2d<float> map) {
    float3 q = litFrom(p + n * 0.006, c); if (any(abs(q.xy) > 0.995)) return 1.0;
    return map.sample_compare(shade, float2(q.x, -q.y) * 0.5 + 0.5, q.z - 0.0009);
}
// The lamp's light on a surface, 1 on a page lying flat in the middle of it.
static float lit(float3 p, float3 n, constant Cam &c, depth2d<float> map) {
    float3 l = normalize(c.lamp.xyz); float facing = max(0.0, dot(n, l)) / l.y;
    return 0.40 + 0.60 * min(1.25, facing) * shadowed(p, n, c, map);
}
static float pool(float3 p) { return 1.0 / (1.0 + 0.055 * pow(dot(p.xz, p.xz), 1.35)); }  // Brightest at the book, dark towards the walls.

// How high the pile lies `s` from the spine, where the pages run down into the fold.
static float lies(float s, float high) { return 0.020 + high * (1.0 - exp(-s / 0.055)); }
static float leafAngle(float s, float up, float p) {  // Its edge leads as it is lifted, and trails on the air as it comes down.
    float a = clamp(p + 0.30 * sin(6.2832 * p) * (s - 0.5) + 0.035 * sin(3.1416 * p) * (up - 0.5) * s, 0.0, 1.0);
    return 3.14159 * a * a * (3.0 - 2.0 * a);
}
struct Bent { float3 at; float3 normal; };
static Bent leafAt(float s, float up, float4 way, constant Cam &c) {
    float p = way.x;
    float x = 0.0, y = 0.0; const int steps = 24;
    for (int k = 0; k < steps; k++) { float a = leafAngle(s * (float(k) + 0.5) / float(steps), up, p); x += cos(a); y += sin(a); }
    float each = s * c.book.x / float(steps), on = s * c.book.x, a = leafAngle(s, up, p), high = mix(c.book.z, c.book.w, a / 3.14159);  // What has not left its pile yet still lies on that.
    float slope = high / 0.055 * exp(-on / 0.055) * cos(a);  // Down into the fold, whichever side it lies on.
    Bent out; out.at = float3(x * each, lies(on, high) + y * each + way.w, (up - 0.5) * c.book.y);
    out.normal = normalize(float3(-sin(a) - slope * abs(cos(a)), cos(a), 0.0)); return out;
}

struct Sheet { float4 place [[position]]; float2 on; float3 at; float3 normal; float ahead; };
constant uint ACROSS = 40, ALONG = 10;
static float2 corner(uint v) { uint cell = v / 6, k = v % 6; float2 at = float2(cell % ACROSS, cell / ACROSS); return (at + float2(k == 1 || k == 2 || k == 4, k == 2 || k == 4 || k == 5)) / float2(ACROSS, ALONG); }
vertex Sheet leafSeen(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant Leaf &b [[buffer(1)]]) {
    float2 on = corner(v); Bent bent = leafAt(on.x, on.y, b.way, c); float3 q = toCamera(bent.at, c);
    Sheet out; out.place = seen(q, c); out.on = on; out.at = bent.at; out.normal = bent.normal; out.ahead = max(q.z, 0.05); return out;
}
vertex float4 leafShade(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant Leaf &b [[buffer(1)]]) { float2 on = corner(v); return float4(litFrom(leafAt(on.x, on.y, b.way, c).at, c), 1.0); }

static float boxed(float2 p, float2 half_, float round_) { float2 d = abs(p) - half_ + round_; return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0) - round_; }
static float line(float d, float wide, float soft) { return smoothstep(wide + soft, wide - soft, abs(d)); }
static float star(float2 p, float r) { float a = atan2(p.x, p.y), k = 6.28319 / 5.0; a = abs(fract(a / k + 0.5) - 0.5) * k; float2 q = length(p) * float2(sin(a), cos(a)); return dot(q - float2(0.0, r), normalize(float2(0.95, 0.62))); }
// A lotus seen from the side, in lines: petals fanned out from one point.
static float lotus(float2 p, float r, float soft) {
    float ink = 0.0;
    for (int k = -3; k <= 3; k++) {
        float a = float(k) * 0.42, high = r * (1.0 - 0.055 * float(k * k)); float2 q = float2(p.x * cos(a) - p.y * sin(a), p.x * sin(a) + p.y * cos(a));
        float t = clamp(q.y / high, 0.0, 1.0), half_ = 0.20 * r * pow(sin(3.14159 * pow(t, 0.85)), 0.8);
        ink = max(ink, q.y > 0.0 && q.y < high ? line(abs(q.x) - half_, 0.010 * r + 0.0006, soft) : 0.0);
    }
    float2 low = p + float2(0.0, 0.10 * r); ink = max(ink, line(length(low * float2(0.55, 1.6)) - 0.36 * r, 0.011 * r, soft) * step(low.y, 0.0));
    return ink;
}
// Dots with a line looping round them, as a kolam is drawn on a threshold.
static float kolam(float2 p, float soft) {
    float2 q = p * 9.0, f = fract(q) - 0.5; float loops = cos(3.14159 * q.x) * cos(3.14159 * q.y);
    return max(smoothstep(0.075 + soft * 9.0, 0.075 - soft * 9.0, length(f)), line(abs(loops) - 0.42, 0.05, soft * 22.0) * 0.85);
}
static float3 paperOf(float style, float number) {
    if (style < 0.5) return float3(0.945, 0.915, 0.850);
    if (style < 1.5) return float3(0.965, 0.945, 0.905);
    float k = fract(number * 0.25) * 4.0; return k < 0.5 ? float3(0.985, 0.915, 0.790) : k < 1.5 ? float3(0.820, 0.925, 0.950) : k < 2.5 ? float3(0.965, 0.850, 0.875) : float3(0.850, 0.940, 0.840);
}
constant float3 GOLD = float3(0.70, 0.50, 0.20);
static float3 bright(float n) { float k = floor(n * 5.0); return k < 1.0 ? float3(0.95, 0.38, 0.35) : k < 2.0 ? float3(0.98, 0.74, 0.20) : k < 3.0 ? float3(0.30, 0.68, 0.86) : k < 4.0 ? float3(0.45, 0.76, 0.45) : float3(0.72, 0.48, 0.85); }
// One side of a page: `uv` from its lower left as it is read. `out.a` is how shiny it is.
static float4 printed(float2 uv, float soft, float number, constant Face &f, texture2d<float> photo, texture2d<float> ink, constant Cam &c) {
    float2 page = c.book.xy, at = (uv - 0.5) * page; float style = c.size.w;
    float3 colour = paperOf(style, number) * (0.975 + 0.05 * cloud(at * 26.0 + number) * smoothstep(0.03, 0.006, soft));
    if (style < 0.5) colour = mix(colour, colour * float3(0.93, 0.88, 0.78), smoothstep(0.10, 0.0, -boxed(at, page * 0.5, 0.0)) * 0.6);  // Yellowed at its edges.
    else if (style < 1.5) {
        float round_ = boxed(at, page * 0.5 - 0.042, 0.03);
        colour = mix(colour, GOLD * 1.05, max(line(round_, 0.0020, soft), line(round_ + 0.013, 0.0010, soft)) * 0.85);
        for (int k = 0; k < 4; k++) { float2 q = (page * 0.5 - 0.105) - abs(at); colour = mix(colour, GOLD * 1.05, k == 0 ? lotus(float2(q.x - q.y, -(q.x + q.y)) * 0.7071 + float2(0.0, 0.05), 0.07, soft) * 0.7 : 0.0); }
    } else {
        float2 cell = floor(at / 0.17), in_ = at - (cell + 0.5) * 0.17; float own = hash2(cell + number * 3.1), edge = smoothstep(0.19, 0.06, -boxed(at, page * 0.5, 0.0));
        if (f.more.y > 0.0 && abs(at.x) < page.x * 0.40 && abs(at.y - f.photo.z + f.photo.y + 0.018 + f.more.z * 0.5) < f.more.z * 0.62) own = 0.0;  // Not under the caption.
        float a = own * 6.28; in_ -= 0.035 * float2(cos(a), sin(a)); in_ = float2(in_.x * cos(a) - in_.y * sin(a), in_.x * sin(a) + in_.y * cos(a));
        colour = mix(colour, bright(fract(own * 7.7)), (own > 0.55 ? smoothstep(soft, -soft, star(in_, 0.026)) : smoothstep(soft, -soft, length(in_) - 0.010)) * step(0.35, own) * edge * 0.75);
    }
    if (f.more.w > 0.5) {  // The page after the last photo.
        float drawn = style < 1.5 ? lotus(at + float2(0.0, 0.06), 0.17, soft) : 0.0;
        colour = mix(colour, style < 0.5 ? float3(0.45, 0.27, 0.16) : style < 1.5 ? GOLD : bright(0.1), style < 1.5 ? drawn * 0.8 : smoothstep(soft, -soft, star(at, 0.12)) * 0.9);
        return float4(colour, 0.0);
    }
    if (f.more.x < 0.5) return float4(colour, 0.0);
    float a = f.photo.w; float2 p = at - float2(0.0, f.photo.z), q = float2(p.x * cos(a) + p.y * sin(a), p.y * cos(a) - p.x * sin(a)), half_ = f.photo.xy;
    float rim = 0.012, away = boxed(q, half_ + rim, 0.002);
    colour *= 1.0 - 0.30 * smoothstep(0.030, 0.0, boxed(q + float2(-0.004, 0.006), half_ + rim, 0.004)) * smoothstep(-0.002, 0.002, away);  // It lies on the page, a hair above it.
    float3 print = float3(0.965, 0.960, 0.945);
    float2 on = float2(q.x, -q.y) / (2.0 * half_) + 0.5; float lod = log2(max(1.0, soft * 1.1 * float(photo.get_width()) / (2.0 * half_.x)));
    print = mix(print, photo.sample(smooth, on, level(lod)).rgb, smoothstep(soft, -soft, boxed(q, half_, 0.0)));
    float there = smoothstep(soft, -soft, away);
    colour = mix(colour, print, there);
    float2 ends = half_ + rim - abs(q);  // Held by paper corners, or by strips of tape.
    if (style < 1.5) {
        float held = max(ends.x + ends.y - 0.062, max(-ends.x, -ends.y) - 0.006);
        colour = mix(colour, (style < 0.5 ? float3(0.17, 0.11, 0.085) : float3(0.74, 0.55, 0.27)) * (0.92 + 0.10 * noise(at * 90.0)), smoothstep(soft, -soft, held));
        colour *= 1.0 - 0.25 * smoothstep(0.010, 0.0, held) * smoothstep(-soft, soft, held) * there;
    } else {
        float2 m = float2(q.x * sign(q.x) - half_.x, q.y * sign(q.y) - half_.y); bool two = q.x * q.y < 0.0; float2 t = float2(m.x + m.y, m.x - m.y) * 0.7071;
        if (two) { float d = boxed(t, float2(0.020, 0.062), 0.0); colour = mix(colour, mix(colour, bright(hash(number + (q.x > 0.0 ? 1.0 : 2.0))) * 0.5 + 0.5, 0.72), smoothstep(soft, -soft, d)); }
    }
    if (f.more.y > 0.0) {
        float2 room = float2(page.x * 0.88, f.more.z), low = float2(at.x / room.x + 0.5, (f.photo.z - half_.y - rim - 0.006 - at.y) / room.y);
        if (all(low > 0.0) && all(low < 1.0)) {
            float fine = log2(max(1.0, soft * 0.9 * float(ink.get_width()) / room.x));
            colour = mix(colour, style < 0.5 ? float3(0.16, 0.10, 0.09) : style < 1.5 ? float3(0.38, 0.07, 0.10) : float3(0.10, 0.17, 0.36), ink.sample(smooth, low, level(fine)).r * 0.92 * smoothstep(0.0, 0.03, f.more.y * 1.04 - low.x));
        }
    }
    return float4(colour, there);
}
fragment float4 leafDrawn(Sheet in [[stage_in]], texture2d<float> photoA [[texture(0)]], texture2d<float> inkA [[texture(1)]], texture2d<float> photoB [[texture(2)]], texture2d<float> inkB [[texture(3)]], depth2d<float> map [[texture(4)]],
                          constant Cam &c [[buffer(0)]], constant Leaf &b [[buffer(1)]]) {
    float3 eye = normalize(c.at.xyz - in.at), n = normalize(in.normal); bool front = dot(eye, n) > 0.0; if (!front) n = -n;
    float soft = softness(in.ahead, c) * 0.7;
    float4 one = front ? printed(in.on, soft, b.way.y * 2.0, b.front, photoA, inkA, c) : printed(float2(1.0 - in.on.x, in.on.y), soft, b.way.y * 2.0 + 1.0, b.back, photoB, inkB, c);
    float light = lit(in.at, n, c, map), s = in.on.x * c.book.x;
    // Light comes through a page that stands up in it.
    light = mix(light, max(light, 0.80), 0.45 * sin(3.14159 * saturate(b.way.x)));
    light *= 1.0 - 0.34 * exp(-s / 0.050);  // The fold.
    float3 l = normalize(c.lamp.xyz), h = normalize(l + eye); float sheen = pow(max(0.0, dot(n, h)), 60.0) * one.a * 0.16 * b.way.z;
    return float4(one.rgb * min(light, 1.05) * mix(1.0, pool(in.at), 0.5) + sheen, 1.0);
}

// The sides of the piles: many thin sheets, one on another.
struct Side { float4 place [[position]]; float3 at; float3 normal; float along; float ahead; };
static float3 pileAt(uint v, float right, constant Cam &c, thread float3 &normal, thread float &along) {
    uint cell = v / 6, k = v % 6; float t = (k == 1 || k == 2 || k == 4) ? 1.0 : 0.0, up = (k == 2 || k == 4 || k == 5) ? 1.0 : 0.0, way = right > 0.5 ? 1.0 : -1.0, high = right > 0.5 ? c.book.z : c.book.w;
    if (cell < 32) { float s = (float(cell % 16) + t) / 16.0 * c.book.x, z = cell < 16 ? -0.5 : 0.5; normal = float3(0, 0, sign(z)); along = s; return float3(way * s, mix(0.018, lies(s, high) - 0.001, up), z * c.book.y); }
    normal = float3(way, 0, 0); along = t * c.book.y; return float3(way * c.book.x, mix(0.018, lies(c.book.x, high) - 0.001, up), (t - 0.5) * c.book.y);
}
vertex Side pileSeen(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant float &right [[buffer(1)]]) {
    Side out; out.at = pileAt(v, right, c, out.normal, out.along); float3 q = toCamera(out.at, c); out.place = seen(q, c); out.ahead = max(q.z, 0.05); return out;
}
vertex float4 pileShade(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant float &right [[buffer(1)]]) { float3 n; float a; return float4(litFrom(pileAt(v, right, c, n, a), c), 1.0); }
fragment float4 pileDrawn(Side in [[stage_in]], depth2d<float> map [[texture(4)]], constant Cam &c [[buffer(0)]]) {
    float soft = softness(in.ahead, c), leaves = 0.5 + 0.5 * sin(in.at.y * 1500.0 + 2.0 * noise(float2(in.along * 9.0, in.at.y * 200.0)));
    float3 colour = paperOf(min(c.size.w, 1.0), 0.0) * (0.80 + 0.16 * mix(0.5, leaves, smoothstep(0.006, 0.001, soft)));
    return float4(colour * lit(in.at, in.normal, c, map) * 0.95 * pool(in.at), 1.0);
}

// The boards: a box turned about the spine.
struct Plank { float4 place [[position]]; float3 at; float3 normal; float3 own; float3 side; float ahead; };
static float3 boxCorner(uint v, thread float3 &n) {
    uint face = v / 6, k = v % 6; float2 q = float2(k == 1 || k == 2 || k == 4, k == 2 || k == 4 || k == 5) * 2.0 - 1.0; float s = face % 2 == 0 ? 1.0 : -1.0;
    if (face < 2) { n = float3(0, s, 0); return float3(q.x, s, q.y); } if (face < 4) { n = float3(s, 0, 0); return float3(s, q.x, q.y); } n = float3(0, 0, s); return float3(q.x, q.y, s);
}
static float3 boardAt(uint v, constant Board &b, thread float3 &normal, thread float3 &own, thread float3 &side) {
    float3 p = boxCorner(v, side); own = p;
    p *= float3(b.size.x * 0.5, b.at.z, b.size.y * 0.5); p.x += b.at.w > 0.5 ? -b.size.x * 0.5 : b.size.x * 0.5;
    float s = sin(b.at.y), k = cos(b.at.y); normal = float3(side.x * k - side.y * s, side.x * s + side.y * k, side.z);
    return float3(p.x * k - p.y * s, b.at.x + p.x * s + p.y * k, p.z);
}
vertex Plank boardSeen(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant Board &b [[buffer(1)]]) {
    Plank out; out.at = boardAt(v, b, out.normal, out.own, out.side); float3 q = toCamera(out.at, c); out.place = seen(q, c); out.ahead = max(q.z, 0.05); return out;
}
vertex float4 boardShade(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant Board &b [[buffer(1)]]) { float3 n, o, s; return float4(litFrom(boardAt(v, b, n, o, s), c), 1.0); }
fragment float4 boardDrawn(Plank in [[stage_in]], texture2d<float> title [[texture(0)]], depth2d<float> map [[texture(4)]], constant Cam &c [[buffer(0)]], constant Board &b [[buffer(1)]]) {
    float style = c.size.w, soft = softness(in.ahead, c) * 0.7; float2 at = in.own.xz * b.size.xy * 0.5; float3 n = normalize(in.normal), eye = normalize(c.at.xyz - in.at);
    float3 cloth = style < 0.5 ? float3(0.265, 0.055, 0.050) : style < 1.5 ? float3(0.800, 0.735, 0.620) : float3(0.965, 0.640, 0.180), foil = style < 1.5 ? float3(0.86, 0.62, 0.27) : float3(1.0, 0.97, 0.90);
    if (style > 0.5 && style < 1.5) foil = float3(0.50, 0.27, 0.06);
    float grain = style < 0.5 ? cloud(at * 75.0) : 0.5 * noise(float2(at.x * 60.0, at.y * 420.0)) + 0.5 * noise(float2(at.x * 420.0, at.y * 60.0) + 9.0);
    float3 colour = cloth * (0.86 + 0.28 * mix(0.5, grain, smoothstep(0.006, 0.0015, soft))); float gilt = 0.0;
    float2 slope = float2(0.0);
    if (b.size.z > 0.5 && in.side.y > 0.5) {  // The front: a gilt frame, the words, a lotus or a star.
        float round_ = boxed(at, b.size.xy * 0.5 - 0.060, 0.035);
        gilt = max(line(round_, 0.0045, soft), line(round_ + 0.022, 0.0016, soft));
        float2 uv = float2(at.x / (b.size.x * 0.76) + 0.5, 0.5 - (at.y - b.size.y * (b.size.w > 0.5 ? 0.09 : 0.0)) / (b.size.y * 0.42));
        if (b.size.w > 0.5) { float lod = max(title.calculate_clamped_lod(smooth, uv), log2(max(1.0, soft * float(title.get_width()) / (b.size.x * 0.76)))); if (all(uv > 0.0) && all(uv < 1.0)) gilt = max(gilt, title.sample(smooth, uv, level(lod)).r); }
        float r = b.size.w > 0.5 ? 0.13 : 0.26; float2 low = at + float2(0.0, b.size.w > 0.5 ? b.size.y * 0.27 : 0.10);
        gilt = max(gilt, style < 1.5 ? lotus(low, r, soft) : smoothstep(soft, -soft, abs(star(low - float2(0.0, r * 0.5), r * 0.62)) - 0.004));
        for (int k = 0; k < (style > 1.5 ? 14 : 0); k++) { float2 q = (float2(hash(float(k) + 0.3), hash(float(k) + 0.8)) - 0.5) * b.size.xy * 0.84; float d = star(at - q, 0.022 + 0.016 * hash(float(k) + 0.1)); colour = mix(colour, bright(hash(float(k) + 5.5)), smoothstep(soft, -soft, d) * step(0.05, length(q - low) - r) * step(0.03, abs(q.y - b.size.y * 0.09) - b.size.y * 0.19)); }
    } else if (b.size.z > 0.5 && in.side.y < -0.5) {  // Inside it: patterned paper.
        float3 ground = style < 0.5 ? float3(0.60, 0.42, 0.27) : style < 1.5 ? float3(0.55, 0.12, 0.14) : float3(0.36, 0.70, 0.80), mark = style < 0.5 ? float3(0.76, 0.60, 0.42) : style < 1.5 ? float3(0.83, 0.61, 0.30) : float3(0.88, 0.96, 0.97);
        float within = smoothstep(soft, -soft, boxed(at, b.size.xy * 0.5 - 0.022, 0.0));
        colour = mix(colour, mix(ground, mark, kolam(at + 0.0555, soft) * 0.75) * (0.96 + 0.08 * cloud(at * 30.0)), within);
    }
    float light = lit(in.at, n, c, map); float3 l = normalize(c.lamp.xyz), h = normalize(l + eye);
    if (style < 0.5) slope = float2(cloud(at * 75.0 + float2(0.02, 0.0)) - cloud(at * 75.0), cloud(at * 75.0 + float2(0.0, 0.02)) - cloud(at * 75.0)) * 2.0;
    float shine = pow(max(0.0, dot(normalize(n + float3(slope.x, 0.0, slope.y)), h)), 26.0);
    colour = mix(colour, foil * (0.62 + 0.55 * pow(max(0.0, dot(n, h)), 5.0)), gilt) * light;
    colour += (style < 0.5 ? 0.09 : 0.03) * shine * light + gilt * 0.45 * shine;
    if (b.size.z > 0.5 && in.side.y < -0.5) colour *= 1.0 - 0.30 * exp(-(in.own.x * 0.5 + 0.5) * b.size.x / 0.05);
    return float4(colour * pool(in.at), 1.0);
}

struct Ground { float4 place [[position]]; float3 at; float ahead; };
vertex Ground tableSeen(uint v [[vertex_id]], constant Cam &c [[buffer(0)]]) {
    uint cell = v / 6, k = v % 6; float2 q = (float2(cell % 12, cell / 12) + float2(k == 1 || k == 2 || k == 4, k == 2 || k == 4 || k == 5)) / 12.0;
    Ground out; out.at = float3((q.x - 0.5) * 22.0, 0.0, -5.0 + q.y * 17.0); float3 e = toCamera(out.at, c); out.place = seen(e, c); out.ahead = e.z; return out;
}
static float3 tableOf(float2 p, float soft, float style) {
    if (style > 0.5 && style < 1.5) {  // Silk, with a woven gold border running across.
        float fold = cloud(p * float2(0.8, 0.5) + 3.0), weave = 0.5 + 0.25 * (sin(p.x * 700.0) + sin(p.y * 700.0));
        float3 silk = float3(0.44, 0.050, 0.095) * (0.72 + 0.56 * fold) * (0.93 + 0.14 * mix(0.5, weave, smoothstep(0.006, 0.002, soft)));
        float along = abs(p.y - 1.05) , band = smoothstep(0.17 + soft, 0.17 - soft, along); float2 q = float2(fract(p.x * 5.0) - 0.5, (p.y - 1.05) * 5.0);
        float motif = max(line(along - 0.155, 0.007, soft), max(line(along - 0.135, 0.0025, soft), smoothstep(soft * 5.0, -soft * 5.0, abs(q.x) + abs(q.y) * 0.8 - 0.30 + 0.10 * cos(q.x * 25.0))));
        return mix(silk, float3(0.74, 0.50, 0.19) * (0.80 + 0.35 * fold), band * motif * 0.9);
    }
    float wide = style < 0.5 ? 0.62 : 0.46, row = floor(p.y / wide), in_ = p.y / wide - row; float2 q = float2(p.x + hash(row) * 9.0, p.y);
    float rings = cloud(float2(q.x * 0.9, q.y * 9.0 + row * 7.0) + 0.6 * cloud(q * 1.3)), fine = noise(float2(q.x * 7.0, q.y * 170.0)), gap = smoothstep(0.0, 0.010 / wide + soft, min(in_, 1.0 - in_));
    float3 wood = style < 0.5 ? mix(float3(0.150, 0.080, 0.048), float3(0.330, 0.190, 0.110), rings) : mix(float3(0.50, 0.70, 0.72), float3(0.68, 0.85, 0.85), rings);
    return wood * (0.90 + 0.14 * hash(row + 4.0)) * (1.0 - 0.13 * mix(0.5, fine, smoothstep(0.012, 0.003, soft))) * mix(0.35, 1.0, gap);
}
fragment float4 tableDrawn(Ground in [[stage_in]], depth2d<float> map [[texture(4)]], constant Cam &c [[buffer(0)]]) {
    float soft = softness(max(in.ahead, 0.1), c); float3 n = float3(0, 1, 0);
    float3 colour = tableOf(in.at.xz, soft, c.size.w) * lit(in.at, n, c, map);
    float2 beside = max(abs(in.at.xz - float2(0.0)) - float2(c.book.x, c.book.y * 0.5), 0.0); (void)beside;
    float3 eye = normalize(c.at.xyz - in.at), h = normalize(normalize(c.lamp.xyz) + eye); colour += (c.size.w < 0.5 ? 0.05 : 0.015) * pow(max(0.0, h.y), 18.0) * float3(1.0, 0.8, 0.55);
    float far = smoothstep(9.0, 3.0, length(in.at.xz)); return float4(colour * pool(in.at) * far, 1.0);
}

// Petals, or paper stars, strewn about the table, never under the book.
struct Scrap { float4 place [[position]]; float2 on; float3 at; float own [[flat]]; float ahead; };
vertex Scrap strewnSeen(uint v [[vertex_id]], uint n [[instance_id]], constant Cam &c [[buffer(0)]]) {
    float id = float(n) + 1.0 + floor(c.nudge.z * 100.0); float2 q = float2(v & 1, v >> 1) * 2.0 - 1.0; float a = hash(id * 0.37) * 6.28, r = 0.045 + 0.030 * hash(id * 0.71);
    float2 at = float2(hash(id * 1.13) * 2.0 - 1.0, hash(id * 1.71)); at = float2(at.x * 3.6, -1.6 + at.y * 4.4);
    float2 room = float2(c.book.x, c.book.y * 0.5) + 0.16, in_ = room - abs(at); if (all(in_ > 0.0)) at.y = (at.y < 0.0 ? -1.0 : 1.0) * (room.y + in_.y * 0.6);
    float2 p = float2(q.x * cos(a) - q.y * sin(a), q.x * sin(a) + q.y * cos(a)) * r;
    Scrap out; out.at = float3(at.x + p.x, 0.004 + 0.010 * (q.x + 1.0) * hash(id * 0.91), at.y + p.y); float3 e = toCamera(out.at, c); out.place = seen(e, c); out.on = q; out.own = hash(id * 2.3); out.ahead = max(e.z, 0.05); return out;
}
fragment float4 strewnDrawn(Scrap in [[stage_in]], depth2d<float> map [[texture(4)]], constant Cam &c [[buffer(0)]]) {
    float soft = softness(in.ahead, c) / 0.055, shown; float3 colour;
    if (c.size.w > 1.5) { shown = smoothstep(soft, -soft, star(in.on, 0.55)); colour = bright(in.own); }
    else { float along = clamp(0.5 * (in.on.x + 1.0), 0.0, 1.0), half_ = 0.70 * pow(sin(3.1416 * pow(along, 1.35)), 0.75); shown = smoothstep(soft, -soft, abs(in.on.y) - half_) * step(abs(in.on.x), 0.98);
        colour = (in.own < 0.4 ? float3(0.93, 0.90, 0.82) : mix(float3(0.62, 0.07, 0.13), float3(0.86, 0.30, 0.38), along)) * (0.84 + 0.22 * abs(in.on.y)); }
    if (shown < 0.01) discard_fragment();
    return float4(colour * lit(in.at, float3(0, 1, 0), c, map) * pool(in.at), 1.0) * shown;
}

// Small lamps lying about the table and hanging far behind, and dust in the light.
struct Speck { float4 place [[position]]; float size [[point_size]]; float3 glow; };
static Speck speck(float3 q, float r, float3 light, float most, constant Cam &c) {
    Speck out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.size = 1.0; out.glow = 0.0;
    if (q.z < 0.12) return out;
    float per = c.at.w / q.z * c.size.y * 0.5, blur = abs(1.0 / q.z - 1.0 / c.lens.z) * c.lens.w * c.at.w * c.size.y * 0.5, own = max(0.8 * c.size.y / 1080.0, r * per), wide = min(sqrt(own * own + 2.2 * blur * blur), most * c.size.y / 1080.0);
    out.place = seen(q, c); out.size = 2.0 * wide + 1.0; out.glow = light * (own * own) / (wide * wide); return out;
}
vertex Speck bulbAt(uint n [[vertex_id]], constant Cam &c [[buffer(0)]], constant float4 *bulbs [[buffer(1)]]) {
    float own = hash(float(n) * 0.71 + 3.0); float3 q = toCamera(bulbs[n].xyz, c), warm = c.size.w > 1.5 ? mix(bright(own), float3(1.0, 0.85, 0.6), 0.35) : float3(1.0, 0.66, 0.32);
    return speck(q, bulbs[n].w, warm * 2.4 * (0.84 + 0.16 * sin(c.turn.w * (1.0 + 2.0 * own) + own * 50.0)) * smoothstep(0.25, 0.8, q.z), 90.0, c);
}
vertex Speck dustAt(uint n [[vertex_id]], constant Cam &c [[buffer(0)]]) {
    float id = float(n) + 11.0; float3 own = float3(hash(id), hash(id + 0.37), hash(id + 0.71)), room = float3(5.0, 2.0, 5.0);
    float3 p = own * room + 0.10 * float3(sin(c.turn.w * (0.3 + own.y) + own.x * 40.0), cos(c.turn.w * (0.25 + own.x) + own.z * 40.0), sin(c.turn.w * 0.2 + own.y * 30.0));
    p.y = fract((p.y + c.turn.w * 0.03) / room.y) * room.y + 0.05; p.xz -= room.xz * 0.5; float3 q = toCamera(p, c);
    float glint = 0.3 + 0.7 * pow(0.5 + 0.5 * sin(c.turn.w * (1.0 + 3.0 * own.x) + own.y * 50.0), 3.0);
    return speck(q, 0.0016 + 0.0020 * own.z, float3(1.0, 0.82, 0.58) * 0.55 * glint * smoothstep(0.15, 0.6, q.z) * smoothstep(2.0, 1.4, p.y), 50.0, c);
}
fragment float4 speckDrawn(Speck in [[stage_in]], float2 at [[point_coord]]) { return float4(in.glow * smoothstep(0.5, 0.30, length(at - 0.5)), 0.0); }

struct Whole { float4 size; float4 more; /* fade, seconds, pitch, enlarged */ };
kernel void gather(texture2d<float> one [[texture(0)]], texture2d<float, access::read_write> sum [[texture(1)]], constant float2 &share [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    sum.write((share.y > 0.5 ? float4(0.0) : sum.read(id)) + one.read(id) * share.x, id);
}
kernel void brights(texture2d<float> sum [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], uint2 id [[thread_position_in_grid]]) {
    float3 c = sum.sample(smooth, (float2(id) + 0.5) / float2(out.get_width(), out.get_height()), level(0.0)).rgb;
    out.write(float4(max(c - 1.02, 0.0) * 0.9 + 0.012 * c, 1.0), id);
}
kernel void finish(texture2d<float> sum [[texture(0)]], texture2d<float> glow [[texture(1)]], texture2d<float> haze [[texture(2)]], texture2d<float, access::write> out [[texture(3)]], constant Whole &w [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float2 size = float2(out.get_width(), out.get_height()), uv = (float2(id) + 0.5) / size;
    float up = tan(w.more.z) + (1.0 - uv.y * 2.0) / w.more.w; float3 wall = w.size.w > 1.5 ? float3(0.075, 0.100, 0.125) : float3(0.070, 0.036, 0.024);
    float4 front = sum.read(id); float3 colour = wall * (0.35 + 0.65 * exp(-max(up, 0.0) * 3.0)) * (1.0 - front.a) + front.rgb;
    colour += glow.sample(smooth, uv, level(0.0)).rgb * 0.55 + haze.sample(smooth, uv, level(0.0)).rgb * 0.8;
    colour *= 1.0 - 0.28 * smoothstep(0.45, 0.85, length((uv - 0.5) * float2(1.0, 0.95)));
    float3 over = max(colour - 0.90, 0.0); colour = min(colour, 0.90) + 0.10 * (1.0 - exp(-over / 0.10));  // Photos keep their own colours; only the lamps are held back.
    colour += (hash(float(id.x) * 0.731 + float(id.y) * 3.17 + fract(w.more.y) * 61.0) - 0.5) * 0.012;
    out.write(float4(clamp(colour * w.more.x, 0.0, 1.0), 1.0), id);
}
"""

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { fail("No GPU found.") }
var draws: [String: MTLRenderPipelineState] = [:], kernels: [String: MTLComputePipelineState] = [:]
do {
    let library = try device.makeLibrary(source: source, options: nil)
    for (name, vertex, fragment, kept) in [("leaf", "leafSeen", "leafDrawn", .zero), ("pile", "pileSeen", "pileDrawn", .zero), ("board", "boardSeen", "boardDrawn", .zero), ("table", "tableSeen", "tableDrawn", .zero),
                                           ("strewn", "strewnSeen", "strewnDrawn", .oneMinusSourceAlpha), ("bulb", "bulbAt", "speckDrawn", .one), ("dust", "dustAt", "speckDrawn", .one)] as [(String, String, String, MTLBlendFactor)] {
        let d = MTLRenderPipelineDescriptor()
        d.vertexFunction = library.makeFunction(name: vertex); d.fragmentFunction = library.makeFunction(name: fragment); d.depthAttachmentPixelFormat = .depth32Float
        let into = d.colorAttachments[0]!
        into.pixelFormat = .rgba16Float; into.isBlendingEnabled = true
        into.sourceRGBBlendFactor = .one; into.sourceAlphaBlendFactor = .one; into.destinationRGBBlendFactor = kept; into.destinationAlphaBlendFactor = kept
        draws[name] = try device.makeRenderPipelineState(descriptor: d)
    }
    for name in ["leaf", "pile", "board"] {
        let d = MTLRenderPipelineDescriptor()
        d.vertexFunction = library.makeFunction(name: name + "Shade"); d.depthAttachmentPixelFormat = .depth32Float
        draws[name + "Shade"] = try device.makeRenderPipelineState(descriptor: d)
    }
    for name in ["gather", "brights", "finish"] { kernels[name] = try device.makeComputePipelineState(function: library.makeFunction(name: name)!) }
} catch { fail("Could not set up the GPU: \(error)") }
func depthState(_ writes: Bool) -> MTLDepthStencilState { let d = MTLDepthStencilDescriptor(); d.depthCompareFunction = .lessEqual; d.isDepthWriteEnabled = writes; return device.makeDepthStencilState(descriptor: d)! }
let solid = depthState(true), over = depthState(false)

func texture(_ format: MTLPixelFormat, _ width: Int, _ height: Int, _ usage: MTLTextureUsage, mips: Bool = false, shared: Bool = false) -> MTLTexture {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: mips)
    d.usage = usage; d.storageMode = shared ? .shared : .private
    guard let t = device.makeTexture(descriptor: d) else { fail("The book is too big for the GPU.") }
    return t
}
func run(_ name: String, _ textures: [MTLTexture], _ over: MTLTexture, _ buffer: MTLCommandBuffer, _ numbers: [Float] = []) {
    guard let encoder = buffer.makeComputeCommandEncoder() else { fail("The GPU stopped.") }
    encoder.setComputePipelineState(kernels[name]!)
    for (k, t) in textures.enumerated() { encoder.setTexture(t, index: k) }
    if !numbers.isEmpty { encoder.setBytes(numbers, length: numbers.count * 4, index: 0) }
    encoder.dispatchThreads(MTLSize(width: over.width, height: over.height, depth: 1), threadsPerThreadgroup: MTLSize(width: 16, height: 16, depth: 1))
    encoder.endEncoding()
}
func blurred(_ from: MTLTexture, _ to: MTLTexture, _ sigma: Float, _ buffer: MTLCommandBuffer) {
    let blur = MPSImageGaussianBlur(device: device, sigma: sigma); blur.edgeMode = .clamp
    blur.encode(commandBuffer: buffer, sourceTexture: from, destinationTexture: to)
}
func uploaded(_ canvas: CGContext) -> MTLTexture {
    let t = texture(.rgba8Unorm, canvas.width, canvas.height, .shaderRead, mips: true, shared: true)
    t.replace(region: MTLRegionMake2D(0, 0, canvas.width, canvas.height), mipmapLevel: 0, withBytes: canvas.data!, bytesPerRow: canvas.bytesPerRow)
    if t.mipmapLevelCount > 1 { let buffer = queue.makeCommandBuffer()!, blit = buffer.makeBlitCommandEncoder()!; blit.generateMipmaps(for: t); blit.endEncoding(); buffer.commit(); buffer.waitUntilCompleted() }
    return t
}
func canvas(_ width: Int, _ height: Int) -> CGContext {
    guard let space = CGColorSpace(name: CGColorSpace.sRGB), let c = CGContext(data: nil, width: max(1, width), height: max(1, height), bitsPerComponent: 8, bytesPerRow: max(1, width) * 4, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fail("Out of memory.") }
    return c
}
/// A photo, upright, no larger than it can ever be seen.
func picture(_ path: String) -> MTLTexture {
    let options = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceThumbnailMaxPixelSize: min(4096, max(width, height) * 5 / 4)] as [CFString: Any]
    guard let from = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil), let image = CGImageSourceCreateThumbnailAtIndex(from, 0, options as CFDictionary) else { fail("A photo could not be read.") }
    let c = canvas(image.width, image.height); c.interpolationQuality = .high
    c.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1)); c.fill(CGRect(x: 0, y: 0, width: image.width, height: image.height))
    c.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
    return uploaded(c)
}
for path in spec.fonts { CTFontManagerRegisterFontsForURL(URL(fileURLWithPath: path) as CFURL, .process, nil) }
let latin = spec.latin.first { wanted in let font = CTFontCreateWithName(wanted as CFString, 20, nil); return (CTFontCopyPostScriptName(font) as String) == wanted || (CTFontCopyFamilyName(font) as String) == wanted } ?? "Helvetica-Bold"
func isTamil(_ c: Unicode.Scalar) -> Bool { (0x0B80...0x0BFF).contains(c.value) || c.value == 0x200C || c.value == 0x200D }
struct Laid { let line: CTLine, wide: Double, up: Double, down: Double }
func laid(_ text: String, _ size: Double, _ own: String? = nil) -> Laid {
    let whole = NSMutableAttributedString(string: text), scalars = text.unicodeScalars
    var start = scalars.startIndex
    while start < scalars.endIndex {
        let tamil = isTamil(scalars[start]); var end = start
        while end < scalars.endIndex, isTamil(scalars[end]) == tamil { end = scalars.index(after: end) }
        whole.addAttribute(kCTFontAttributeName as NSAttributedString.Key, value: CTFontCreateWithName((own ?? (tamil ? spec.tamil : latin)) as CFString, size * (tamil || own != nil ? 1 : 0.86), nil), range: NSRange(start..<end, in: text))
        start = end
    }
    whole.addAttribute(kCTForegroundColorAttributeName as NSAttributedString.Key, value: CGColor(red: 1, green: 1, blue: 1, alpha: 1), range: NSRange(location: 0, length: whole.length))
    let line = CTLineCreateWithAttributedString(whole); var up: CGFloat = 0, down: CGFloat = 0; let wide = CTLineGetTypographicBounds(line, &up, &down, nil)
    return Laid(line: line, wide: wide, up: Double(up), down: Double(down))
}
let nothing = uploaded(canvas(1, 1))
let pageWide = spec.page[0], pageTall = spec.page[1], boardWide = pageWide + 0.035, boardTall = pageTall + 0.07
let photos = spec.pages.map { $0.picture.map(picture) ?? nothing }
let notes = spec.pages.map { page -> MTLTexture? in
    if page.note.isEmpty { return nil }
    let across = 1600.0, c = canvas(Int(across), Int(across * spec.foot / (pageWide * 0.88))), high = Double(c.height), most = high * 0.62
    let one = laid(page.note, most * min(1, across * 0.96 / laid(page.note, most, spec.hand).wide), spec.hand)
    c.translateBy(x: across / 2, y: high * 0.50); c.rotate(by: 0.010)  // Nobody writes quite level.
    c.textPosition = CGPoint(x: -one.wide / 2, y: -(one.up - one.down) / 2); CTLineDraw(one.line, c)
    return uploaded(c)
}
let title: MTLTexture? = spec.title.isEmpty ? nil : {  // As the cover has room for it: `boardDrawn` lays it there.
    let across = 1800.0, high = across * (boardTall * 0.42) / (boardWide * 0.76), c = canvas(Int(across), Int(high)), trial = spec.title.map { laid($0, 100) }
    let size = 100 * min(across * 0.98 / (trial.map(\.wide).max() ?? 1), high * 0.98 / trial.reduce(0) { $0 + $1.up + $1.down }, 3.6), lines = spec.title.map { laid($0, size) }
    var y = (high + lines.reduce(0) { $0 + $1.up + $1.down }) / 2
    for line in lines { y -= line.up; c.textPosition = CGPoint(x: (across - line.wide) / 2, y: y); CTLineDraw(line.line, c); y -= line.down }
    return uploaded(c)
}()

let flat = spec.bulbs.flatMap { $0 }.map(Float.init), bulbs = flat.isEmpty ? nil : device.makeBuffer(bytes: flat, length: flat.count * 4)
let style: Double = ["classic": 0, "wedding": 1, "playful": 2][spec.style] ?? 0
let one = texture(.rgba16Float, width, height, [.renderTarget, .shaderRead]), deep = texture(.depth32Float, width, height, .renderTarget), sum = texture(.rgba32Float, width, height, [.shaderRead, .shaderWrite])
let map = texture(.depth32Float, 1536, 1536, [.renderTarget, .shaderRead])
let quarter = (max(1, width / 4), max(1, height / 4)), both: MTLTextureUsage = [.shaderRead, .shaderWrite]
let bright = texture(.rgba16Float, quarter.0, quarter.1, both), glow = texture(.rgba16Float, quarter.0, quarter.1, both), haze = texture(.rgba16Float, quarter.0, quarter.1, both)
let out = texture(.rgba8Unorm, width, height, both, shared: true)
let aspect = Double(width) / Double(height), closer = 2.0  // A thing at distance 2 as tall as 2 units fills the frame's height.
var pixels = Data(count: width * height * 4)
func luck(_ n: Int, _ of: Double) -> Double { let v = (Double(n) * of + spec.seed); return v - v.rounded(.down) }

/// One side of a sheet, as `Face` in the shader.
func face(_ n: Int, _ seconds: Double) -> [Double] {
    guard n < spec.pages.count else { return [0, 0, 0, 0, 0, 0, 0, 1] }
    let p = spec.pages[n]
    return [p.wide / 2, p.tall / 2, p.up, p.lean, p.picture == nil ? 0 : 1, notes[n] == nil ? 0 : min(1, max(0, (seconds - p.writes) / 1.1)), spec.foot, p.picture == nil ? 1 : 0]
}
for frame in spec.frames {
    autoreleasepool {
        guard let buffer = queue.makeCommandBuffer() else { fail("The GPU stopped.") }
        let count = frame.cameras.count, middle = frame.cameras[count / 2]
        for (index, camera) in frame.cameras.enumerated() {
            let turn = Double(index) * 2.39996 + spec.seed, share = ((Double(index) + 0.5) / Double(count)).squareRoot(), reach = frame.lens * share  // Round the lens like the seeds of a sunflower.
            let cover = frame.turns[index][0], sheets = Array(frame.turns[index][1...]), turned = sheets.reduce(0, +) / Double(max(1, sheets.count))
            let right = spec.thick * (1 - 0.6 * turned), left = spec.thick * 0.6 * turned
            let cam = [camera[0], camera[1], camera[2], closer, camera[3], camera[4], camera[5], frame.seconds, reach * cos(turn), reach * sin(turn), frame.focus, frame.lens * 2 / Double(count).squareRoot(), Double(width), Double(height), aspect, style,
                       (luck(index, 0.7548777) - 0.5) * 2 / Double(width), (luck(index, 0.5698403) - 0.5) * 2 / Double(height), spec.seed, 0,
                       -1.55 + 0.30 * share * cos(turn * 1.7 + 1), 3.1, 1.35 + 0.30 * share * sin(turn * 1.7 + 1), 0, pageWide, pageTall, right, left].map(Float.init)
            // What there is to draw: the sheets on the move, and the one lying uppermost on each side.
            var shown = sheets.indices.filter { sheets[$0] > 0 && sheets[$0] < 1 }
            if let last = sheets.lastIndex(where: { $0 >= 1 }) { shown.append(last) }
            shown.append(sheets.firstIndex { $0 <= 0 } ?? sheets.count)
            let boards: [[Double]] = [[0.010, 0, 0.010, 0, boardWide, boardTall, 0, 0],
                                      [0.010 + (0.022 + spec.thick) * (1 - cover), Double.pi * cover, 0.010, 0, boardWide, boardTall, 1, title == nil ? 0 : 1],
                                      [(0.042 + spec.thick) / 2 * (1 - cover) + 0.010 * cover, 0, (0.042 + spec.thick) / 2 * (1 - cover) + 0.010 * cover, 1, 0.016, boardTall, 0, 0]]
            func things(_ draw: MTLRenderCommandEncoder, _ suffix: String) {
                draw.setRenderPipelineState(draws["board" + suffix]!)
                for board in boards { let n = board.map(Float.init); draw.setVertexBytes(n, length: 32, index: 1); if suffix.isEmpty { draw.setFragmentBytes(n, length: 32, index: 1); draw.setFragmentTexture(title ?? nothing, index: 0) }; draw.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 36) }
                draw.setRenderPipelineState(draws["pile" + suffix]!)
                for side in [Float(1), 0] where side > 0.5 || left > 0.0005 { var side = side; draw.setVertexBytes(&side, length: 4, index: 1); draw.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 33 * 6) }
                draw.setRenderPipelineState(draws["leaf" + suffix]!)
                for sheet in shown {
                    let p = sheet < sheets.count ? sheets[sheet] : 0, a = sheet * 2, b = a + 1
                    // On the right the next to turn lies uppermost, on the left the last that did.
                    let numbers = ([p, Double(sheet), p > 0 && p < 1 ? 1 : 0, 0.0009 * (Double(sheets.count - sheet) * (1 - p) + Double(sheet + 1) * p)] + face(a, frame.seconds) + face(b, frame.seconds)).map(Float.init)
                    draw.setVertexBytes(numbers, length: numbers.count * 4, index: 1)
                    if suffix.isEmpty {
                        draw.setFragmentBytes(numbers, length: numbers.count * 4, index: 1)
                        for (slot, n) in [a, b].enumerated() { draw.setFragmentTexture(n < photos.count ? photos[n] : nothing, index: slot * 2); draw.setFragmentTexture((n < notes.count ? notes[n] : nil) ?? nothing, index: slot * 2 + 1) }
                    }
                    draw.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 2400)
                }
            }
            let dark = MTLRenderPassDescriptor()
            dark.depthAttachment.texture = map; dark.depthAttachment.loadAction = .clear; dark.depthAttachment.storeAction = .store; dark.depthAttachment.clearDepth = 1
            guard let shadow = buffer.makeRenderCommandEncoder(descriptor: dark) else { fail("The GPU stopped.") }
            shadow.setDepthStencilState(solid); shadow.setVertexBytes(cam, length: cam.count * 4, index: 0)
            things(shadow, "Shade"); shadow.endEncoding()

            let pass = MTLRenderPassDescriptor(), into = pass.colorAttachments[0]!
            into.texture = one; into.loadAction = .clear; into.storeAction = .store; into.clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
            pass.depthAttachment.texture = deep; pass.depthAttachment.loadAction = .clear; pass.depthAttachment.storeAction = .dontCare; pass.depthAttachment.clearDepth = 1
            guard let draw = buffer.makeRenderCommandEncoder(descriptor: pass) else { fail("The GPU stopped.") }
            draw.setDepthStencilState(solid); draw.setVertexBytes(cam, length: cam.count * 4, index: 0); draw.setFragmentBytes(cam, length: cam.count * 4, index: 0); draw.setFragmentTexture(map, index: 4)
            things(draw, "")
            draw.setRenderPipelineState(draws["table"]!); draw.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 144 * 6)
            draw.setDepthStencilState(over)
            if spec.strewn > 0 { draw.setRenderPipelineState(draws["strewn"]!); draw.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: spec.strewn) }
            if let bulbs { draw.setRenderPipelineState(draws["bulb"]!); draw.setVertexBuffer(bulbs, offset: 0, index: 1); draw.drawPrimitives(type: .point, vertexStart: 0, vertexCount: spec.bulbs.count) }
            draw.setRenderPipelineState(draws["dust"]!); draw.drawPrimitives(type: .point, vertexStart: 0, vertexCount: 900)
            draw.endEncoding()
            run("gather", [one, sum], sum, buffer, [1 / Float(count), index == 0 ? 1 : 0])
        }
        run("brights", [sum, bright], bright, buffer)
        blurred(bright, glow, Float(height) / 4 * 0.012, buffer); blurred(bright, haze, Float(height) / 4 * 0.07, buffer)
        run("finish", [sum, glow, haze, out], out, buffer, [Double(width), Double(height), aspect, style, frame.fade, frame.seconds, middle[4], closer].map(Float.init))
        buffer.commit(); buffer.waitUntilCompleted()
        if buffer.error != nil { fail("The GPU stopped: \(buffer.error!)") }
        pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
        FileHandle.standardOutput.write(pixels)
    }
}
