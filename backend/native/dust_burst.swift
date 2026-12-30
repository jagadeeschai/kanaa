// Dust thrown up from a struck drum or a stamped ground: fine grains that fly, slow in the air and sink, and the haze
// they leave. Arguments: width, height, frames a second, the first frame, how many. Frames go to stdout as BGRA, light
// on black (for a Screen layer). A frame depends only on its number.
import Foundation
import Metal

let given = CommandLine.arguments.dropFirst().compactMap(Double.init)
guard given.count == 5, let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { FileHandle.standardError.write("The dust needs the GPU.\n".data(using: .utf8)!); exit(2) }
let width = Int(given[0]), height = Int(given[1]), fps = given[2], first = Int(given[3]), frames = Int(given[4])

let source = """
#include <metal_stdlib>
using namespace metal;
struct Frame { float2 size; float now, before; };
struct Out { float4 at [[position]]; float2 in_; float light; float soft; float3 colour; };
static float rnd(float n, float k) { return fract(sin(n * 12.9898 + k * 78.233) * 43758.5453); }
// Where a grain is: thrown from the skin, held back by the air, sinking and wandering with it. In shares of the height.
static float2 where_(float n, float t, bool haze) {
    float side = rnd(n, 1.0) * 2.0 - 1.0, ring = rnd(n, 2.0) * 6.2832;
    float2 from = float2(cos(ring) * (0.10 + 0.24 * rnd(n, 3.0)), sin(ring) * 0.030);
    float up = haze ? 0.22 + 0.35 * rnd(n, 4.0) : 0.45 + 3.6 * pow(rnd(n, 4.0), 2.0), out = (from.x * 2.4 + side * 0.45) * (haze ? 0.7 : 0.6 + rnd(n, 5.0));
    float drag = haze ? 2.6 : 2.2 + 3.0 * rnd(n, 6.0), gone = (1.0 - exp(-drag * t)) / drag;
    float2 p = from + float2(out, -up) * gone;
    p.y += (haze ? 0.01 : 0.10 + 0.16 * rnd(n, 7.0)) * t * t;
    p += float2(sin(t * 2.1 + n), cos(t * 1.7 + n * 1.3)) * 0.018 * t;
    return p;
}
vertex Out grain(uint v [[vertex_id]], uint i [[instance_id]], constant Frame &f [[buffer(0)]]) {
    bool haze = i < 150; float n = float(i) + 0.5;
    float2 a = where_(n, f.now, haze), b = where_(n, max(0.0, f.before), haze);
    float2 middle = (a + b) * 0.5, along = a - b; float len = length(along);
    float2 dir = len > 1e-6 ? along / len : float2(1.0, 0.0), across = float2(-dir.y, dir.x);
    float r = haze ? (0.05 + 0.12 * rnd(n, 8.0)) * (0.5 + 1.1 * min(1.0, f.now * 1.6)) : (0.0007 + 0.0022 * pow(rnd(n, 8.0), 3.0));
    float2 c = float2(v & 1 ? 1.0 : -1.0, v & 2 ? 1.0 : -1.0);
    float2 p = middle + dir * c.x * (len * 0.5 + r) + across * c.y * r;
    float life = haze ? 1.3 + 1.1 * rnd(n, 9.0) : 0.45 + 1.7 * rnd(n, 9.0), left = saturate(1.0 - f.now / life);
    Out o;
    o.at = float4((p.x * f.size.y / f.size.x) * 2.0, -(p.y + 0.30) * 2.0, 0.0, 1.0);
    o.in_ = c; o.soft = haze ? 1.0 : 0.0;
    float spread = haze ? 1.0 : r / (r + len * 0.5);
    o.light = (haze ? 0.026 * smoothstep(0.0, 0.10, f.now) * left * left : 0.85 * left * spread * (0.35 + 0.65 * rnd(n, 10.0)));
    float hot = rnd(n, 11.0);
    o.colour = haze ? float3(1.0, 0.40, 0.14) : mix(float3(1.0, 0.30, 0.07), float3(1.0, 0.56, 0.22), hot * hot);
    return o;
}
fragment float4 lit(Out o [[stage_in]]) {
    float d = dot(o.in_, o.in_), a = o.soft > 0.5 ? exp(-3.2 * d) * saturate(1.0 - d) : smoothstep(1.0, 0.25, d);
    return float4(o.colour * o.light * a, 1.0);
}
kernel void shown(texture2d<float> sum [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], uint2 id [[thread_position_in_grid]]) {
    out.write(float4(pow(1.0 - exp(-1.5 * sum.read(id).rgb), 1.0 / 2.0), 1.0), id);
}
"""
let library = try! device.makeLibrary(source: source, options: nil)
let made = MTLRenderPipelineDescriptor()
made.vertexFunction = library.makeFunction(name: "grain"); made.fragmentFunction = library.makeFunction(name: "lit")
let colour = made.colorAttachments[0]!
colour.pixelFormat = .rgba16Float; colour.isBlendingEnabled = true; colour.sourceRGBBlendFactor = .one; colour.destinationRGBBlendFactor = .one
let grains = try! device.makeRenderPipelineState(descriptor: made), shown = try! device.makeComputePipelineState(function: library.makeFunction(name: "shown")!)
func texture(_ format: MTLPixelFormat, _ usage: MTLTextureUsage, _ storage: MTLStorageMode) -> MTLTexture {
    let about = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: false)
    about.usage = usage; about.storageMode = storage; return device.makeTexture(descriptor: about)!
}
let sum = texture(.rgba16Float, [.renderTarget, .shaderRead], .private), out = texture(.bgra8Unorm, [.shaderWrite, .shaderRead], .shared)
var pixels = Data(count: width * height * 4)
struct Frame { var size: SIMD2<Float>; var now, before: Float }
for n in first..<(first + frames) {
    var frame = Frame(size: SIMD2(Float(width), Float(height)), now: Float((Double(n) + 0.5) / fps), before: Float(Double(n) / fps))
    let buffer = queue.makeCommandBuffer()!, pass = MTLRenderPassDescriptor()
    pass.colorAttachments[0].texture = sum; pass.colorAttachments[0].loadAction = .clear; pass.colorAttachments[0].storeAction = .store
    let draw = buffer.makeRenderCommandEncoder(descriptor: pass)!
    draw.setRenderPipelineState(grains); draw.setVertexBytes(&frame, length: MemoryLayout<Frame>.stride, index: 0)
    draw.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: 7000); draw.endEncoding()
    let finish = buffer.makeComputeCommandEncoder()!
    finish.setComputePipelineState(shown); finish.setTexture(sum, index: 0); finish.setTexture(out, index: 1)
    finish.dispatchThreads(MTLSize(width: width, height: height, depth: 1), threadsPerThreadgroup: MTLSize(width: 16, height: 16, depth: 1)); finish.endEncoding()
    buffer.commit(); buffer.waitUntilCompleted()
    pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
    FileHandle.standardOutput.write(pixels)
}
