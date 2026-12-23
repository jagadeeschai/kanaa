// Living pictures on the GPU (living_picture_service.py): a camera moves through a still picture split into three layers:
// the scene, what stands in it (trees, pillars) and people, each filled in behind the one before. Each has its own nearness for every pixel, so near things move more than far ones and what they uncover
// is real picture, not a stretched edge. Mist and dust lie in the depth between: behind near things, over far ones.
// Usage: living_render WIDTH HEIGHT FOLDER
// FOLDER holds back, middle and front, each as .rgba (8-bit; alpha is the layer's edge, or in back,
// which has none, how far each thing counts as in front of words laid in the scene) and .f32 (nearness 0..1).
// Each frame is 16 float32s on stdin (see Frame). Writes one RGBA frame each on stdout: alpha is what covers such words, moved.
import Foundation
import Metal

func fail(_ words: String) -> Never { FileHandle.standardError.write((words + "\n").data(using: .utf8)!); exit(2) }
let arguments = CommandLine.arguments
guard arguments.count == 4, let width = Int(arguments[1]), let height = Int(arguments[2]) else { fail("usage: living_render WIDTH HEIGHT FOLDER") }
let folder = URL(fileURLWithPath: arguments[3])

let source = """
#include <metal_stdlib>
using namespace metal;
struct Frame {
    float2 shift;     // How far a nearest thing has moved, in pixels.
    float zoom;       // How much nearer the camera is: a nearest thing grows by this share.
    float base;       // Zoomed in this much throughout, so no edge of the picture shows.
    float2 centre;    // Where the camera heads, in pixels.
    float pivot;      // The nearness that stays still while the rest swings round it (orbit); 0 for a plain move.
    float far;        // The farthest scene still moves this share.
    float seconds;
    float dust;       // 0..1
    float mist;       // 0..1
    float seed;
    packed_float3 light;  // The colour of the scene's light, for dust and mist.
    float peopleOnly;     // 1: alpha is the people alone, not everything that stands in front.
};
constexpr sampler smooth(filter::linear, address::clamp_to_edge, coord::pixel);
constexpr sampler nearness(filter::linear, address::clamp_to_edge, coord::pixel);

// Catmull-Rom from nine bilinear reads: a moving picture stays as sharp as the still one.
static float4 sharp(texture2d<float> t, float2 p) {
    float2 middle = floor(p - 0.5) + 0.5, f = p - middle;
    float2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f)), w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    float2 w2 = f * (0.5 + f * (2.0 - 1.5 * f)), w3 = f * f * (-0.5 + 0.5 * f);
    float2 w12 = w1 + w2;
    float2 at[3] = {middle - 1.0, middle + w2 / w12, middle + 2.0}, w[3] = {w0, w12, w3};
    float4 sum = 0.0;
    for (int y = 0; y < 3; y++) for (int x = 0; x < 3; x++)
        sum += t.sample(smooth, float2(at[x].x, at[y].y)) * w[x].x * w[y].y;
    return clamp(sum, 0.0, 1.0);
}

static float weight(float near, constant Frame &c) { return c.far + (1.0 - c.far) * near; }

// Where in the still picture the thing seen at `p` is. Its nearness decides how far it moved, and that is only known
// once it is found, so the answer is refined a few times.
static float2 found(texture2d<float> near, float2 p, constant Frame &c, thread float &depth) {
    float2 q = (p - c.centre) / c.base + c.centre;
    for (int k = 0; k < 8; k++) {
        depth = near.sample(nearness, q).r;
        float w = weight(depth, c), swing = w - (c.pivot > 0.0 ? weight(c.pivot, c) : 0.0);
        q = mix(q, (p - c.centre - c.shift * swing) / (c.base * (1.0 + c.zoom * w)) + c.centre, 0.8);
    }
    return q;
}

static float hash(float2 p) { p = fract(p * float2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
static float noise(float2 p) {
    float2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + float2(1, 0)), f.x), mix(hash(i + float2(0, 1)), hash(i + float2(1, 1)), f.x), f.y);
}
static float cloud(float2 p) { return 0.5 * noise(p) + 0.27 * noise(p * 2.1 + 7.3) + 0.15 * noise(p * 4.3 + 1.7) + 0.08 * noise(p * 8.7); }

// Specks at one distance: each cell of a grid holds one, floating on its own path and catching the light now and then.
static float specks(float2 p, float near, float cell, float radius, constant Frame &c) {
    float w = weight(near, c);
    float2 q = (p - c.centre - c.shift * w) / (1.0 + c.zoom * w) + c.centre;
    q += float2(6.0, -4.0) * c.seconds * (0.4 + near) * cell / 90.0;
    float total = 0.0;
    float2 home = floor(q / cell);
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
        float2 id = home + float2(x, y);
        float a = hash(id + c.seed), b = hash(id * 1.7 + 3.1 + c.seed), d = hash(id * 2.3 + 9.7 + c.seed);
        if (d > 0.55) continue;
        float2 at = (id + 0.5 + 0.3 * float2(sin(c.seconds * (0.3 + a) + a * 6.28), cos(c.seconds * (0.25 + b) + b * 6.28)) + 0.2 * (float2(a, b) - 0.5)) * cell;
        float r = radius * (0.5 + b);
        float glint = 0.35 + 0.65 * pow(0.5 + 0.5 * sin(c.seconds * (0.7 + a * 1.3) + b * 6.28), 2.0);
        total += (1.0 - smoothstep(0.0, r, distance(q, at))) * glint * (0.4 + 0.6 * a);
    }
    return total;
}

kernel void draw(texture2d<float> back [[texture(0)]], texture2d<float> middle [[texture(1)]], texture2d<float> front [[texture(2)]],
                 texture2d<float> backNear [[texture(3)]], texture2d<float> middleNear [[texture(4)]], texture2d<float> frontNear [[texture(5)]],
                 texture2d<float, access::write> out [[texture(6)]], constant Frame &c [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float2 p = float2(id) + 0.5, size = float2(out.get_width(), out.get_height());
    float backDepth, middleDepth, frontDepth;
    float2 b = found(backNear, p, c, backDepth), m = found(middleNear, p, c, middleDepth), f = found(frontNear, p, c, frontDepth);
    float3 colour = sharp(back, b).rgb;
    float4 things = sharp(middle, m), people = sharp(front, f);
    float cover = 1.0 - (1.0 - things.a) * (1.0 - people.a);
    float depth = mix(mix(backDepth, middleDepth, things.a), frontDepth, people.a);
    float unit = max(size.x, size.y) / 1920.0;
    if (c.mist > 0.0) {  // Thicker the farther away, drifting slowly, and never over what stands in front.
        float2 at = b / (520.0 * unit) + float2(c.seconds * 0.05, 0.0);
        float bank = smoothstep(0.32, 0.72, cloud(at * float2(1.0, 2.4) + c.seed));
        float low = smoothstep(0.15, 0.6, p.y / size.y) * (1.0 - smoothstep(0.75, 1.0, p.y / size.y) * 0.5);
        float thick = c.mist * bank * low * (1.0 - smoothstep(0.15, 0.75, backDepth)) * 0.6;
        colour = mix(colour, mix(float3(c.light), float3(dot(colour, float3(0.2126, 0.7152, 0.0722))), 0.25), thick);
    }
    colour = mix(mix(colour, things.rgb, things.a), people.rgb, people.a);
    if (c.dust > 0.0) {  // Three distances; a speck shows only where nothing nearer is in the way.
        float light = 0.0;
        light += specks(p, 0.35, 80.0 * unit, 4.0 * unit, c) * (1.0 - smoothstep(0.25, 0.45, depth)) * 0.9;
        light += specks(p + 311.0, 0.7, 150.0 * unit, 6.5 * unit, c) * (1.0 - smoothstep(0.6, 0.85, depth)) * 0.9;
        light += specks(p + 733.0, 1.25, 400.0 * unit, 20.0 * unit, c) * 0.35;
        float3 glow = clamp(float3(c.light) * light * c.dust, 0.0, 1.0);
        colour = 1.0 - (1.0 - colour) * (1.0 - glow);
    }
    colour += (hash(p + 0.37) - 0.5) / 255.0;  // Smooth skies stay smooth in 8 bits.
    // What covers words laid in the scene: people, and the things marked for it in the back picture's alpha.
    float covers = c.peopleOnly > 0.5 ? people.a : max(people.a, things.a * back.sample(nearness, m).a);
    out.write(float4(clamp(colour, 0.0, 1.0), covers), id);
}
"""

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { fail("No GPU found.") }
let pipeline: MTLComputePipelineState
do { pipeline = try device.makeComputePipelineState(function: device.makeLibrary(source: source, options: nil).makeFunction(name: "draw")!) }
catch { fail("Could not set up the GPU: \(error)") }

func texture(_ format: MTLPixelFormat, _ usage: MTLTextureUsage) -> MTLTexture {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: false)
    d.usage = usage; d.storageMode = .shared
    guard let t = device.makeTexture(descriptor: d) else { fail("The picture is too big for the GPU.") }
    return t
}
func load(_ name: String, _ format: MTLPixelFormat) -> MTLTexture {
    guard let data = try? Data(contentsOf: folder.appendingPathComponent(name)), data.count == width * height * 4 else { fail("\(name) is missing or the wrong size.") }
    let t = texture(format, .shaderRead)
    data.withUnsafeBytes { t.replace(region: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0, withBytes: $0.baseAddress!, bytesPerRow: width * 4) }
    return t
}
let names = ["back", "middle", "front"]
let textures = names.map { load($0 + ".rgba", .rgba8Unorm) } + names.map { load($0 + ".f32", .r32Float) }
let out = texture(.rgba8Unorm, [.shaderWrite])
let input = FileHandle.standardInput, output = FileHandle.standardOutput
var pixels = Data(count: width * height * 4)

while let head = try? input.read(upToCount: 64), head.count == 64 {
    autoreleasepool {
        var v = [Float](repeating: 0, count: 16)
        _ = v.withUnsafeMutableBytes { head.copyBytes(to: $0) }
        guard let buffer = queue.makeCommandBuffer(), let encoder = buffer.makeComputeCommandEncoder() else { fail("The GPU stopped.") }
        encoder.setComputePipelineState(pipeline)
        for (k, t) in textures.enumerated() { encoder.setTexture(t, index: k) }
        encoder.setTexture(out, index: 6)
        encoder.setBytes(&v, length: 64, index: 0)
        encoder.dispatchThreads(MTLSize(width: width, height: height, depth: 1), threadsPerThreadgroup: MTLSize(width: 16, height: 16, depth: 1))
        encoder.endEncoding(); buffer.commit(); buffer.waitUntilCompleted()
        if buffer.error != nil { fail("The GPU stopped: \(buffer.error!)") }
        pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
        output.write(pixels)
    }
}
