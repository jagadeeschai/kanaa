// A memory gallery on the GPU (memory_gallery_service.py): photos hang in the night air over still water, among lanterns
// and strings of lamps, and a camera flies from one to the next, then draws back to show them all.
// Every frame is the average of many moments seen from many points of a lens, as in title_sequence.swift, so whatever is
// near, far or rushing past is soft for the reason it is in a camera. Usage: memory_gallery SPEC.json, RGBA frames on stdout.
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import Metal
import MetalPerformanceShaders

func fail(_ words: String) -> Never { FileHandle.standardError.write((words + "\n").data(using: .utf8)!); exit(2) }

struct Print: Decodable { let picture: String; let at: [Double]; let yaw: Double; let wide: Double; let tall: Double; let sway: Double; let note: String; let writes: Double }  // Its middle, how it is turned, the picture's size, where in its swing it starts, its caption and when that is written.
struct Lamp: Decodable { let at: [Double]; let size: Double }
struct Words: Decodable { let lines: [String]; let at: [Double]; let wide: Double; let tall: Double }
struct Moment: Decodable {  // One frame. `cameras`: x, y, z, yaw, pitch and roll at each moment its shutter is open.
    let cameras: [[Double]]
    let focus: Double, lens: Double, fade: Double, words: Double, seconds: Double
}
struct Spec: Decodable {
    let width: Int, height: Int, seed: Double, style: String, water: Double
    let fonts: [String], latin: [String], tamil: String, hand: String, foot: Double
    let prints: [Print], lanterns: [Lamp], bulbs: [[Double]], cords: [[Double]]
    let words: Words?
    let frames: [Moment]
}
guard CommandLine.arguments.count == 2, let raw = FileManager.default.contents(atPath: CommandLine.arguments[1]) else { fail("usage: memory_gallery SPEC.json") }
let decoded: Spec
do { decoded = try JSONDecoder().decode(Spec.self, from: raw) } catch { fail("The gallery could not be read: \(error)") }
let spec = decoded, width = spec.width, height = spec.height

let source = """
#include <metal_stdlib>
using namespace metal;
struct Cam { float4 at; /* x y z, how much a thing at distance 1 is enlarged */ float4 turn; /* yaw pitch roll seconds */ float4 lens; /* offset x y, focus, blur between two places on the lens */ float4 size; /* w h aspect style */ float4 more; /* water, luck, luck, stride */ };
struct Thing { float4 at; /* x y z yaw */ float4 size; /* w h, sway, 1 reflected */ float4 more; };
constexpr sampler smooth(filter::linear, mip_filter::linear, address::clamp_to_edge);
static float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
static float3 lampOf(float style) { return style < 0.5 ? float3(1.0, 0.62, 0.26) : style < 1.5 ? float3(1.0, 0.70, 0.40) : float3(1.0, 0.80, 0.62); }

static float3 toCamera(float3 p, constant Cam &c) {
    float3 d = p - c.at.xyz; float cy = cos(c.turn.x), sy = sin(c.turn.x), cp = cos(c.turn.y), sp = sin(c.turn.y);
    float x = d.x * cy - d.z * sy, z = d.x * sy + d.z * cy;
    return float3(x, d.y * cp - z * sp, d.y * sp + z * cp);
}
// Through one point of the lens. What is in focus lands in the same place whichever point sees it.
static float4 seen(float3 q, constant Cam &c) {
    float2 s = c.at.w * (q.xy - c.lens.xy + c.lens.xy * q.z / c.lens.z);  // Not yet divided by q.z.
    float a = c.turn.z; s = float2(s.x * cos(a) - s.y * sin(a), s.x * sin(a) + s.y * cos(a));
    return float4(s.x / c.size.z, s.y, max(q.z - 0.06, -1.0) , q.z);
}
// How soft a thing is within one of the frame's many looks, in its own units: what the looks' spacing leaves, and a pixel.
static float softness(float ahead, constant Cam &c) { return abs(1.0 / ahead - 1.0 / c.lens.z) * c.lens.w * ahead + 1.1 * ahead / (c.at.w * c.size.y * 0.5); }
// Its picture in the water: upside down, and broken a little more the higher it hangs.
static float3 mirrored(float3 p, float on, constant Cam &c) {
    if (on < 0.5) return p;
    float high = max(0.0, p.y - c.more.x);
    return float3(p.x + (c.more.y - 0.5) * 0.050 * high, 2.0 * c.more.x - p.y + (c.more.z - 0.5) * 0.17 * high, p.z);
}

struct Sheet { float4 place [[position]]; float2 on; float ahead; float3 eye; float high; };
vertex Sheet sheetAt(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant Thing &b [[buffer(1)]]) {
    float2 uv = float2(v & 1, v >> 1), side = (uv - 0.5) * (b.size.xy + 0.5);
    float yaw = b.at.w + 0.020 * sin(c.turn.w * 0.8 + b.size.z), lean = 0.010 * sin(c.turn.w * 0.63 + b.size.z * 1.7);
    float3 p = b.at.xyz + float3(side.x * cos(yaw), side.y, -side.x * sin(yaw));
    p.x += lean * (side.y - b.size.y); p.z += lean * (side.y - b.size.y);
    Sheet out; out.high = p.y; p = mirrored(p, b.size.w, c);
    float3 q = toCamera(p, c); out.place = seen(q, c); out.on = side; out.ahead = max(q.z, 0.05); out.eye = p - c.at.xyz;
    return out;
}
static float boxed(float2 p, float2 half_, float round_) { float2 d = abs(p) - half_ + round_; return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0) - round_; }
fragment float4 sheetDrawn(Sheet in [[stage_in]], texture2d<float> picture [[texture(0)]], texture2d<float> ink [[texture(1)]], constant Cam &c [[buffer(0)]], constant Thing &b [[buffer(1)]]) {
    float soft = softness(in.ahead, c) + c.more.w * length(in.eye.xy) / in.ahead * 0.5;
    if (b.size.w > 0.5) soft += 0.02 + 0.03 * max(0.0, in.high - c.more.x);
    float2 half_ = b.size.xy * 0.5, inner = half_ - b.more.x - float2(0.0, b.more.y * 0.5), on = in.on - float2(0.0, b.more.y * 0.5);  // The photo is above the paper for its caption.
    float shown = smoothstep(soft, -soft, boxed(in.on, half_, 0.012));
    if (shown < 0.002) discard_fragment();
    float2 uv = float2(on.x, -on.y) / (2.0 * inner) + 0.5;
    float lod = max(picture.calculate_clamped_lod(smooth, uv), log2(max(1.0, soft * 1.2 * float(picture.get_width()) / (2.0 * inner.x))));
    float3 photo = picture.sample(smooth, uv, level(lod)).rgb;
    float within = smoothstep(soft, -soft, boxed(on, inner, 0.0));
    // Paper: warm white, a little shade where the picture is set into it.
    float3 paper = float3(0.93, 0.905, 0.86) * (0.95 + 0.05 * in.on.y / half_.y) * (1.0 - 0.18 * smoothstep(0.022, 0.0, boxed(on, inner, 0.0)));
    if (b.more.z > 0.0) {  // Its caption, in a blue-black pen, as far as it is written.
        float2 room = float2(2.0 * inner.x, b.more.x + b.more.y), at = float2(in.on.x / room.x + 0.5, 1.0 - (in.on.y + half_.y) / room.y);
        if (all(at > 0.0) && all(at < 1.0)) {
            float fine = max(ink.calculate_clamped_lod(smooth, at), log2(max(1.0, soft * 0.9 * float(ink.get_width()) / room.x)));
            paper = mix(paper, float3(0.085, 0.10, 0.20), ink.sample(smooth, at, level(fine)).r * 0.92 * smoothstep(0.0, 0.03, b.more.z * 1.04 - at.x));
        }
    }
    float3 colour = mix(paper, photo, within);
    // Lit by the lamps round it, and fully once the camera stands before it.
    float near = smoothstep(6.5, 2.9, in.ahead), top = 0.5 + 0.5 * in.on.y / half_.y;
    float3 warm = mix(float3(1.0), lampOf(c.size.w), 0.42 * (1.0 - near));
    colour *= warm * mix(0.52 + 0.30 * top, 1.0, near);
    float sheen = exp(-pow((in.on.x * 0.8 + in.on.y * 0.5 - (in.eye.x * 1.6 + 0.9)) / 0.20, 2.0));
    colour += 0.05 * sheen * lampOf(c.size.w);
    float kept = 1.0;
    if (b.size.w > 0.5) kept = 0.80 * exp(-0.38 * max(0.0, in.high - c.more.x));
    kept *= smoothstep(0.10, 0.55, in.ahead);  // One the camera brushes past is gone before it can cover the view.
    shown *= b.size.w > 0.5 ? 1.0 : smoothstep(0.10, 0.55, in.ahead);
    return float4(colour * shown * kept, shown * (b.size.w > 0.5 ? 0.85 : 1.0));
}

// Lanterns: paper globes with a flame inside, and the light round them.
struct Globe { float4 place [[position]]; float2 on; float soft; float dim; };
vertex Globe globeAt(uint v [[vertex_id]], constant Cam &c [[buffer(0)]], constant Thing &b [[buffer(1)]]) {
    float2 uv = float2(v & 1, v >> 1) * 2.0 - 1.0; float grown = b.more.x;
    float3 at = b.at.xyz; at.x += 0.03 * sin(c.turn.w * 0.5 + b.size.z); at.y += 0.02 * sin(c.turn.w * 0.7 + b.size.z * 2.0);
    float high = max(0.0, at.y - c.more.x); at = mirrored(at, b.size.w, c);
    float3 q = toCamera(at, c); float ahead = max(q.z, 0.05);
    Globe out; out.soft = softness(ahead, c) / b.size.x + (b.size.w > 0.5 ? 0.12 : 0.0);
    q.xy += uv * b.size.x * grown * (1.0 + (grown < 1.5 ? out.soft : 0.0)); out.place = seen(q, c);
    out.on = uv * grown * (1.0 + (grown < 1.5 ? out.soft : 0.0)); if (b.size.w > 0.5) out.on.y = -out.on.y;
    out.dim = (b.size.w > 0.5 ? 0.70 * exp(-0.22 * high) : 1.0) * smoothstep(0.25, 0.9, ahead) * (0.94 + 0.06 * sin(c.turn.w * 7.0 + b.size.z * 9.0)) * mix(1.0, 0.55, smoothstep(8.0, 26.0, ahead));
    return out;
}
fragment float4 globeDrawn(Globe in [[stage_in]], constant Cam &c [[buffer(0)]]) {
    float2 p = in.on * float2(1.0, 1.12); float r = length(p), shown = smoothstep(1.0 + in.soft, 1.0 - in.soft, r);
    if (shown < 0.002) discard_fragment();
    float z = sqrt(max(0.0, 1.0 - r * r)), ribs = 0.90 + 0.10 * cos(asin(clamp(p.y, -1.0, 1.0)) * 22.0);
    float flame = exp(-dot(p - float2(0.0, -0.30), p - float2(0.0, -0.30)) * 1.7);
    float3 colour = lampOf(c.size.w) * (0.34 + 0.55 * z) * ribs + float3(1.0, 0.80, 0.50) * flame * 0.95;
    colour *= 1.0 - 0.85 * smoothstep(0.86, 0.93, abs(p.y)) * step(abs(p.x), 0.42);  // Its rings at top and bottom.
    return float4(colour * 1.35 * in.dim, 1.0) * shown;
}
fragment float4 haloDrawn(Globe in [[stage_in]], constant Cam &c [[buffer(0)]], constant Thing &b [[buffer(1)]]) {
    float r = length(in.on) / b.more.x; return float4(lampOf(c.size.w) * 0.15 * pow(saturate(1.0 - r), 2.6) * in.dim, 0.0);
}

// Cords and wires: from one point to another, never thinner than can be seen.
struct Wire { float4 place [[position]]; float across; float much; };
vertex Wire wireAt(uint v [[vertex_id]], uint n [[instance_id]], constant Cam &c [[buffer(0)]], constant float4 *ends [[buffer(1)]]) {
    float3 a = toCamera(ends[n * 2].xyz, c), b = toCamera(ends[n * 2 + 1].xyz, c); Wire out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.across = 0.0; out.much = 0.0;
    if (a.z < 0.1 && b.z < 0.1) return out;
    if (a.z < 0.1) a = mix(b, a, (b.z - 0.1) / (b.z - a.z)); if (b.z < 0.1) b = mix(a, b, (a.z - 0.1) / (a.z - b.z));
    float2 way = normalize(b.xy / b.z - a.xy / a.z + 1e-6), side = float2(-way.y, way.x); float3 q = (v >> 1) ? b : a;
    float own = ends[n * 2].w, wide = max(own, softness(q.z, c)); out.across = float(v & 1) * 2.0 - 1.0; out.much = own / wide * smoothstep(0.3, 1.0, q.z) * 0.8;
    q.xy += side * out.across * wide; out.place = seen(q, c); return out;
}
fragment float4 wireDrawn(Wire in [[stage_in]]) { float shown = in.much * smoothstep(1.0, 0.4, abs(in.across)); return float4(float3(0.10, 0.075, 0.05) * shown, shown); }

// Small lamps on the strings (given), and dust or petals in the air (made up round the camera).
struct Speck { float4 place [[position]]; float size [[point_size]]; float3 glow; };
static Speck speck(float3 q, float r, float3 light, float most, constant Cam &c) {
    Speck out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.size = 1.0; out.glow = 0.0;
    if (q.z < 0.12) return out;
    float per = c.at.w / q.z * c.size.y * 0.5, blur = abs(1.0 / q.z - 1.0 / c.lens.z) * c.lens.w * c.at.w * c.size.y * 0.5, own = max(0.8 * c.size.y / 1080.0, r * per), wide = min(sqrt(own * own + 2.2 * blur * blur), most * c.size.y / 1080.0);
    out.place = seen(q, c); out.size = 2.0 * wide + 1.0; out.glow = light * (own * own) / (wide * wide); return out;
}
vertex Speck bulbAt(uint n [[vertex_id]], constant Cam &c [[buffer(0)]], constant float4 *bulbs [[buffer(1)]], constant float &under [[buffer(2)]]) {
    float3 p = bulbs[n].xyz; float high = max(0.0, p.y - c.more.x), own = hash(float(n) * 0.71 + 3.0);
    float3 q = toCamera(mirrored(p, under, c), c);
    float shine = (under > 0.5 ? 0.75 * exp(-0.20 * high) : 1.0) * (0.82 + 0.18 * sin(c.turn.w * (1.0 + 2.0 * own) + own * 50.0)) * smoothstep(0.4, 1.4, q.z);
    float wide = 1.0 + 1.4 * under * smoothstep(0.1, 1.0, high);  // Broken up by the water.
    return speck(q, bulbs[n].w * wide, mix(lampOf(c.size.w), float3(1.0, 0.86, 0.62), 0.45) * 2.6 * shine / wide, 90.0, c);
}
vertex Speck dustAt(uint n [[vertex_id]], constant Cam &c [[buffer(0)]]) {
    float id = float(n) + 11.0; float3 own = float3(hash(id), hash(id + 0.37), hash(id + 0.71)), room = float3(9.0, 5.0, 11.0);
    float3 p = own * room + 0.12 * float3(sin(c.turn.w * (0.3 + own.y) + own.x * 40.0), cos(c.turn.w * (0.25 + own.x) + own.z * 40.0), sin(c.turn.w * 0.2 + own.y * 30.0));
    p.y += c.turn.w * 0.05 * (0.4 + own.x);
    float3 low = c.at.xyz - room * 0.5; p = low + fract((p - low) / room) * room;  // What it leaves behind comes round again ahead.
    float3 q = toCamera(p, c); float edge = smoothstep(5.0, 3.4, length(p - c.at.xyz)) * smoothstep(0.15, 0.6, q.z) * step(c.more.x, p.y);
    float glint = 0.3 + 0.7 * pow(0.5 + 0.5 * sin(c.turn.w * (1.0 + 3.0 * own.x) + own.y * 50.0), 3.0);
    return speck(q, 0.0028 + 0.0035 * own.z, lampOf(c.size.w) * 0.85 * glint * edge, 50.0, c);
}
fragment float4 speckDrawn(Speck in [[stage_in]], float2 at [[point_coord]]) { return float4(in.glow * smoothstep(0.5, 0.30, length(at - 0.5)), 0.0); }

struct Letter { float4 place [[position]]; float2 uv; float layer; float ahead; };
vertex Letter letterAt(uint v [[vertex_id]], uint n [[instance_id]], constant Cam &c [[buffer(0)]], constant Thing &b [[buffer(1)]]) {
    float2 uv = float2(v & 1, v >> 1), side = (uv - 0.5) * b.size.xy; float layer = float(n) / 11.0;
    float3 p = mirrored(b.at.xyz + float3(side, (1.0 - layer) * 0.07), b.size.w, c), q = toCamera(p, c);
    Letter out; out.place = seen(q, c); out.uv = float2(uv.x, 1.0 - uv.y); out.layer = layer; out.ahead = max(q.z, 0.05); return out;
}
fragment float4 letterDrawn(Letter in [[stage_in]], texture2d<float> shape [[texture(0)]], constant Cam &c [[buffer(0)]], constant Thing &b [[buffer(1)]]) {
    float soft = softness(in.ahead, c) + c.more.w + (b.size.w > 0.5 ? 0.05 : 0.0), lod = max(shape.calculate_clamped_lod(smooth, in.uv), log2(max(1.0, soft * float(shape.get_width()) / b.size.x)));
    float s = shape.sample(smooth, in.uv, level(lod)).r; if (s < 0.004) discard_fragment();
    float2 px = 1.6 / float2(shape.get_width(), shape.get_height()); float up = shape.sample(smooth, in.uv - float2(0.0, px.y * 2.0), level(lod + 1.0)).r - shape.sample(smooth, in.uv + float2(0.0, px.y * 2.0), level(lod + 1.0)).r;
    float sweep = exp(-pow((in.uv.x + in.uv.y * 0.25 - fract(c.turn.w * 0.16) * 2.2 + 0.4) / 0.10, 2.0));
    float3 gold = mix(float3(0.86, 0.50, 0.16), float3(1.0, 0.86, 0.56), smoothstep(0.9, 0.1, in.uv.y)) * 0.98 - up * float3(0.45, 0.40, 0.30) + sweep * 0.40;
    if (in.layer < 0.999) gold *= 0.10 + 0.28 * in.layer;
    float shown = s * b.more.y * smoothstep(0.25, 1.1, in.ahead), kept = b.size.w > 0.5 ? 0.30 : 1.0;
    return float4(max(gold, 0.0) * shown * kept, shown * kept);
}

struct Whole { float4 at; float4 turn; float4 size; float4 more; /* fade, seconds, seed, water */ };
kernel void gather(texture2d<float> one [[texture(0)]], texture2d<float, access::read_write> sum [[texture(1)]], constant float2 &share [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    sum.write((share.y > 0.5 ? float4(0.0) : sum.read(id)) + one.read(id) * share.x, id);
}
static float noise(float x) { float i = floor(x), f = x - i; f = f * f * (3.0 - 2.0 * f); return mix(hash(i), hash(i + 1.0), f); }
// The night all round: deep above, a glow low down, and trees standing dark against it.
static float3 night(float3 d, float seed, float style) {
    float up = d.y / length(d.xz), round_ = atan2(d.x, d.z);
    float3 deep = style < 0.5 ? float3(0.022, 0.040, 0.105) : style < 1.5 ? float3(0.020, 0.045, 0.120) : float3(0.050, 0.034, 0.095), glow = style < 0.5 ? float3(0.400, 0.215, 0.135) : style < 1.5 ? float3(0.110, 0.190, 0.340) : float3(0.460, 0.215, 0.235);
    float3 colour = deep + glow * exp(-max(up, 0.0) * 5.0) * (0.75 + 0.25 * cos(round_));
    float trees = 0.10 + 0.09 * noise(round_ * 5.0 + seed * 30.0) + 0.05 * noise(round_ * 17.0) + 0.022 * noise(round_ * 61.0) + 0.010 * noise(round_ * 170.0);
    colour = mix(colour, deep * 0.42 + glow * 0.05, smoothstep(0.012, -0.012, up - trees));
    float2 cell = float2(round_ * 60.0, up * 60.0), at = floor(cell); float own = hash(at.x * 1.7 + at.y * 57.3);  // A few stars.
    colour += step(0.93, own) * smoothstep(0.09, 0.02, length(cell - at - 0.5 + 0.35 * (float2(hash(own * 91.0), hash(own * 37.0)) - 0.5))) * smoothstep(0.32, 0.75, up) * 0.55 * hash(own * 13.0);
    return colour;
}
kernel void brights(texture2d<float> sum [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], uint2 id [[thread_position_in_grid]]) {
    float3 c = sum.sample(smooth, (float2(id) + 0.5) / float2(out.get_width(), out.get_height()), level(0.0)).rgb;
    out.write(float4(max(c - 0.98, 0.0) * 0.9 + 0.03 * c, 1.0), id);
}
kernel void finish(texture2d<float> sum [[texture(0)]], texture2d<float> glow [[texture(1)]], texture2d<float> haze [[texture(2)]], texture2d<float, access::write> out [[texture(3)]], constant Whole &w [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float2 size = float2(out.get_width(), out.get_height()), uv = (float2(id) + 0.5) / size;
    float2 s = float2((uv.x * 2.0 - 1.0) * w.size.z, 1.0 - uv.y * 2.0) / w.at.w; float a = -w.turn.z; s = float2(s.x * cos(a) - s.y * sin(a), s.x * sin(a) + s.y * cos(a));
    float cy = cos(w.turn.x), sy = sin(w.turn.x), cp = cos(w.turn.y), sp = sin(w.turn.y);
    float y = s.y * cp + sp, z = cp - s.y * sp; float3 d = float3(s.x * cy + z * sy, y, -s.x * sy + z * cy);
    float3 colour;
    if (d.y >= 0.0) colour = night(d, w.more.z, w.size.w);
    else {  // Still water: the same night upside down, with a slow swell in it.
        float far = (w.at.y - w.more.w) / max(1e-3, -d.y / length(d.xz)); float2 on = w.at.xz + normalize(d.xz) * min(far, 60.0);
        float swell = sin(on.y * 7.0 + w.more.y * 0.9 + 1.7 * sin(on.x * 2.1)) * 0.5 + sin(on.x * 11.0 - w.more.y * 0.7 + on.y * 3.0) * 0.5;
        float3 r = float3(d.x, -d.y + 0.020 * swell * length(d.xz) / (1.0 + 0.05 * far), d.z); r.y = max(r.y, 0.0);
        colour = night(r, w.more.z, w.size.w) * (0.80 + 0.16 * swell / (1.0 + 0.1 * far));
    }
    float4 front = sum.read(id);
    colour = colour * (1.0 - front.a) + front.rgb + glow.sample(smooth, uv, level(0.0)).rgb * 0.55 + haze.sample(smooth, uv, level(0.0)).rgb * 0.9;
    colour *= 1.0 - 0.30 * smoothstep(0.42, 0.85, length((uv - 0.5) * float2(1.0, 0.95)));
    float3 over = max(colour - 0.82, 0.0); colour = min(colour, 0.82) + 0.18 * (1.0 - exp(-over / 0.18));  // Photos keep their own colours; only the lamps are held back.
    colour += (hash(float(id.x) * 0.731 + float(id.y) * 3.17 + fract(w.more.y) * 61.0) - 0.5) * 0.014;
    out.write(float4(clamp(colour * w.more.x, 0.0, 1.0), 1.0), id);
}
"""

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { fail("No GPU found.") }
let over: MTLBlendFactor = .oneMinusSourceAlpha
var draws: [String: MTLRenderPipelineState] = [:], kernels: [String: MTLComputePipelineState] = [:]
do {
    let library = try device.makeLibrary(source: source, options: nil)
    for (name, vertex, fragment, kept) in [("sheet", "sheetAt", "sheetDrawn", over), ("globe", "globeAt", "globeDrawn", over), ("halo", "globeAt", "haloDrawn", .one), ("wire", "wireAt", "wireDrawn", over),
                                           ("bulb", "bulbAt", "speckDrawn", .one), ("dust", "dustAt", "speckDrawn", .one), ("letter", "letterAt", "letterDrawn", over)] as [(String, String, String, MTLBlendFactor)] {
        let d = MTLRenderPipelineDescriptor()
        d.vertexFunction = library.makeFunction(name: vertex); d.fragmentFunction = library.makeFunction(name: fragment)
        let into = d.colorAttachments[0]!
        into.pixelFormat = .rgba16Float; into.isBlendingEnabled = true
        into.sourceRGBBlendFactor = .one; into.sourceAlphaBlendFactor = .one; into.destinationRGBBlendFactor = kept; into.destinationAlphaBlendFactor = kept
        draws[name] = try device.makeRenderPipelineState(descriptor: d)
    }
    for name in ["gather", "brights", "finish"] { kernels[name] = try device.makeComputePipelineState(function: library.makeFunction(name: name)!) }
} catch { fail("Could not set up the GPU: \(error)") }

func texture(_ format: MTLPixelFormat, _ width: Int, _ height: Int, _ usage: MTLTextureUsage, mips: Bool = false, shared: Bool = false) -> MTLTexture {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: mips)
    d.usage = usage; d.storageMode = shared ? .shared : .private
    guard let t = device.makeTexture(descriptor: d) else { fail("The gallery is too big for the GPU.") }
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
func uploaded(_ canvas: CGContext, _ format: MTLPixelFormat = .rgba8Unorm) -> MTLTexture {
    let t = texture(format, canvas.width, canvas.height, .shaderRead, mips: true, shared: true)
    t.replace(region: MTLRegionMake2D(0, 0, canvas.width, canvas.height), mipmapLevel: 0, withBytes: canvas.data!, bytesPerRow: canvas.bytesPerRow)
    let buffer = queue.makeCommandBuffer()!, blit = buffer.makeBlitCommandEncoder()!
    blit.generateMipmaps(for: t); blit.endEncoding(); buffer.commit(); buffer.waitUntilCompleted()
    return t
}
func canvas(_ width: Int, _ height: Int) -> CGContext {
    guard let space = CGColorSpace(name: CGColorSpace.sRGB), let c = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fail("Out of memory.") }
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
let pictures = spec.prints.map { picture($0.picture) }

for path in spec.fonts { CTFontManagerRegisterFontsForURL(URL(fileURLWithPath: path) as CFURL, .process, nil) }
let latin = spec.latin.first { wanted in let font = CTFontCreateWithName(wanted as CFString, 20, nil); return (CTFontCopyPostScriptName(font) as String) == wanted || (CTFontCopyFamilyName(font) as String) == wanted } ?? "Helvetica-Bold"
func isTamil(_ c: Unicode.Scalar) -> Bool { (0x0B80...0x0BFF).contains(c.value) || c.value == 0x200C || c.value == 0x200D }
func laid(_ text: String, _ size: Double, _ own: String? = nil) -> CTLine {
    let whole = NSMutableAttributedString(string: text), scalars = text.unicodeScalars
    var start = scalars.startIndex
    while start < scalars.endIndex {
        let tamil = isTamil(scalars[start]); var end = start
        while end < scalars.endIndex, isTamil(scalars[end]) == tamil { end = scalars.index(after: end) }
        whole.addAttribute(kCTFontAttributeName as NSAttributedString.Key, value: CTFontCreateWithName((own ?? (tamil ? spec.tamil : latin)) as CFString, size * (tamil || own != nil ? 1 : 0.86), nil), range: NSRange(start..<end, in: text))
        start = end
    }
    whole.addAttribute(kCTForegroundColorAttributeName as NSAttributedString.Key, value: CGColor(red: 1, green: 1, blue: 1, alpha: 1), range: NSRange(location: 0, length: whole.length))
    return CTLineCreateWithAttributedString(whole)
}
/// A caption by hand, in the middle of the paper under its photo, as large as fits.
func written(_ print: Print) -> MTLTexture? {
    if print.note.isEmpty { return nil }
    let mat = 0.045 * max(print.wide, print.tall), across = 1600.0, c = canvas(Int(across), Int(across * (spec.foot + mat) / print.wide)), high = Double(c.height)
    func measured(_ size: Double) -> (CTLine, Double, Double, Double) { let line = laid(print.note, size, spec.hand); var up: CGFloat = 0, down: CGFloat = 0; let w = CTLineGetTypographicBounds(line, &up, &down, nil); return (line, w, Double(up), Double(down)) }
    let most = high * 0.55, (line, wide, up, down) = measured(most * min(1, across * 0.94 / measured(most).1))
    c.translateBy(x: across / 2, y: high * 0.50); c.rotate(by: 0.012)  // Nobody writes quite level.
    c.textPosition = CGPoint(x: -wide / 2, y: -(up - down) / 2); CTLineDraw(line, c)
    return uploaded(c)
}
let notes = spec.prints.map(written)
let title: (shape: MTLTexture, wide: Double, tall: Double)? = spec.words.map { words in
    let size = 300.0, lines = words.lines.map { laid($0, size) }
    let measured = lines.map { line -> (Double, Double, Double) in var up: CGFloat = 0, down: CGFloat = 0; let w = CTLineGetTypographicBounds(line, &up, &down, nil); return (w, Double(up), Double(down)) }
    let edge = 50.0, wide = (measured.map(\.0).max() ?? 1) + 2 * edge, tall = measured.reduce(0) { $0 + $1.1 + $1.2 } + 2 * edge, scale = min(1, 4000 / wide)
    let c = canvas(Int(wide * scale), Int(tall * scale)); c.scaleBy(x: scale, y: scale)
    var y = tall - edge
    for (n, line) in lines.enumerated() { y -= measured[n].1; c.textPosition = CGPoint(x: (wide - measured[n].0) / 2, y: y); CTLineDraw(line, c); y -= measured[n].2 }
    let fit = min(words.wide / wide, words.tall / tall)
    return (uploaded(c), wide * fit, tall * fit)
}

func floats(_ rows: [[Double]]) -> MTLBuffer? { let flat = rows.flatMap { $0 }.map(Float.init); return flat.isEmpty ? nil : device.makeBuffer(bytes: flat, length: flat.count * 4) }
let bulbs = floats(spec.bulbs), cords = floats(spec.cords)  // Each cord is two rows: x y z and how thick.
let style: Float = ["lamps": 0, "moon": 1, "rose": 2][spec.style] ?? 0
let one = texture(.rgba16Float, width, height, [.renderTarget, .shaderRead]), sum = texture(.rgba32Float, width, height, [.shaderRead, .shaderWrite])
let quarter = (max(1, width / 4), max(1, height / 4)), both: MTLTextureUsage = [.shaderRead, .shaderWrite]
let bright = texture(.rgba16Float, quarter.0, quarter.1, both), glow = texture(.rgba16Float, quarter.0, quarter.1, both), haze = texture(.rgba16Float, quarter.0, quarter.1, both)
let out = texture(.rgba8Unorm, width, height, both, shared: true)
let aspect = Double(width) / Double(height), closer = 2.0  // A thing at distance 2 as tall as 2 units fills the frame's height.
var pixels = Data(count: width * height * 4)
func luck(_ n: Int, _ of: Double) -> Double { let v = (Double(n) * of + spec.seed); return v - v.rounded(.down) }

enum Kind { case sheet(Int), lantern(Int), words }
for frame in spec.frames {
    autoreleasepool {
        guard let buffer = queue.makeCommandBuffer() else { fail("The GPU stopped.") }
        let count = frame.cameras.count, first = frame.cameras[0], last = frame.cameras[count - 1], middle = frame.cameras[count / 2]
        let stride = (pow(last[0] - first[0], 2) + pow(last[1] - first[1], 2) + pow(last[2] - first[2], 2)).squareRoot() / Double(max(1, count - 1)) * 1.5
        func ahead(_ at: [Double]) -> Double { (at[0] - middle[0]) * sin(middle[3]) + (at[2] - middle[2]) * cos(middle[3]) }
        var things: [(Double, Kind)] = spec.prints.indices.map { (ahead(spec.prints[$0].at), .sheet($0)) } + spec.lanterns.indices.map { (ahead(spec.lanterns[$0].at), .lantern($0)) }
        if let words = spec.words, frame.words > 0.002 { things.append((ahead(words.at), .words)) }
        things = things.filter { $0.0 > -1.2 }.sorted { $0.0 > $1.0 }
        for (index, camera) in frame.cameras.enumerated() {
            let turn = Double(index) * 2.39996 + spec.seed, reach = frame.lens * ((Double(index) + 0.5) / Double(count)).squareRoot()  // Round the lens like the seeds of a sunflower.
            let cam = [camera[0], camera[1], camera[2], closer, camera[3], camera[4], camera[5], frame.seconds, reach * cos(turn), reach * sin(turn), frame.focus, frame.lens * 2 / Double(count).squareRoot(),
                       Double(width), Double(height), aspect, Double(style), spec.water, luck(index, 0.7548777), luck(index, 0.5698403), stride].map(Float.init)
            let pass = MTLRenderPassDescriptor(), into = pass.colorAttachments[0]!
            into.texture = one; into.loadAction = .clear; into.storeAction = .store; into.clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
            guard let draw = buffer.makeRenderCommandEncoder(descriptor: pass) else { fail("The GPU stopped.") }
            draw.setVertexBytes(cam, length: cam.count * 4, index: 0); draw.setFragmentBytes(cam, length: cam.count * 4, index: 0)
            func thing(_ name: String, _ numbers: [Double], instances: Int = 1) {
                let n = numbers.map(Float.init)
                draw.setRenderPipelineState(draws[name]!); draw.setVertexBytes(n, length: n.count * 4, index: 1); draw.setFragmentBytes(n, length: n.count * 4, index: 1)
                draw.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: instances)
            }
            func strung(_ under: Float) {
                guard let bulbs else { return }
                var under = under
                draw.setRenderPipelineState(draws["bulb"]!); draw.setVertexBuffer(bulbs, offset: 0, index: 1); draw.setVertexBytes(&under, length: 4, index: 2)
                draw.drawPrimitives(type: .point, vertexStart: 0, vertexCount: spec.bulbs.count)
            }
            for under in [1.0, 0.0] {  // What the water shows, then what is above it.
                if under < 0.5, let cords { draw.setRenderPipelineState(draws["wire"]!); draw.setVertexBuffer(cords, offset: 0, index: 1); draw.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: spec.cords.count / 2) }
                strung(Float(under))
                for (_, kind) in things {
                    switch kind {
                    case .sheet(let n):
                        let p = spec.prints[n], mat = 0.045 * max(p.wide, p.tall)
                        draw.setFragmentTexture(pictures[n], index: 0)
                        draw.setFragmentTexture(notes[n] ?? pictures[n], index: 1)
                        thing("sheet", p.at + [p.yaw, p.wide + 2 * mat, p.tall + 2 * mat + spec.foot, p.sway, under, mat, spec.foot, notes[n] == nil ? 0 : min(1, max(0, (frame.seconds - p.writes) / 1.1)), 0])
                    case .lantern(let n):
                        let l = spec.lanterns[n], numbers = l.at + [0, l.size, l.size, Double(n) * 2.1, under]
                        thing("halo", numbers + [4.5, 0, 0, 0]); thing("globe", numbers + [1, 0, 0, 0])
                    case .words:
                        guard let words = spec.words, let title else { break }
                        draw.setFragmentTexture(title.shape, index: 0)
                        thing("letter", words.at + [0, title.wide, title.tall, 0, under, 0, frame.words, 0, 0], instances: 12)
                    }
                }
            }
            draw.setRenderPipelineState(draws["dust"]!); draw.drawPrimitives(type: .point, vertexStart: 0, vertexCount: 2600)
            draw.endEncoding()
            run("gather", [one, sum], sum, buffer, [1 / Float(count), index == 0 ? 1 : 0])
        }
        run("brights", [sum, bright], bright, buffer)
        blurred(bright, glow, Float(height) / 4 * 0.012, buffer); blurred(bright, haze, Float(height) / 4 * 0.07, buffer)
        let whole = [middle[0], middle[1], middle[2], closer, middle[3], middle[4], middle[5], 0, Double(width), Double(height), aspect, Double(style), frame.fade, frame.seconds, spec.seed, spec.water].map(Float.init)
        run("finish", [sum, glow, haze, out], out, buffer, whole)
        buffer.commit(); buffer.waitUntilCompleted()
        if buffer.error != nil { fail("The GPU stopped: \(buffer.error!)") }
        pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
        FileHandle.standardOutput.write(pixels)
    }
}
