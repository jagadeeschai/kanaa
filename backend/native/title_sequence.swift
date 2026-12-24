// A film's title sequence on the GPU (title_sequence_service.py): a camera flies through dust and light past the makers'
// names, solid 3D letters standing in the air, to the film's own name, and on through that into the first scene.
// Every frame is the average of many moments seen from many points of a lens, so what is out of focus or rushes past is
// soft for the same reason it is in a camera. Usage: title_sequence SPEC.json, writing RGBA frames on stdout.
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import Metal
import MetalPerformanceShaders

func fail(_ words: String) -> Never { FileHandle.standardError.write((words + "\n").data(using: .utf8)!); exit(2) }

struct Line: Decodable { let text: String; let kind: String; let size: Double }  // kind: label, name or title; size in the card's own units.
struct Card: Decodable {
    let lines: [Line]
    let at: [Double]  // Where it stands: across, up and ahead,
    let yaw: Double  // and how far it is turned.
    let wide: Double, tall: Double  // The most room its words may take, in the same units.
    let title: Bool
}
struct Moment: Decodable {  // One frame. `cameras`: x, y, z and roll at each moment its shutter is open.
    let cameras: [[Double]]
    let focus: Double, lens: Double  // How far it is sharp, and how wide the lens is open.
    let scene: Int  // Which of the scene's pictures is seen: it moves on while the camera comes out into it.
    let light: Double, dark: Double, soft: Double, near: Double, fade: Double, burst: Double, seconds: Double
}
struct Spec: Decodable {
    let width: Int, height: Int, seed: Double, style: String
    let fonts: [String], latin: [String], tamil: [String: String]
    let scenes: [String], view: [Double]
    let cards: [Card], frames: [Moment]
}
guard CommandLine.arguments.count == 2, let raw = FileManager.default.contents(atPath: CommandLine.arguments[1]) else { fail("usage: title_sequence SPEC.json") }
let decoded: Spec
do { decoded = try JSONDecoder().decode(Spec.self, from: raw) } catch { fail("The title sequence could not be read: \(error)") }
let spec = decoded, width = spec.width, height = spec.height

let source = """
#include <metal_stdlib>
using namespace metal;
struct Cam { float4 at; /* x y z roll */ float4 lens; /* offset x y, focus, how much a thing at distance 1 is enlarged */ float4 size; /* w h aspect seconds */ float4 light; /* x y z strength */ float4 more; /* seed, style, blur a moment, burst */ };
struct Board { float4 at; /* x y z yaw */ float4 size; /* w h depth slices */ float4 more; /* title */ };
constexpr sampler smooth(filter::linear, mip_filter::linear, address::clamp_to_zero);
constexpr sampler mirrored(filter::linear, mip_filter::linear, address::mirrored_repeat);
static float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
static float3 metalOf(float style) { return style < 0.5 ? float3(1.0, 0.72, 0.33) : style < 1.5 ? float3(0.80, 0.88, 1.0) : float3(1.0, 0.50, 0.20); }
static float3 lightOf(float style) { return style < 0.5 ? float3(1.0, 0.76, 0.45) : style < 1.5 ? float3(0.62, 0.78, 1.0) : float3(1.0, 0.42, 0.13); }

// Through the lens: a point of the air to the frame. Points in focus land together whichever part of the lens saw them.
static float4 seen(float3 p, constant Cam &c) {
    float3 q = p - c.at.xyz;
    float z = q.z;
    float2 s = c.lens.w * (q.xy - c.lens.xy) / max(z, 0.02) + c.lens.w * c.lens.xy / c.lens.z;
    float a = c.at.w; s = float2(s.x * cos(a) - s.y * sin(a), s.x * sin(a) + s.y * cos(a));
    return float4(s.x / c.size.z, s.y, 0.0, 1.0);
}
struct Letter { float4 place [[position]]; float2 uv; float layer; float3 eye; float far; float yaw; };
vertex Letter letterAt(uint v [[vertex_id]], uint n [[instance_id]], constant Cam &c [[buffer(0)]], constant Board &b [[buffer(1)]]) {
    float2 uv = float2(v & 1, v >> 1), side = (uv - 0.5) * b.size.xy;
    float layer = b.size.w > 1.5 ? float(n) / (b.size.w - 1.0) : 1.0, deep = (1.0 - layer) * b.size.z;
    float3 p = b.at.xyz + float3(side.x * cos(b.at.w) + deep * sin(b.at.w), side.y, -side.x * sin(b.at.w) + deep * cos(b.at.w));
    Letter out; out.place = seen(p, c); out.uv = float2(uv.x, 1.0 - uv.y); out.layer = layer; out.eye = p - c.at.xyz; out.far = b.at.z - c.at.z; out.yaw = b.at.w;
    if (p.z - c.at.z < 0.04) out.place = float4(-9.0, -9.0, 0.0, 1.0);
    return out;
}
// A dark studio round the letters: a pale ceiling, a low glow, and two long lamps that slide along them as the camera moves.
static float3 studio(float3 r, float3 tint, float slide) {
    float sky = smoothstep(-0.35, 0.75, r.y);
    float3 light = mix(float3(0.05, 0.04, 0.045), float3(0.80), sky * sky) + tint * 0.30 * exp(-pow((r.y + 0.32) / 0.16, 2.0));
    float lamp = exp(-pow((r.x * 0.9 + r.y * 0.45 - slide) / 0.13, 2.0)), second = exp(-pow((r.x * 0.8 - r.y * 0.5 + 0.7 - slide * 0.6) / 0.07, 2.0));
    return light + 2.3 * lamp * float3(1.0, 0.96, 0.90) + 0.9 * second;
}
fragment float4 letterDrawn(Letter in [[stage_in]], texture2d<float> shape [[texture(0)]], constant Cam &c [[buffer(0)]], constant Board &b [[buffer(1)]]) {
    float ahead = max(0.05, in.eye.z), blur = abs(1.0 / ahead - 1.0 / c.lens.z) * c.more.z;
    // Out of focus, each of the few places on the lens sees softened letters, so together they are smooth and not a row of copies.
    float rushing = b.more.y * length(in.eye.xy) / ahead;  // And how far it moves between two of the frame's moments.
    float lod = max(shape.calculate_clamped_lod(smooth, in.uv), log2(max(1.0, (blur * ahead + rushing) * float(shape.get_width()) / b.size.x)));
    float4 s = shape.sample(smooth, in.uv, level(lod));  // The slope of its rounded edge, how much of it is letter, and which part is a role.
    if (s.b < 0.004) discard_fragment();
    float3 tint = metalOf(c.more.y), view = normalize(in.eye);
    float front = step(0.999, in.layer), role = s.a / max(s.b, 0.01);
    float3 n = front > 0.5 ? normalize(float3(s.rg * 1.5, -1.0) + float3(0.0, (0.5 - in.uv.y) * 0.55, 0.0)) : normalize(float3(s.rg * 4.0 + 1e-4, -0.12));
    n = float3(n.x * cos(in.yaw) - n.z * sin(in.yaw) * 1.0, n.y, n.x * sin(in.yaw) + n.z * cos(in.yaw));
    float slide = (c.at.x - b.at.x) * 1.1 + (in.far - 2.2) * 0.55 * (b.at.x < 0.0 ? -1.0 : 1.0);
    float3 r = reflect(view, n), lit = studio(r, lightOf(c.more.y), slide);
    float rim = pow(1.0 - saturate(-dot(view, n)), 3.0);
    float panel = front * (0.42 + 0.50 * smoothstep(0.95, 0.15, in.uv.y)) * saturate(-n.z * 1.6 - 0.45);  // The flat of each face sees a large soft light, brighter towards its top.
    float3 metal = tint * lit * 1.15 + tint * mix(tint, float3(1.0), 0.25) * panel + rim * lit * 0.35;
    float3 toLight = normalize(c.light.xyz - (c.at.xyz + in.eye));
    metal += tint * lightOf(c.more.y) * pow(saturate(dot(r, toLight)), 24.0) * c.light.w * 0.9;
    if (front < 0.5) metal *= 0.16 + 0.42 * in.layer * in.layer;  // Its sides fall into their own shade.
    float3 pale = float3(0.93, 0.90, 0.86) * (0.55 + 0.25 * lit);
    float3 colour = mix(metal, front > 0.5 ? pale : metal, saturate(role));
    float shown = s.b * (b.more.x > 0.5 ? smoothstep(4.6, 3.0, in.far) : smoothstep(6.4, 4.4, in.far)) * smoothstep(0.10, 0.42, ahead);
    return float4(colour * shown, shown);
}

// Dust in the air ahead of the camera; what the camera leaves behind comes round again far ahead.
struct Speck { float4 place [[position]]; float size [[point_size]]; float3 glow; };
vertex Speck speckAt(uint n [[vertex_id]], constant Cam &c [[buffer(0)]], constant float2 &part [[buffer(1)]]) {
    float id = float(n) + c.more.x * 7.0, deep = 9.0;
    float3 own = float3(hash(id), hash(id + 0.37), hash(id + 0.71));
    float rising = c.more.y > 1.5 ? 0.16 : 0.0;  // Embers climb.
    float3 p = float3((own.x - 0.5) * 8.0, (own.y - 0.5) * 6.0, own.z * deep);
    p += 0.10 * float3(sin(c.size.w * (0.3 + own.y) + own.x * 40.0), cos(c.size.w * (0.25 + own.x) + own.z * 40.0), sin(c.size.w * 0.2 + own.y * 30.0));
    p.y = fract((p.y + rising * c.size.w * (0.5 + own.x)) / 6.0 + 0.5) * 6.0 - 3.0;
    float ahead = fract((p.z - c.at.z) / deep) * deep + 0.12;
    p.z = c.at.z + ahead; p.xy += c.at.xy * 0.0;
    Speck out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.size = 1.0; out.glow = 0.0;
    if (ahead < part.x || ahead >= part.y) return out;
    float unit = c.size.y / 1080.0, blur = abs(1.0 / ahead - 1.0 / c.lens.z) * c.more.z * c.size.y * 0.5;
    float r = max(0.8 * unit, (0.0035 + 0.0045 * hash(id + 0.13)) * c.lens.w / ahead * c.size.y * 0.5) , wide = min(sqrt(r * r + 2.7 * blur * blur), 60.0 * unit);
    out.place = seen(p, c); out.size = 2.0 * wide + 1.0;
    float d = distance(p, c.light.xyz), glint = 0.35 + 0.65 * pow(0.5 + 0.5 * sin(c.size.w * (1.0 + 3.0 * own.x) + own.y * 50.0), 3.0);
    float bright = (0.25 + 1.6 * c.light.w / (1.0 + 0.35 * d * d)) * glint * smoothstep(deep, deep * 0.6, ahead) * smoothstep(0.12, 0.5, ahead) * smoothstep(0.02, 0.5, c.light.w);
    out.glow = mix(lightOf(c.more.y), float3(1.0), 0.25) * bright * (r * r) / (wide * wide) * (c.more.y > 1.5 ? 1.8 : 1.1);
    return out;
}
fragment float4 speckDrawn(Speck in [[stage_in]], float2 at [[point_coord]]) { return float4(in.glow * smoothstep(0.5, 0.18, length(at - 0.5)), 0.0); }

struct Whole { float4 bg; /* dark, soft, near, fade */ float4 view; float4 light; /* where it is on the frame, strength, burst */ float4 more; /* style, seconds, seed */ };
kernel void gather(texture2d<float> one [[texture(0)]], texture2d<float, access::read_write> sum [[texture(1)]], constant float2 &share [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    sum.write((share.y > 0.5 ? float4(0.0) : sum.read(id)) + one.read(id) * share.x, id);
}
// The lamp behind everything, seen through the air: letters in front of it cut its light into shafts.
kernel void shafts(texture2d<float> sum [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], constant Whole &w [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float2 size = float2(out.get_width(), out.get_height()), uv = (float2(id) + 0.5) / size, aspect = float2(size.x / size.y, 1.0);
    float2 step_ = (w.light.xy - uv) / 72.0, at = uv + step_ * hash(float(id.x) * 1.31 + float(id.y) * 7.7);
    float total = 0.0, left = 1.0;
    for (int k = 0; k < 72; k++) {
        float d = length((at - w.light.xy) * aspect);
        total += (exp(-d * d / 0.022) + 0.13 * exp(-d * d / 0.22)) * (1.0 - sum.sample(smooth, at, level(0.0)).a) * left;
        left *= 0.982; at += step_;
    }
    out.write(float4(total / 72.0), id);
}
kernel void brights(texture2d<float> sum [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], uint2 id [[thread_position_in_grid]]) {
    float3 c = sum.sample(smooth, (float2(id) + 0.5) / float2(out.get_width(), out.get_height()), level(0.0)).rgb;
    out.write(float4(max(c - 0.62, 0.0) * 0.8, 1.0), id);
}
// The long level streak an anamorphic lens draws through a highlight.
kernel void streaks(texture2d<float> bright [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], uint2 id [[thread_position_in_grid]]) {
    float2 size = float2(out.get_width(), out.get_height()), uv = (float2(id) + 0.5) / size;
    float3 total = 0.0;
    for (int k = -40; k <= 40; k++) total += bright.sample(smooth, uv + float2(float(k) * 0.0055, 0.0), level(0.0)).rgb * exp(-abs(float(k)) / 13.0);
    out.write(float4(total / 26.0, 1.0), id);
}
kernel void finish(texture2d<float> sum [[texture(0)]], texture2d<float> scene [[texture(1)]], texture2d<float> shaft [[texture(2)]], texture2d<float> glow [[texture(3)]], texture2d<float> haze [[texture(4)]],
                   texture2d<float> streak [[texture(5)]], texture2d<float, access::write> out [[texture(6)]], constant Whole &w [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float2 size = float2(out.get_width(), out.get_height()), uv = (float2(id) + 0.5) / size, aspect = float2(size.x / size.y, 1.0);
    // The first scene, far behind: dark and soft until the camera comes out into it.
    float2 p = mix(w.view.xy, w.view.zw, (uv - 0.5) / w.bg.z + 0.5);
    float3 bg = 0.0; float spread = w.bg.y;
    if (spread > 0.0005) {
        float shown = max(w.view.z - w.view.x, w.view.w - w.view.y), lod = max(0.0, log2(spread * 0.36 * float(scene.get_height())));
        for (int k = 0; k < 24; k++) { float a = float(k) * 2.39996, r = spread * sqrt((float(k) + 0.5) / 24.0); bg += scene.sample(mirrored, p + r * float2(cos(a), sin(a)) / aspect * shown, level(lod)).rgb; }
        bg /= 24.0;
    } else bg = scene.sample(mirrored, p, level(0.0)).rgb;
    float3 warm = lightOf(w.more.x), lit = bg * mix(1.0, 0.75 + 0.5 * dot(bg, float3(0.3, 0.6, 0.1)), w.bg.x);
    lit = mix(lit, lit * mix(float3(1.0), warm, 0.35), w.bg.x);
    float edge = length((uv - 0.5) * float2(1.0, 0.9)), vignette = 1.0 - w.bg.x * 0.75 * smoothstep(0.28, 0.80, edge);
    float3 colour = lit * (1.0 - 0.86 * w.bg.x) * vignette;
    float shine = shaft.sample(smooth, uv, level(0.0)).r;
    float4 front = sum.read(id);
    float3 air = warm * shine * w.light.z * (w.more.x < 0.5 ? 1.45 : w.more.x < 1.5 ? 0.85 : 1.35);
    colour = colour * (1.0 - front.a) + air * (1.0 - 0.45 * front.a) + front.rgb;
    colour += glow.sample(smooth, uv, level(0.0)).rgb * 0.50 + haze.sample(smooth, uv, level(0.0)).rgb * 0.75 + streak.sample(smooth, uv, level(0.0)).rgb * warm * 0.55;
    colour += w.light.w * mix(warm, float3(1.0), 0.35) * exp(-3.0 * length((uv - w.light.xy) * aspect));  // Out through the light.
    // Film's shoulder, for what this adds: with nothing in front the scene is exactly itself.
    float3 held = 1.0 - exp(-colour * 1.25), graded = mix(held, colour, 0.0);
    float much = saturate(w.bg.x * 1.4 + w.light.w * 2.0 + front.a + dot(air, float3(1.0)));
    colour = mix(colour, graded, much);
    colour += (hash(float(id.x) * 0.731 + float(id.y) * 3.17 + fract(w.more.y) * 61.0) - 0.5) * mix(1.0 / 255.0, 0.030, w.bg.x);
    out.write(float4(clamp(colour * w.bg.w, 0.0, 1.0), 1.0), id);
}

// The rounded edge of the letters, from three softened copies of their shape: how it slopes at each point.
kernel void rounded(texture2d<float> shape [[texture(0)]], texture2d<float> near [[texture(1)]], texture2d<float> wide [[texture(2)]], texture2d<float, access::write> out [[texture(3)]], uint2 id [[thread_position_in_grid]]) {
    int2 p = int2(id), last = int2(shape.get_width() - 1, shape.get_height() - 1);
    auto high = [&](int2 q) { q = clamp(q, int2(0), last); return near.read(uint2(q)).r * 0.55 + wide.read(uint2(q)).r * 1.5; };
    float2 slope = float2(high(p + int2(2, 0)) - high(p - int2(2, 0)), high(p + int2(0, 2)) - high(p - int2(0, 2)));
    float4 own = shape.read(id);
    out.write(float4(-slope.x * 4.0, slope.y * 4.0, own.r, own.g), id);
}
"""

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { fail("No GPU found.") }
let library: MTLLibrary, letters: MTLRenderPipelineState, specks: MTLRenderPipelineState
var kernels: [String: MTLComputePipelineState] = [:]
do {
    library = try device.makeLibrary(source: source, options: nil)
    func drawing(_ vertex: String, _ fragment: String, _ kept: MTLBlendFactor) throws -> MTLRenderPipelineState {
        let d = MTLRenderPipelineDescriptor()
        d.vertexFunction = library.makeFunction(name: vertex); d.fragmentFunction = library.makeFunction(name: fragment)
        let into = d.colorAttachments[0]!
        into.pixelFormat = .rgba16Float; into.isBlendingEnabled = true
        into.sourceRGBBlendFactor = .one; into.sourceAlphaBlendFactor = .one; into.destinationRGBBlendFactor = kept; into.destinationAlphaBlendFactor = kept
        return try device.makeRenderPipelineState(descriptor: d)
    }
    letters = try drawing("letterAt", "letterDrawn", .oneMinusSourceAlpha)
    specks = try drawing("speckAt", "speckDrawn", .one)
    for name in ["gather", "shafts", "brights", "streaks", "finish", "rounded"] { kernels[name] = try device.makeComputePipelineState(function: library.makeFunction(name: name)!) }
} catch { fail("Could not set up the GPU: \(error)") }

func texture(_ format: MTLPixelFormat, _ width: Int, _ height: Int, _ usage: MTLTextureUsage, mips: Bool = false, shared: Bool = false) -> MTLTexture {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: mips)
    d.usage = usage; d.storageMode = shared ? .shared : .private
    guard let t = device.makeTexture(descriptor: d) else { fail("The title sequence is too big for the GPU.") }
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
func mipmaps(_ t: MTLTexture, _ buffer: MTLCommandBuffer) { let blit = buffer.makeBlitCommandEncoder()!; blit.generateMipmaps(for: t); blit.endEncoding() }
func blurred(_ from: MTLTexture, _ to: MTLTexture, _ sigma: Float, _ buffer: MTLCommandBuffer) {
    let blur = MPSImageGaussianBlur(device: device, sigma: sigma); blur.edgeMode = .clamp
    blur.encode(commandBuffer: buffer, sourceTexture: from, destinationTexture: to)
}

// ---- The words ------------------------------------------------------------------------------------------------------

for path in spec.fonts { CTFontManagerRegisterFontsForURL(URL(fileURLWithPath: path) as CFURL, .process, nil) }
let everywhere: (String) -> String? = { wanted in  // Only a font that is really here: CoreText hands back another for a name it doesn't know.
    let font = CTFontCreateWithName(wanted as CFString, 20, nil)
    return (CTFontCopyPostScriptName(font) as String) == wanted || (CTFontCopyFamilyName(font) as String) == wanted ? wanted : nil
}
let latin = spec.latin.compactMap(everywhere).first ?? "Helvetica-Bold"
func isTamil(_ c: Unicode.Scalar) -> Bool { (0x0B80...0x0BFF).contains(c.value) || c.value == 0x200C || c.value == 0x200D }
/// One line of words, each script in its own letters, shaped as that script joins them.
func laid(_ line: Line, _ size: Double) -> CTLine {
    let whole = NSMutableAttributedString(string: line.text), role = line.kind == "label"
    var start = line.text.unicodeScalars.startIndex
    let scalars = line.text.unicodeScalars
    while start < scalars.endIndex {
        let tamil = isTamil(scalars[start])
        var end = start
        while end < scalars.endIndex, isTamil(scalars[end]) == tamil { end = scalars.index(after: end) }
        let range = NSRange(start..<end, in: line.text), name = tamil ? spec.tamil[line.kind] ?? "Arima-Bold" : latin
        // English capitals stand taller than Tamil letters of the same size, and a role's are set wide apart.
        whole.addAttribute(kCTFontAttributeName as NSAttributedString.Key, value: CTFontCreateWithName(name as CFString, size * (tamil ? 1 : 0.86), nil), range: range)
        whole.addAttribute(kCTKernAttributeName as NSAttributedString.Key, value: tamil ? 0 : size * (role ? 0.22 : 0.07), range: range)
        start = end
    }
    whole.addAttribute(kCTForegroundColorAttributeName as NSAttributedString.Key, value: CGColor(red: 1, green: role ? 1 : 0, blue: 0, alpha: 1), range: NSRange(location: 0, length: whole.length))
    return CTLineCreateWithAttributedString(whole)
}
struct Board { let shape: MTLTexture, card: Card, wide: Double, tall: Double }
func board(_ card: Card) -> Board {
    let dots = 420.0  // For one unit of the card, before it is fitted to its room.
    let lines = card.lines.map { laid($0, $0.size * dots) }
    let measured = lines.map { line -> (Double, Double, Double) in var up: CGFloat = 0, down: CGFloat = 0; let w = CTLineGetTypographicBounds(line, &up, &down, nil); return (w, Double(up), Double(down)) }
    let gaps = card.lines.enumerated().map { n, line in n == 0 ? 0.0 : (card.lines[n - 1].kind == "label" ? 0.10 : line.kind == "label" ? 0.55 : 0.02) * line.size * dots }
    let inkWide = measured.map(\.0).max() ?? 1, inkTall = zip(measured, gaps).reduce(0.0) { $0 + $1.0.1 + $1.0.2 + $1.1 }
    let edge = 0.16 * dots, scale = min(1, (4000 - 2 * edge) / inkWide)
    let w = Int((inkWide * scale + 2 * edge).rounded(.up)), h = Int((inkTall * scale + 2 * edge).rounded(.up))
    guard let space = CGColorSpace(name: CGColorSpace.linearSRGB), let canvas = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fail("Could not draw the names.") }
    canvas.scaleBy(x: scale, y: scale)
    var y = Double(h) / scale - edge / scale
    for (n, line) in lines.enumerated() {
        y -= gaps[n] + measured[n].1
        canvas.textPosition = CGPoint(x: (Double(w) / scale - measured[n].0) / 2, y: y)
        CTLineDraw(line, canvas)
        y -= measured[n].2
    }
    let flat = texture(.rgba8Unorm, w, h, .shaderRead, shared: true)
    flat.replace(region: MTLRegionMake2D(0, 0, w, h), mipmapLevel: 0, withBytes: canvas.data!, bytesPerRow: w * 4)
    let near = texture(.rgba16Float, w, h, [.shaderRead, .shaderWrite]), wide = texture(.rgba16Float, w, h, [.shaderRead, .shaderWrite]), shape = texture(.rgba16Float, w, h, [.shaderRead, .shaderWrite], mips: true)
    let buffer = queue.makeCommandBuffer()!, letter = Float((card.lines.map(\.size).max() ?? 0.3) * dots * scale)
    blurred(flat, near, max(1, letter * 0.009), buffer); blurred(flat, wide, max(1.5, letter * (card.title ? 0.022 : 0.030)), buffer)
    run("rounded", [flat, near, wide, shape], shape, buffer); mipmaps(shape, buffer)
    buffer.commit(); buffer.waitUntilCompleted()
    // As large as its room allows, and no larger than it was asked for.
    let unit = 1 / (dots * scale), fit = min(1, card.wide / (inkWide / dots), card.tall / (inkTall / dots))
    return Board(shape: shape, card: card, wide: Double(w) * unit * scale * fit, tall: Double(h) * unit * scale * fit)
}
let boards = spec.cards.map(board)

func picture(_ path: String) -> MTLTexture {
    guard let from = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil), let image = CGImageSourceCreateImageAtIndex(from, 0, nil), let space = CGColorSpace(name: CGColorSpace.sRGB) else { fail("The first scene could not be read.") }
    guard let canvas = CGContext(data: nil, width: image.width, height: image.height, bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { fail("The first scene could not be read.") }
    canvas.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
    let t = texture(.rgba8Unorm, image.width, image.height, .shaderRead, mips: true, shared: true)
    t.replace(region: MTLRegionMake2D(0, 0, image.width, image.height), mipmapLevel: 0, withBytes: canvas.data!, bytesPerRow: image.width * 4)
    let buffer = queue.makeCommandBuffer()!; mipmaps(t, buffer); buffer.commit(); buffer.waitUntilCompleted()
    return t
}
guard !spec.scenes.isEmpty else { fail("There is no first scene.") }
var shownScene = (index: -1, picture: nil as MTLTexture?)
func sceneAt(_ index: Int) -> MTLTexture {
    let index = max(0, min(spec.scenes.count - 1, index))
    if shownScene.index != index { shownScene = (index, picture(spec.scenes[index])) }
    return shownScene.picture!
}

// ---- The film -------------------------------------------------------------------------------------------------------

let style: Float = ["gold": 0, "moon": 1, "ember": 2][spec.style] ?? 0
let one = texture(.rgba16Float, width, height, [.renderTarget, .shaderRead]), sum = texture(.rgba32Float, width, height, [.shaderRead, .shaderWrite])
let half = (max(1, width / 2), max(1, height / 2)), quarter = (max(1, width / 4), max(1, height / 4)), both: MTLTextureUsage = [.shaderRead, .shaderWrite]
let shaft = texture(.r16Float, half.0, half.1, both), bright = texture(.rgba16Float, quarter.0, quarter.1, both), glow = texture(.rgba16Float, quarter.0, quarter.1, both)
let haze = texture(.rgba16Float, quarter.0, quarter.1, both), streak = texture(.rgba16Float, quarter.0, quarter.1, both), out = texture(.rgba8Unorm, width, height, both, shared: true)
let aspect = Double(width) / Double(height), closer = 2.0  // A thing at distance 2 as tall as 2 units fills the frame's height.
let lamp = spec.cards.last.map { ($0.at[0] * 0.2 + 0.35, $0.at[1] + 0.42, $0.at[2] + 2.6) } ?? (0.3, 0.4, 8)
var pixels = Data(count: width * height * 4)

for frame in spec.frames {
    autoreleasepool {
        guard let buffer = queue.makeCommandBuffer() else { fail("The GPU stopped.") }
        let count = frame.cameras.count
        var middle = frame.cameras[count / 2]
        let stride = abs(frame.cameras[count - 1][2] - frame.cameras[0][2]) / Double(max(1, count - 1)) * 1.5
        for (index, camera) in frame.cameras.enumerated() {
            // Round the lens like the seeds of a sunflower.
            let turn = Double(index) * 2.39996 + spec.seed, out_ = frame.lens * ((Double(index) + 0.5) / Double(count)).squareRoot()
            let cam = [camera[0], camera[1], camera[2], camera[3], out_ * cos(turn), out_ * sin(turn), frame.focus, closer, Double(width), Double(height), aspect, frame.seconds,
                       lamp.0, lamp.1, lamp.2, frame.light, spec.seed, Double(style), frame.lens * 2.0 / Double(count).squareRoot(), frame.burst].map(Float.init)
            let pass = MTLRenderPassDescriptor(), into = pass.colorAttachments[0]!
            into.texture = one; into.loadAction = .clear; into.storeAction = .store; into.clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
            guard let drawing = buffer.makeRenderCommandEncoder(descriptor: pass) else { fail("The GPU stopped.") }
            func dust(_ from: Float, _ to: Float) {
                drawing.setRenderPipelineState(specks)
                drawing.setVertexBytes(cam, length: cam.count * 4, index: 0); drawing.setVertexBytes([from, to], length: 8, index: 1)
                drawing.drawPrimitives(type: .point, vertexStart: 0, vertexCount: 5200)
            }
            let split = Float(frame.focus)
            dust(split, 99)
            drawing.setRenderPipelineState(letters)
            for board in boards.sorted(by: { $0.card.at[2] > $1.card.at[2] }) {
                let ahead = board.card.at[2] - camera[2]
                if ahead < -0.5 || ahead > 9 { continue }
                let slices = ahead < 0.9 ? 8.0 : 18.0, deep = board.card.title ? 0.11 : 0.055
                let b = [board.card.at[0], board.card.at[1], board.card.at[2], board.card.yaw, board.wide, board.tall, deep, slices, board.card.title ? 1 : 0, stride, 0, 0].map(Float.init)
                drawing.setVertexBytes(cam, length: cam.count * 4, index: 0); drawing.setVertexBytes(b, length: b.count * 4, index: 1)
                drawing.setFragmentBytes(cam, length: cam.count * 4, index: 0); drawing.setFragmentBytes(b, length: b.count * 4, index: 1)
                drawing.setFragmentTexture(board.shape, index: 0)
                drawing.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: Int(slices))
            }
            dust(0, split)
            drawing.endEncoding()
            run("gather", [one, sum], sum, buffer, [1 / Float(count), index == 0 ? 1 : 0])
        }
        middle = frame.cameras[count / 2]
        // Where the lamp is on the frame.
        let ahead = max(0.6, lamp.2 - middle[2]), spot = ((closer * (lamp.0 - middle[0]) / ahead / aspect) * 0.5 + 0.5, 0.5 - closer * (lamp.1 - middle[1]) / ahead * 0.5)
        let whole = [frame.dark, frame.soft, frame.near, frame.fade] + spec.view + [spot.0, spot.1, frame.light, frame.burst, Double(style), frame.seconds, spec.seed, 0]
        let numbers = whole.map(Float.init)
        run("shafts", [sum, shaft], shaft, buffer, numbers)
        run("brights", [sum, bright], bright, buffer)
        blurred(bright, glow, Float(height) / 4 * 0.012, buffer); blurred(bright, haze, Float(height) / 4 * 0.06, buffer)
        run("streaks", [bright, streak], streak, buffer)
        run("finish", [sum, sceneAt(frame.scene), shaft, glow, haze, streak, out], out, buffer, numbers)
        buffer.commit(); buffer.waitUntilCompleted()
        if buffer.error != nil { fail("The GPU stopped: \(buffer.error!)") }
        pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
        FileHandle.standardOutput.write(pixels)
    }
}
