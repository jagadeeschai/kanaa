// Scenes in the letters: a wall of photos that a camera whips over and draws back from, until they are seen only inside the
// letters of a title, which turn to metal. letter_film_service.py decides where everything is; this draws it.
// usage: letter_film SPEC.json > frames (rgba, 8 bits)
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import Metal
import MetalPerformanceShaders

func fail(_ why: String) -> Never { FileHandle.standardError.write((why + "\n").data(using: .utf8)!); exit(1) }
struct Photo: Decodable { let path: String, focus: [Double] }
struct Moment: Decodable { let cameras: [[Double]], seconds, written, turned, painted, printed, rush, fade: Double }
struct Spec: Decodable {
    let width, height: Int, seed: Double, style: String
    let fonts: [String], latin, tamil: String
    let photos: [Photo], near: Int, wall: [[Int]]
    let lines: [String], far: Double, room: [Double], over: String, overAt: [Double], frames: [Moment]
}
guard CommandLine.arguments.count == 2, let raw = FileManager.default.contents(atPath: CommandLine.arguments[1]) else { fail("usage: letter_film SPEC.json") }
let decoded: Spec
do { decoded = try JSONDecoder().decode(Spec.self, from: raw) } catch { fail("The scenes could not be read: \(error)") }
let spec = decoded, width = spec.width, height = spec.height

let source = """
#include <metal_stdlib>
using namespace metal;
struct Cam { float4 at; /* x y away yaw */ float4 turn; /* pitch roll share first */ };
struct Whole { float4 size; /* w h aspect seconds */ float4 light; /* written turned rush fade */ float4 more; /* style near side far */ float4 title; /* half w, half h in frame heights, seed */ float4 over; /* middle x y, half w, half h on the wall */ float4 paint; /* how much of it is there, how far the scenes are photos with a white border */ };
constexpr sampler smooth(filter::linear, mip_filter::linear, max_anisotropy(8), address::clamp_to_edge);
constexpr sampler clear(filter::linear, mip_filter::linear, address::clamp_to_zero);
static float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
static float3 linear(float3 c) { return c * c * (0.305306011 * c + 0.682171111) + 0.012522878 * c; }
static float3 screen(float3 c) { return mix(12.92 * c, 1.055 * pow(max(c, 0.0), 1.0 / 2.4) - 0.055, step(0.0031308, c)); }
static float3 metalOf(float s) { return s < 0.5 ? float3(0.80, 0.022, 0.018) : s < 1.5 ? float3(1.0, 0.56, 0.17) : float3(0.62, 0.70, 0.82); }
static float3 glowOf(float s) { return s < 0.5 ? float3(1.0, 0.10, 0.05) : s < 1.5 ? float3(1.0, 0.55, 0.18) : float3(0.55, 0.75, 1.0); }

// Where a ray through this point of the frame meets a wall `deep` behind the letters.
static float3 ray(float2 uv, constant Whole &w, constant Cam &c) {
    float2 s = (uv - 0.5) * float2(w.size.z, -1.0);
    float a = c.turn.y; s = float2(s.x * cos(a) - s.y * sin(a), s.x * sin(a) + s.y * cos(a));
    float3 r = float3(s, 1.0);
    float p = c.turn.x; r = float3(r.x, r.y * cos(p) + r.z * sin(p), -r.y * sin(p) + r.z * cos(p));
    float y = c.at.w; return float3(r.x * cos(y) + r.z * sin(y), r.y, -r.x * sin(y) + r.z * cos(y));
}
static float worn(float2 p) {  // A wall's own unevenness.
    float2 i = floor(p), f = p - i; f = f * f * (3.0 - 2.0 * f);
    #define AT(x, y) fract(sin(dot(i + float2(x, y), float2(127.1, 311.7))) * 43758.5453)
    return mix(mix(AT(0, 0), AT(1, 0), f.x), mix(AT(0, 1), AT(1, 1), f.x), f.y);
}
// The scenes as printed photos: a white border each, hung a little askew on a warm wall, with a soft shadow. `much`
// lets the border grow out of nothing while the camera leaves the last scene, which fills the frame until then.
static float3 prints(float2 cell, float2 dx, float2 dy, float much, constant Whole &w, texture2d_array<float> near, texture2d_array<float> all, texture2d<ushort> hung, constant float *held) {
    float side = w.more.z, aspect = w.size.z;
    float2 place = floor(cell + 0.5), d = (cell - place) * float2(aspect, 1.0);
    int2 spot = int2(place) + int(side) / 2; spot = ((spot % int(side)) + int(side)) % int(side);
    uint photo = hung.read(uint2(spot)).r;
    float turn = (hash(place.x * 3.7 + place.y * 11.3 + 2.1) - 0.5) * 0.060 * much, c = cos(turn), s = sin(turn);
    float2x2 lean = float2x2(float2(c, -s), float2(s, c));
    d = lean * d;
    float wide = max(max(length(dx), length(dy)), 1e-4), thin = min(1.0, aspect);  // A tall photo's border is as wide for its size.
    float2 paper = float2(aspect, 1.0) * 0.5 - 0.042 * much * thin;
    float4 rim = float4(0.040, 0.040, 0.040, 0.075) * much * thin;  // Left, right, top, bottom.
    float2 middle = float2(rim.x - rim.y, rim.z - rim.w) * 0.5, inside = paper - float2(rim.x + rim.y, rim.z + rim.w) * 0.5;
    float2 out = abs(d) - paper, in_ = abs(d - middle) - inside;
    float onPaper = 1.0 - smoothstep(-0.5 * wide, 0.5 * wide, max(out.x, out.y)), onPhoto = 1.0 - smoothstep(-0.5 * wide, 0.5 * wide, max(in_.x, in_.y));
    float grown = 1.0 - 0.05 * (0.5 + 0.5 * sin(w.size.w * 0.5 + float(photo) * 1.7));
    float fit = min(0.5 * aspect / inside.x, 0.5 / inside.y) * grown;  // As large as it was, cut a little, never stretched.
    float2 full = float2(aspect, 1.0), p = (d - middle) / full * fit + 0.5, gx = lean * dx / full * fit, gy = lean * dy / full * fit;
    float3 colour = photo < uint(w.more.y) ? near.sample(smooth, p, photo, gradient2d(gx, gy)).rgb : all.sample(smooth, p, photo, gradient2d(gx, gy)).rgb;
    float2 at = cell * full, fall = abs(d - float2(0.010, 0.016) * much) - paper;
    float shade = 1.0 - smoothstep(-0.012, 0.034, length(max(fall, 0.0)) + min(max(fall.x, fall.y), 0.0));
    float3 wall = float3(0.46, 0.35, 0.245) * (0.86 + 0.20 * worn(at * 3.0) + 0.08 * worn(at * 60.0)) * (1.0 - 0.62 * shade);
    float3 white = float3(0.80, 0.775, 0.72) * (0.97 + 0.05 * worn(at * 45.0));
    return mix(mix(wall, white, onPaper), linear(colour) * mix(1.0, held[photo], w.light.z), onPhoto);
}
static float3 onWall(float2 at, float2 dx, float2 dy, constant Whole &w, texture2d_array<float> near, texture2d_array<float> all, texture2d<ushort> hung, constant float *held) {
    float side = w.more.z;
    float2 cell = float2(at.x / w.size.z, -at.y), place = floor(cell + 0.5), in_ = cell - place + 0.5;
    if (w.paint.y > 0.0005) return prints(cell, dx * float2(1.0, -1.0), dy * float2(1.0, -1.0), w.paint.y, w, near, all, hung, held);
    int2 spot = int2(place) + int(side) / 2; spot = ((spot % int(side)) + int(side)) % int(side);
    uint photo = hung.read(uint2(spot)).r;
    // Each scene grows a little as time goes, so none of them is a still.
    float grown = 1.0 - 0.05 * (0.5 + 0.5 * sin(w.size.w * 0.5 + float(photo) * 1.7));
    float2 p = (in_ - 0.5) * grown + 0.5, gx = dx / float2(w.size.z, -1.0) * grown, gy = dy / float2(w.size.z, -1.0) * grown;
    float3 colour = photo < uint(w.more.y) ? near.sample(smooth, p, photo, gradient2d(gx, gy)).rgb : all.sample(smooth, p, photo, gradient2d(gx, gy)).rgb;
    float2 edge = min(in_, 1.0 - in_) * float2(w.size.z, 1.0), wide = max(abs(dx) + abs(dy), 1e-4);
    float gap = smoothstep(0.006, 0.006 + max(wide.x, wide.y), min(edge.x, edge.y));  // A dark line between them.
    return linear(colour) * mix(1.0, held[photo], w.light.z) * mix(0.06, 1.0, gap);
}

kernel void draw(texture2d<float, access::read_write> sum [[texture(0)]], texture2d_array<float> near [[texture(1)]], texture2d_array<float> all [[texture(2)]], texture2d<ushort> hung [[texture(3)]], texture2d<float> shape [[texture(4)]], texture2d<float> over [[texture(5)]],
                 constant Whole &w [[buffer(0)]], constant Cam *cams [[buffer(1)]], constant uint &many [[buffer(2)]], constant float *held [[buffer(3)]], uint2 id [[thread_position_in_grid]]) {
    float2 size = w.size.xy;
    float4 total = 0.0;
    float written = w.light.x, turned = w.light.y;
    for (uint n = 0; n < many; n++) {
        constant Cam &c = cams[n];
        float2 uv = (float2(id) + 0.5 + (float2(hash(float(n) * 3.1 + 0.3), hash(float(n) * 5.7 + 0.9)) - 0.5)) / size;
        float3 r = ray(uv, w, c), rx = ray(uv + float2(1.0 / size.x, 0.0), w, c), ry = ray(uv + float2(0.0, 1.0 / size.y), w, c);
        if (r.z < 0.05) continue;
        float away = c.at.z;
        float2 at = c.at.xy + r.xy / r.z * away, ax = c.at.xy + rx.xy / rx.z * away, ay = c.at.xy + ry.xy / ry.z * away;
        float3 scene = onWall(at, ax - at, ay - at, w, near, all, hung, held);
        if (w.paint.x > 0.0005) {  // Painted on the wall long ago: firelight on it, the scenes and the joins between them showing through the paint.
            float2 o = float2(at.x - w.over.x, w.over.y - at.y) / (2.0 * w.over.zw) + 0.5;
            float4 ink = over.sample(clear, o, gradient2d(float2((ax - at).x, -(ax - at).y) / (2.0 * w.over.zw), float2((ay - at).x, -(ay - at).y) / (2.0 * w.over.zw)));
            float2 off = float2(at.x - w.over.x, at.y - w.over.y) / (w.over.w * float2(1.08, 1.0));
            float far = dot(off, off), grain = worn(at * 9.0) * 0.45 + worn(at * 34.0) * 0.30 + worn(at * 90.0) * 0.25;
            // It comes out of embers and goes in them: each place in its own time, glowing as its turn comes.
            float turn = w.paint.x * 1.3 - grain, there = smoothstep(0.0, 0.16, turn), burning = there * (1.0 - smoothstep(0.03, 0.17, turn));
            float lit = exp(-1.25 * far * (0.55 + 0.45 * far)) * w.paint.x;
            scene *= mix(1.0, 0.46, w.paint.x);  // The wall steps back for it.
            float bright = dot(scene, float3(0.3, 0.55, 0.15)), seen = mix(0.55, 0.20, lit * lit);
            float3 fire = mix(float3(0.30, 0.095, 0.018), float3(0.50, 0.225, 0.060), lit);
            float3 wall = sqrt(scene) * seen * float3(1.0, 0.74, 0.48) + fire * (0.80 + 0.40 * sqrt(bright)) * (0.86 + 0.28 * grain);
            scene = mix(scene, wall, lit);
            float ends = 1.0 - smoothstep(0.60, 0.90, o.y + (grain - 0.5) * 0.18);  // The shoulders wear away into the scenes.
            float soaked = ink.a * there * ends * (0.80 + 0.20 * smoothstep(0.25, 0.60, grain));
            scene = mix(scene, scene * 0.05 + ink.rgb * ink.rgb * 0.8, soaked) + float3(1.9, 0.40, 0.05) * ink.a * ends * burning;
        }
        if (written < 0.0005) { total += float4(scene, 0.0); continue; }
        // The letters stand before the wall, as large as they are read at, whatever is behind them.
        float near_ = w.more.w, scale = away / near_;
        float2 l = r.xy / r.z * scale, uvL = float2(l.x, -l.y) / (2.0 * w.title.xy) + 0.5;
        float2 gx = float2((rx.xy / rx.z * scale - l).x, 0.0) / (2.0 * w.title.xy), gy = float2(0.0, -(ry.xy / ry.z * scale - l).y) / (2.0 * w.title.xy);
        float4 s = shape.sample(clear, uvL, gradient2d(gx, gy));
        float front = saturate(s.b);
        // Their sides, seen when the camera stands a little to one side.
        float sidewall = 0.0, depth = 0.0;
        for (int k = 1; k <= 14; k++) {
            float d = float(k) / 14.0 * 0.055; float2 q = r.xy / r.z * (scale + d) ;
            float hit = shape.sample(clear, float2(q.x, -q.y) / (2.0 * w.title.xy) + 0.5, level(1.0)).b;
            if (hit > sidewall) { sidewall = hit; depth = float(k) / 14.0; }
        }
        float3 tint = metalOf(w.more.x), glow = glowOf(w.more.x);
        float light = dot(scene, float3(0.2126, 0.7152, 0.0722));
        // A light passes over them from left to right and leaves metal, the scenes burning on faintly in it.
        float across = uvL.x * 0.75 + (1.0 - uvL.y) * 0.25, sweep = smoothstep(0.0, 0.22, turned * 1.35 - across), lamp = exp(-pow((turned * 1.35 - across - 0.10) / 0.055, 2.0)) * step(0.001, turned) * step(turned, 0.999);
        float3 nrm = normalize(float3(s.rg * 1.3, 1.0));
        float slide = sin(c.at.w * 3.0) * 0.6 + (uvL.x - 0.5) * 0.9 + sin(w.size.w * 0.55) * 0.35;
        float gleam = pow(saturate(dot(nrm, normalize(float3(-0.45, 0.75, 0.62)))), 3.0), streak = exp(-pow((nrm.x * 0.8 + nrm.y * 0.5 - slide * 0.55 + 0.1) / 0.16, 2.0)) * (1.0 - nrm.z) * 3.0;
        float rim = saturate((1.0 - nrm.z) * 2.4);
        float3 metal = tint * (0.52 + 0.62 * gleam + 0.25 * (1.0 - uvL.y)) + tint * light * 2.0 + mix(tint, float3(1.0, 0.82, 0.70), 0.55) * streak * 0.8;
        float3 window = scene * 1.5 / (1.0 + 1.6 * light) + glow * rim * (0.30 + 0.5 * gleam);
        float3 letter = mix(window, metal, sweep) + mix(glow, float3(1.0), 0.6) * lamp * 1.4;
        float3 wallNow = scene * pow(1.0 - written, 2.2);
        float3 dark = tint * 0.17 * (1.0 - 0.7 * depth);
        float3 colour = mix(mix(wallNow, dark, sidewall * smoothstep(0.35, 0.95, written)), mix(scene, letter, smoothstep(0.0, 0.7, written)), front);
        float halo = shape.sample(clear, uvL, level(0.0)).a;
        colour += glow * halo * (1.0 - front) * 0.20 * smoothstep(0.5, 1.0, written) * (0.55 + 0.45 * turned);
        total += float4(colour, front * written);
    }
    sum.write(total / float(many), id);
}
kernel void brights(texture2d<float> sum [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], constant Whole &w [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float3 c = sum.sample(clear, (float2(id) + 0.5) / float2(out.get_width(), out.get_height()), level(0.0)).rgb;
    out.write(float4(max(c - 0.75, 0.0) * w.light.x, 1.0), id);
}
kernel void finish(texture2d<float> sum [[texture(0)]], texture2d<float> glow [[texture(1)]], texture2d<float, access::write> out [[texture(2)]], constant Whole &w [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float2 uv = (float2(id) + 0.5) / w.size.xy;
    float3 c = sum.read(id).rgb + glow.sample(clear, uv, level(0.0)).rgb * 0.8;
    c *= w.light.w * w.light.w;
    float3 seen = screen(min(c, 1.0));
    seen += (hash(float(id.x) * 0.731 + float(id.y) * 3.17 + fract(w.size.w) * 61.0) - 0.5) / 255.0;
    out.write(float4(saturate(seen), 1.0), id);
}
// How the letters' rounded edges slope, how much of a place is letter, and the light round them.
kernel void rounded(texture2d<float> flat [[texture(0)]], texture2d<float> near [[texture(1)]], texture2d<float> wide [[texture(2)]], texture2d<float> halo [[texture(3)]], texture2d<float, access::write> out [[texture(4)]], uint2 id [[thread_position_in_grid]]) {
    int2 p = int2(id), last = int2(flat.get_width() - 1, flat.get_height() - 1);
    auto high = [&](int2 q) { q = clamp(q, int2(0), last); return near.read(uint2(q)).r * 0.6 + wide.read(uint2(q)).r * 1.6; };
    float2 slope = float2(high(p + int2(2, 0)) - high(p - int2(2, 0)), high(p + int2(0, 2)) - high(p - int2(0, 2)));
    out.write(float4(-slope.x * 6.0, slope.y * 6.0, flat.read(id).r, halo.read(id).r), id);
}
"""

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { fail("No GPU found.") }
var kernels: [String: MTLComputePipelineState] = [:]
do {
    let library = try device.makeLibrary(source: source, options: nil)
    for name in ["draw", "brights", "finish", "rounded"] { kernels[name] = try device.makeComputePipelineState(function: library.makeFunction(name: name)!) }
} catch { fail("Could not set up the GPU: \(error)") }

func texture(_ format: MTLPixelFormat, _ width: Int, _ height: Int, _ usage: MTLTextureUsage, layers: Int = 0, mips: Bool = false, shared: Bool = false) -> MTLTexture {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: mips)
    if layers > 0 { d.textureType = .type2DArray; d.arrayLength = layers }
    d.usage = usage; d.storageMode = shared ? .shared : .private
    guard let t = device.makeTexture(descriptor: d) else { fail("This is too big for the GPU.") }
    return t
}
func run(_ name: String, _ textures: [MTLTexture], _ over: MTLTexture, _ buffer: MTLCommandBuffer, _ sets: [[Float]] = [], many: UInt32 = 0) {
    guard let encoder = buffer.makeComputeCommandEncoder() else { fail("The GPU stopped.") }
    encoder.setComputePipelineState(kernels[name]!)
    for (k, t) in textures.enumerated() { encoder.setTexture(t, index: k) }
    var next = 0
    for numbers in sets {
        if next == 2 { var many = many; encoder.setBytes(&many, length: 4, index: 2); next = 3 }
        encoder.setBytes(numbers, length: numbers.count * 4, index: next); next += 1
    }
    encoder.dispatchThreads(MTLSize(width: over.width, height: over.height, depth: 1), threadsPerThreadgroup: MTLSize(width: 16, height: 16, depth: 1))
    encoder.endEncoding()
}
func blurred(_ from: MTLTexture, _ to: MTLTexture, _ sigma: Float, _ buffer: MTLCommandBuffer) {
    let blur = MPSImageGaussianBlur(device: device, sigma: sigma); blur.edgeMode = .zero
    blur.encode(commandBuffer: buffer, sourceTexture: from, destinationTexture: to)
}
let aspect = Double(width) / Double(height), sRGB = CGColorSpace(name: CGColorSpace.sRGB)!

// ---- The photos -----------------------------------------------------------------------------------------------------

/// Each fills a place of the frame's own shape, cut round what matters in it.
func drawn(_ photo: Photo, _ w: Int, _ h: Int) -> CGContext {
    let options = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceThumbnailMaxPixelSize: max(w, h) * 2] as CFDictionary
    guard let from = CGImageSourceCreateWithURL(URL(fileURLWithPath: photo.path) as CFURL, nil), let image = CGImageSourceCreateThumbnailAtIndex(from, 0, options),
          let canvas = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: sRGB, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { fail("A photo could not be read.") }
    canvas.interpolationQuality = .high
    let scale = max(Double(w) / Double(image.width), Double(h) / Double(image.height)), iw = Double(image.width) * scale, ih = Double(image.height) * scale
    let left = min(0, max(Double(w) - iw, Double(w) / 2 - photo.focus[0] * iw)), top = min(0, max(Double(h) - ih, Double(h) / 2 - photo.focus[1] * ih))
    canvas.draw(image, in: CGRect(x: left, y: Double(h) - top - ih, width: iw, height: ih))
    return canvas
}
func shelf(_ photos: [Photo], _ w: Int, _ h: Int) -> (MTLTexture, [Double]) {
    let into = texture(.rgba8Unorm, w, h, .shaderRead, layers: photos.count, mips: true, shared: true)
    var bright: [Double] = []
    for (n, photo) in photos.enumerated() {
        autoreleasepool {
            let canvas = drawn(photo, w, h), bytes = canvas.data!.assumingMemoryBound(to: UInt8.self)
            into.replace(region: MTLRegionMake2D(0, 0, w, h), mipmapLevel: 0, slice: n, withBytes: bytes, bytesPerRow: w * 4, bytesPerImage: w * h * 4)
            var total = 0.0, count = 0.0
            for at in stride(from: 0, to: w * h, by: 97) { let p = bytes + at * 4; total += pow((0.2126 * Double(p[0]) + 0.7152 * Double(p[1]) + 0.0722 * Double(p[2])) / 255, 2.2); count += 1 }
            bright.append(total / count)
        }
    }
    let buffer = queue.makeCommandBuffer()!, blit = buffer.makeBlitCommandEncoder()!
    blit.generateMipmaps(for: into); blit.endEncoding(); buffer.commit(); buffer.waitUntilCompleted()
    return (into, bright)
}
func size(_ longest: Double) -> (Int, Int) { let k = longest / Double(max(width, height)); return (max(2, Int(Double(width) * min(1, k))), max(2, Int(Double(height) * min(1, k)))) }
let large = size(2560), small = size(960)
let near = shelf(Array(spec.photos.prefix(spec.near)), large.0, large.1).0
let (all, bright) = shelf(spec.photos, small.0, small.1)
// While they rush by, a photo much brighter or darker than the others is brought towards them.
let usual = bright.sorted()[bright.count / 2]
let held = bright.map { Float(max(0.4, min(1.8, pow((usual + 0.01) / ($0 + 0.01), 0.7)))) }
let side = spec.wall.count
let hung = texture(.r16Uint, side, side, .shaderRead, shared: true)
hung.replace(region: MTLRegionMake2D(0, 0, side, side), mipmapLevel: 0, withBytes: spec.wall.flatMap { $0.map(UInt16.init) }, bytesPerRow: side * 2)

// ---- The title ------------------------------------------------------------------------------------------------------

for path in spec.fonts { CTFontManagerRegisterFontsForURL(URL(fileURLWithPath: path) as CFURL, .process, nil) }
func isTamil(_ c: Unicode.Scalar) -> Bool { (0x0B80...0x0BFF).contains(c.value) || c.value == 0x200C || c.value == 0x200D }
let heavier = 4.6  // Per cent of their size added round the letters, so the scenes have room in them.
func laid(_ text: String, _ size: Double) -> CTLine {
    let whole = NSMutableAttributedString(string: text), scalars = text.unicodeScalars
    var start = scalars.startIndex
    while start < scalars.endIndex {
        let tamil = isTamil(scalars[start])
        var end = start
        while end < scalars.endIndex, isTamil(scalars[end]) == tamil { end = scalars.index(after: end) }
        whole.addAttribute(kCTFontAttributeName as NSAttributedString.Key, value: CTFontCreateWithName((tamil ? spec.tamil : spec.latin) as CFString, size * (tamil ? 1 : 0.86), nil), range: NSRange(start..<end, in: text))
        start = end
    }
    whole.addAttribute(kCTForegroundColorAttributeName as NSAttributedString.Key, value: CGColor(red: 1, green: 1, blue: 1, alpha: 1), range: NSRange(location: 0, length: whole.length))
    whole.addAttribute(kCTStrokeWidthAttributeName as NSAttributedString.Key, value: -heavier, range: NSRange(location: 0, length: whole.length))
    whole.addAttribute(kCTStrokeColorAttributeName as NSAttributedString.Key, value: CGColor(red: 1, green: 1, blue: 1, alpha: 1), range: NSRange(location: 0, length: whole.length))
    return CTLineCreateWithAttributedString(whole)
}
/// The title fills its room of the frame; each line's ink is measured, so the lines stand close.
func title() -> (MTLTexture, Double, Double) {
    let roomWide = spec.room[0] * aspect, roomTall = spec.room[1], base = 200.0
    guard let ruler = CGContext(data: nil, width: 8, height: 8, bitsPerComponent: 8, bytesPerRow: 32, space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fail("Could not draw the title.") }
    let inks = spec.lines.map { CTLineGetImageBounds(laid($0, base), ruler) }
    let gap = 0.20 * base, inkWide = Double(inks.map(\.width).max() ?? 1), inkTall = Double(inks.map(\.height).reduce(0, +)) + gap * Double(inks.count - 1)
    let unit = min(roomWide / inkWide, roomTall / inkTall), dots = Double(height) * 1.6 * unit, margin = 0.16 * Double(height) * 1.6  // Pixels for one of the ruler's.
    let w = min(8000, Int(inkWide * dots + 2 * margin)), h = Int(inkTall * dots + 2 * margin)
    guard let canvas = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fail("Could not draw the title.") }
    canvas.setLineJoin(.round)
    var top = Double(h) - margin
    for (line, ink) in zip(spec.lines, inks) {
        canvas.textPosition = CGPoint(x: (Double(w) - Double(ink.width) * dots) / 2 - Double(ink.minX) * dots, y: top - Double(ink.maxY) * dots)
        CTLineDraw(laid(line, base * dots), canvas)
        top -= (Double(ink.height) + gap) * dots
    }
    let flat = texture(.rgba8Unorm, w, h, .shaderRead, shared: true)
    flat.replace(region: MTLRegionMake2D(0, 0, w, h), mipmapLevel: 0, withBytes: canvas.data!, bytesPerRow: w * 4)
    let both: MTLTextureUsage = [.shaderRead, .shaderWrite]
    let close = texture(.rgba16Float, w, h, both), wide = texture(.rgba16Float, w, h, both), halo = texture(.rgba16Float, w, h, both), shape = texture(.rgba16Float, w, h, both, mips: true)
    let buffer = queue.makeCommandBuffer()!, letter = Float(base * dots)
    blurred(flat, close, max(1, letter * 0.010), buffer); blurred(flat, wide, max(1.5, letter * 0.028), buffer); blurred(flat, halo, Float(margin) * 0.30, buffer)
    run("rounded", [flat, close, wide, halo, shape], shape, buffer)
    let blit = buffer.makeBlitCommandEncoder()!; blit.generateMipmaps(for: shape); blit.endEncoding()
    buffer.commit(); buffer.waitUntilCompleted()
    let tall = Double(height) * 1.6
    return (shape, Double(w) / tall / 2, Double(h) / tall / 2)
}
let (shape, halfWide, halfTall) = title()

// ---- The film -------------------------------------------------------------------------------------------------------

/// A picture with a clear ground, and its shape.
func painting() -> (MTLTexture, Double) {
    let usage: MTLTextureUsage = [.shaderRead, .shaderWrite]
    guard !spec.over.isEmpty else { return (texture(.rgba8Unorm, 2, 2, usage), 1) }
    guard let from = CGImageSourceCreateWithURL(URL(fileURLWithPath: spec.over) as CFURL, nil), let image = CGImageSourceCreateImageAtIndex(from, 0, nil) else { fail("The portrait could not be read.") }
    let k = min(1, 2400 / Double(max(image.width, image.height))), edge = 0.12  // Nothing touches its edge.
    let iw = Double(image.width) * k, ih = Double(image.height) * k, room = edge * ih, w = Int(iw + 2 * room), h = Int(ih + 2 * room)
    guard let canvas = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: sRGB, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fail("The portrait could not be read.") }
    canvas.interpolationQuality = .high
    canvas.draw(image, in: CGRect(x: room, y: room, width: iw, height: ih))
    let flat = texture(.rgba8Unorm, w, h, usage, mips: true, shared: true)
    flat.replace(region: MTLRegionMake2D(0, 0, w, h), mipmapLevel: 0, withBytes: canvas.data!, bytesPerRow: w * 4)
    let buffer = queue.makeCommandBuffer()!, blit = buffer.makeBlitCommandEncoder()!
    blit.generateMipmaps(for: flat); blit.endEncoding()
    buffer.commit(); buffer.waitUntilCompleted()
    return (flat, Double(w) / Double(h))
}
let (over, overShape) = painting(), overTall = spec.overAt[2] * 1.24 / 2

let style: Float = ["red": 0, "gold": 1, "silver": 2][spec.style] ?? 0
let both: MTLTextureUsage = [.shaderRead, .shaderWrite], quarter = (max(1, width / 4), max(1, height / 4))
let sum = texture(.rgba16Float, width, height, both), hot = texture(.rgba16Float, quarter.0, quarter.1, both), glow = texture(.rgba16Float, quarter.0, quarter.1, both), out = texture(.rgba8Unorm, width, height, both, shared: true)
var pixels = Data(count: width * height * 4)
for frame in spec.frames {
    autoreleasepool {
        guard let buffer = queue.makeCommandBuffer() else { fail("The GPU stopped.") }
        let whole = [Double(width), Double(height), aspect, frame.seconds, frame.written, frame.turned, frame.rush, frame.fade, Double(style), Double(spec.near), Double(side), spec.far, halfWide, halfTall, spec.seed, 0, spec.overAt[0], spec.overAt[1], overTall * overShape, overTall, frame.painted, frame.printed, 0, 0].map(Float.init)
        let cameras = frame.cameras.flatMap { [$0[0], $0[1], $0[2], $0[3], $0[4], $0[5], 0, 0].map(Float.init) }
        run("draw", [sum, near, all, hung, shape, over], sum, buffer, [whole, cameras, held], many: UInt32(frame.cameras.count))
        run("brights", [sum, hot], hot, buffer, [whole])
        blurred(hot, glow, Float(height) / 4 * 0.022, buffer)
        run("finish", [sum, glow, out], out, buffer, [whole])
        buffer.commit(); buffer.waitUntilCompleted()
        if buffer.error != nil { fail("The GPU stopped: \(buffer.error!)") }
        pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
        FileHandle.standardOutput.write(pixels)
    }
}
