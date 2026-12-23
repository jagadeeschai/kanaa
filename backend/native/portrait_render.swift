// A person's or a picture's cameo for film credits, on the GPU (portrait_service.py): the photo itself, or a line
// drawing made from it, in a round frame with a thin gold rim, or whole and unframed. Core Image on the photo's own
// pixels, so a likeness is never invented.
// Usage: portrait_render PHOTO TARGET.png STYLE FRAME SIDE X Y W H
//   STYLE photo | drawing;  FRAME round | whole;  SIDE the longest side of the result in pixels;
//   X Y W H the part to show, as shares of the photo from its top left.
import CoreImage
import Foundation

let arguments = CommandLine.arguments
guard arguments.count == 10, let side = Double(arguments[5]), let x = Double(arguments[6]), let y = Double(arguments[7]),
      let w = Double(arguments[8]), let h = Double(arguments[9]), ["photo", "drawing"].contains(arguments[3]), ["round", "whole"].contains(arguments[4]),
      let photo = CIImage(contentsOf: URL(fileURLWithPath: arguments[1]), options: [.applyOrientationProperty: true]) else {
    FileHandle.standardError.write("usage: portrait_render PHOTO TARGET STYLE FRAME SIDE X Y W H\n".data(using: .utf8)!)
    exit(2)
}
let drawing = arguments[3] == "drawing", round = arguments[4] == "round"
let space = CGColorSpace(name: CGColorSpace.sRGB)!
let context = CIContext(options: [.workingColorSpace: NSNull(), .outputColorSpace: NSNull()])

let full = photo.extent
let part = CGRect(x: full.minX + full.width * x, y: full.maxY - full.height * (y + h), width: full.width * w, height: full.height * h)
let scale = side / max(part.width, part.height)
let size = CGSize(width: (part.width * scale).rounded(), height: (part.height * scale).rounded())
let bounds = CGRect(origin: .zero, size: size)
var picture = photo.clampedToExtent().transformed(by: CGAffineTransform(translationX: -part.minX, y: -part.minY))
    .applyingFilter("CILanczosScaleTransform", parameters: ["inputScale": scale, "inputAspectRatio": 1]).cropped(to: bounds)

func soft(_ image: CIImage, _ radius: Double) -> CIImage {
    image.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: ["inputRadius": radius]).cropped(to: bounds)
}

if drawing {
    // As a pencil artist works: soft shading laid in slanting strokes where the picture is dark, and firm lines where
    // it is darker than what is just around it. The tone is what keeps the likeness; lines alone turn a face to a stencil.
    let grey = CIColorKernel(source: "kernel vec4 grey(__sample s) { float g = dot(s.rgb, vec3(0.299, 0.587, 0.114)); return vec4(g, g, g, 1.0); }")!
    let pencil = CIColorKernel(source: """
    kernel vec4 pencil(__sample fine, __sample near, __sample wide, __sample around, float unit) {
        float line = 1.0 - smoothstep(0.62, 0.985, (fine.r + 0.03) / (near.r + 0.03));
        float form = 1.0 - smoothstep(0.35, 1.0, (fine.r + 0.05) / (wide.r + 0.05));
        // Lit against the picture's own light, so a night scene and an old print both use the whole range.
        float light = clamp(near.r / (around.r * 1.35 + 0.10), 0.0, 1.0);
        float shade = pow(1.0 - light, 1.25);
        vec2 at = destCoord() / unit;
        float stroke = 0.5 + 0.5 * sin((at.x + at.y * 0.62) * 1.05 + sin(at.y * 0.021) * 2.0 + sin(at.x * 0.037));
        float hatch = shade * mix(0.62, 1.12, stroke);
        float lead = clamp(hatch * 0.86 + line * 0.62 + form * 0.42, 0.0, 0.94);
        return vec4(mix(vec3(0.957, 0.933, 0.886), vec3(0.120, 0.105, 0.098), lead), 1.0);
    }
    """)!
    let calm = picture.clampedToExtent().applyingFilter("CINoiseReduction", parameters: ["inputNoiseLevel": 0.02, "inputSharpness": 0.5]).cropped(to: bounds)
    let base = grey.apply(extent: bounds, arguments: [calm])!
    let unit = Double(max(size.width, size.height)) / 1000
    picture = pencil.apply(extent: bounds, arguments: [soft(base, 0.9 * unit), soft(base, 5 * unit), soft(base, 24 * unit), soft(base, 200 * unit), 2.0 * unit])!
}
if round {
    // The rim is a thin gold line with a hair of dark between it and the picture, smooth at any size it is shown.
    let cameo = CIColorKernel(source: """
    kernel vec4 cameo(__sample s, vec2 middle, float radius) {
        float r = distance(destCoord(), middle);
        float edge = radius / 500.0;
        float picture = 1.0 - smoothstep(-edge, edge, r - radius * 0.955);
        float rim = smoothstep(-edge, edge, r - radius * 0.972) * (1.0 - smoothstep(-edge, edge, r - radius * 0.992));
        vec3 gold = vec3(0.914, 0.784, 0.486);
        return vec4(s.rgb * picture + gold * rim, clamp(picture + rim, 0.0, 1.0));
    }
    """)!
    let radius = min(size.width, size.height) / 2
    picture = cameo.apply(extent: bounds, arguments: [picture, CIVector(x: size.width / 2, y: size.height / 2), radius])!
}
guard let made = context.createCGImage(picture, from: bounds, format: .RGBA8, colorSpace: space) else { exit(3) }
do {
    try context.writePNGRepresentation(of: CIImage(cgImage: made, options: [.colorSpace: NSNull()]), to: URL(fileURLWithPath: arguments[2]), format: .RGBA8, colorSpace: space)
} catch {
    FileHandle.standardError.write("\(error)\n".data(using: .utf8)!)
    exit(3)
}
