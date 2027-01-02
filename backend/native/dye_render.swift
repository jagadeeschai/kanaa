// Clothes in another colour (dye_service.py plans it): what was tapped takes a new colour and keeps its folds, its light
// and its weave. Every pixel is compared with the cloth's own colour and with what it must not be (skin, what was tapped
// to be left alone), both without their brightness, so shade and sun make no difference.
// PLAN is JSON: {"parts": [{"mask": PATH, "cloth": [r,g,b], "others": [[r,g,b]…], "dye": [r,g,b], "mid": m, "reach": d, "everywhere": bool}]}
// Colours are 0 to 1 as in the picture. MASK is a picture of any size: red where the cloth may be, blue where it surely is unless it is rather another
// cloth, green where it is whatever it looks like.
// Usage: dye_render PICTURE OUT PLAN [LONGEST SIDE]
import CoreGraphics
import Foundation
import ImageIO
import Metal
import UniformTypeIdentifiers

struct Part: Decodable { let mask: String; let cloth: [Float]; let others: [[Float]]; let dye: [Float]; let mid: Float; let reach: Float; let everywhere: Bool }
struct Plan: Decodable { let parts: [Part] }
struct Numbers { var cloth: SIMD4<Float>; var dye: SIMD4<Float>; var others: (SIMD4<Float>, SIMD4<Float>, SIMD4<Float>, SIMD4<Float>, SIMD4<Float>, SIMD4<Float>, SIMD4<Float>, SIMD4<Float>); var mid: Float; var reach: Float; var count: Int32; var everywhere: Int32 }

func fail(_ words: String) -> Never { FileHandle.standardError.write((words + "\n").data(using: .utf8)!); exit(2) }

let source = """
#include <metal_stdlib>
using namespace metal;
struct Numbers { float4 cloth, dye, others[8]; float mid, reach; int count, everywhere; };
constant float3 BRIGHT = float3(0.299, 0.587, 0.114);
constexpr sampler soft(filter::linear, address::clamp_to_edge);

/// A colour without its brightness. Nearly black has none to speak of, and leans to grey.
static float3 hueOf(float3 c) { float y = dot(c, BRIGHT); return (c + 0.02) / (y + 0.02); }

/// How far apart two colours are as cloth. Shade makes a cloth deeper in its own colour and sun paler, which counts little;
/// another colour altogether counts a lot: skin and cream cloth in shade are as deep as each other, and differ only in that.
static float apart(float3 a, float3 b, float turning) {
    float3 u = hueOf(a) - 1, v = hueOf(b) - 1;
    float p = length(u), q = length(v);
    float turn = p > 1e-4 && q > 1e-4 ? acos(clamp(dot(u, v) / (p * q), -1.0, 1.0)) : 0;
    return length(float2(0.6 * (p - q), turning * min(p, q) * min(turn, 1.2)));
}

/// How much a pixel is this cloth: near its colour, and nearer to it than to anything it must not be.
kernel void judged(texture2d<float> picture [[texture(0)]], texture2d<float> mask [[texture(1)]], texture2d<float, access::write> out [[texture(2)]],
                   constant Numbers& n [[buffer(0)]], uint2 at [[thread_position_in_grid]]) {
    float2 size = float2(out.get_width(), out.get_height()), uv = (float2(at) + 0.5) / size, step = 1.0 / size;
    float3 c = float3(0);
    float all = 0;
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { float w = (x == 0 ? 2 : 1) * (y == 0 ? 2 : 1); c += w * picture.sample(soft, uv + float2(x, y) * step).rgb; all += w; }
    c /= all;
    float y = dot(c, BRIGHT), own = apart(c, n.cloth.rgb, 1.5), other = 9;
    for (int k = 0; k < n.count; k++) other = min(other, apart(c, n.others[k].rgb, 3));
    float stray = abs(log2(max(y, 0.004) / n.mid));
    if (n.everywhere == 1) own += 0.5 * smoothstep(1.2, 2.2, stray);  // Black hair is no cream sari, whatever its colour says.
    else own *= smoothstep(0.02, 0.16, y);  // In deep shade colours say little: what lies in the tapped cloth is the cloth. Hair is as dark, so not when looking all over somebody.
    float like = (1 - smoothstep(0.75 * n.reach, 1.25 * n.reach, own)) * smoothstep(-0.08, 0.12, (other - own) / (other + own + 1e-4));
    float4 where = mask.sample(soft, uv);  // Red: where it may be. Blue: where it is, a hollow or a patch of sun with the cloth all round.
    like = max(like, smoothstep(0.3, 0.7, where.b) * smoothstep(-0.12, 0.04, (other - own) / (other + own + 1e-4)));
    like = max(like, smoothstep(0.3, 0.7, where.g));
    out.write(float4(like * smoothstep(0.3, 0.7, where.r)), at);
}

/// Lone specks go, pinholes close: each pixel is led by what most of its neighbours are, more by those of its own colour.
kernel void settled(texture2d<float> judged [[texture(0)]], texture2d<float> picture [[texture(1)]], texture2d<float, access::write> out [[texture(2)]], uint2 at [[thread_position_in_grid]]) {
    int2 size = int2(out.get_width(), out.get_height());
    float3 here = picture.read(at).rgb;
    float sum = 0, all = 0;
    for (int y = -3; y <= 3; y++) for (int x = -3; x <= 3; x++) {
        uint2 q = uint2(clamp(int2(at) + int2(x, y), int2(0), size - 1));
        float3 d = picture.read(q).rgb - here;
        float w = exp(-float(x * x + y * y) / 6.0 - dot(d, d) / 0.006);
        sum += w * judged.read(q).r; all += w;
    }
    out.write(float4(smoothstep(0.12, 0.88, sum / all)), at);
}

kernel void dyed(texture2d<float> picture [[texture(0)]], texture2d<float> share [[texture(1)]], texture2d<float, access::write> out [[texture(2)]],
                 constant Numbers& n [[buffer(0)]], uint2 at [[thread_position_in_grid]]) {
    float4 was = picture.read(at);
    float3 c = was.rgb, tone = n.dye.rgb;
    float y = dot(c, BRIGHT), want = max(dot(tone, BRIGHT), 0.02);
    // Light and shade keep their places; a dark cloth made light keeps less of its contrast, or its weave turns to grain.
    float power = clamp(1.0 - 0.22 * log2(want / n.mid), 0.62, 1.15), bright = want * pow(max(y, 0.004) / n.mid, power);
    float3 made = tone / want * bright;
    float over = smoothstep(0.72, 1.1, max(made.r, max(made.g, made.b)) * 0.5 + bright * 0.5);
    made = mix(made, float3(min(bright, 1.0)), 0.5 * over);
    out.write(float4(mix(c, clamp(made, 0.0, 1.0), share.read(at).r), was.a), at);
}
"""

let words = CommandLine.arguments
guard words.count >= 4, let data = FileManager.default.contents(atPath: words[3]), let plan = try? JSONDecoder().decode(Plan.self, from: data), !plan.parts.isEmpty else { fail("usage: dye_render PICTURE OUT PLAN [SIDE]") }
guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { fail("no GPU") }

/// The picture the right way up, at most `side` long, as plain sRGB bytes.
func pixels(_ path: String, side: Int?) -> (bytes: [UInt8], width: Int, height: Int) {
    guard let file = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil) else { fail("cannot read \(path)") }
    let facts = CGImageSourceCopyPropertiesAtIndex(file, 0, nil) as? [CFString: Any], w = facts?[kCGImagePropertyPixelWidth] as? Int ?? 4096, h = facts?[kCGImagePropertyPixelHeight] as? Int ?? 4096
    let asked: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceThumbnailMaxPixelSize: min(side ?? .max, max(w, h))]
    guard let image = CGImageSourceCreateThumbnailAtIndex(file, 0, asked as CFDictionary) else { fail("cannot read \(path)") }
    var bytes = [UInt8](repeating: 0, count: image.width * image.height * 4)
    let space = CGColorSpace(name: CGColorSpace.sRGB)!
    bytes.withUnsafeMutableBytes { room in
        let canvas = CGContext(data: room.baseAddress, width: image.width, height: image.height, bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
    }
    return (bytes, image.width, image.height)
}
func texture(_ width: Int, _ height: Int, _ format: MTLPixelFormat, _ bytes: [UInt8]? = nil) -> MTLTexture {
    let about = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: false)
    about.usage = [.shaderRead, .shaderWrite]
    guard let made = device.makeTexture(descriptor: about) else { fail("the picture is too large") }
    if let bytes { made.replace(region: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0, withBytes: bytes, bytesPerRow: width * 4) }
    return made
}

let library: MTLLibrary
do { library = try device.makeLibrary(source: source, options: nil) } catch { fail("\(error)") }
func kernel(_ name: String) -> MTLComputePipelineState { try! device.makeComputePipelineState(function: library.makeFunction(name: name)!) }
let judged = kernel("judged"), settled = kernel("settled"), dyed = kernel("dyed")
let first = pixels(words[1], side: words.count > 4 ? Int(words[4]) : nil), width = first.width, height = first.height
let original = texture(width, height, .rgba8Unorm, first.bytes)
var now = original
func run(_ state: MTLComputePipelineState, _ textures: [MTLTexture], _ numbers: Numbers) {
    var numbers = numbers
    let buffer = queue.makeCommandBuffer()!, encoder = buffer.makeComputeCommandEncoder()!
    encoder.setComputePipelineState(state)
    for (k, each) in textures.enumerated() { encoder.setTexture(each, index: k) }
    encoder.setBytes(&numbers, length: MemoryLayout<Numbers>.stride, index: 0)
    encoder.dispatchThreads(MTLSize(width: width, height: height, depth: 1), threadsPerThreadgroup: MTLSize(width: 16, height: 16, depth: 1))
    encoder.endEncoding(); buffer.commit(); buffer.waitUntilCompleted()
    if let error = buffer.error { fail("\(error)") }
}
func four(_ c: [Float]) -> SIMD4<Float> { SIMD4(c[0], c[1], c[2], 1) }
for part in plan.parts {
    let seen = pixels(part.mask, side: nil), mask = texture(seen.width, seen.height, .rgba8Unorm, seen.bytes)
    let others = part.others.prefix(8).map(four) + Array(repeating: SIMD4<Float>(0, 0, 0, 0), count: max(0, 8 - part.others.count))
    let numbers = Numbers(cloth: four(part.cloth), dye: four(part.dye), others: (others[0], others[1], others[2], others[3], others[4], others[5], others[6], others[7]), mid: part.mid, reach: part.reach, count: Int32(min(8, part.others.count)), everywhere: part.everywhere ? 1 : 0)
    let raw = texture(width, height, .r16Float), clean = texture(width, height, .r16Float), next = texture(width, height, .rgba8Unorm)
    run(judged, [original, mask, raw], numbers)  // Always by the picture as it was: a colour just given is no cloth of the next part.
    run(settled, [raw, original, clean], numbers)
    run(dyed, [now, clean, next], numbers)
    now = next
}
var bytes = [UInt8](repeating: 0, count: width * height * 4)
now.getBytes(&bytes, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0)
let space = CGColorSpace(name: CGColorSpace.sRGB)!
let canvas = CGContext(data: &bytes, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
let kind = words[2].lowercased().hasSuffix(".png") ? UTType.png : UTType.jpeg
guard let image = canvas.makeImage(), let file = CGImageDestinationCreateWithURL(URL(fileURLWithPath: words[2]) as CFURL, kind.identifier as CFString, 1, nil) else { fail("cannot write") }
CGImageDestinationAddImage(file, image, [kCGImageDestinationLossyCompressionQuality: 0.96] as CFDictionary)
if !CGImageDestinationFinalize(file) { fail("cannot write") }
