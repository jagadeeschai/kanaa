// Kanaa's GPU render engine (foundation): draws each frame of a timeline with Core Image on the GPU and hands it straight
// to the hardware H.264 encoder. Only what is on screen at a frame is touched, video is decoded by the Media Engine, and
// nothing passes through the CPU frame by frame.
//
// Input: a plan made by app/services/gpu_render.py (JSON file path as the only argument). Every per-frame value (place,
// size, opacity) is worked out there with the same maths as the ffmpeg export, so this file only draws.
// Output: a silent MP4 at plan.output; "frame N" lines on stdout as progress, then "done".
import AVFoundation
import CoreImage
import Foundation
import Metal

struct MusicBars: Decodable {
    let bounds, rgb: [Double]
    let pad, gap, length: Double
    let levels: [[Double]]
    let mode, style: String
    let wave: MusicWave?  // The wave mode's dots and lines (visualizer_graphics.gpu_wave), drawn by musicWave.
    let laid: MusicLaid?  // Bars and mirror at twice the size (visualizer_graphics.gpu_laid), rounded as Pillow rounds.
}

struct MusicLaid: Decodable {
    let x: [Double]
    let width, floor, mid, inner, radius: Double
}

struct MusicWave: Decodable {
    let x, from: [Double]  // Each dot's centre, and where the line into it starts (frame pixels, y down).
    let mid, span, radius, width: Double  // A level's height is mid − (level − ½)·2·span.
}

struct Item: Decodable {
    let ass: AssTitle?  // A plain title as libass's letter masks (ass_masks), coloured and laid here (assPicture).
    let around: [Double]?  // A knockout title's card colour and cover (0-255) past its edges: posed as zoom_reveal.frames (knockoutPosed).
    let assStates: [AssTitle]?  // A caption as libass's masks per highlight state (gpu_documentary.caption); `shown` picks the state.
    let design: DesignTitle?  // A laid-out title (title_design.gpu_plan): its words as masks over a backing drawn here (designPicture).
    let sprites: Sprites?  // A diagram laid from small sprites per state (diagram_graphics.sprite_sheet); `shown` picks the state.
    let strokes: Strokes?  // Arrows, circles, boxes, callouts, spotlights, outlines and icons as shapes per state (stroke_graphics.plan).
    let bars: MusicBars?
    let cinemaBars: [Int]?  // An adjustment span's cinema bars: each bar's height in pixels per frame.
    let particles: [[Double]]?  // Per frame [mode, progress]: 1 particle-form, 2 magic, 3 write-on, 4 dust, 5 shatter (particle_frames).
    let light: Light?  // A title written in light (light_writing.plan).
    let magic: Magic?  // A title of liquid gold, lightning or flowers (title_magic.plan).
    let shatter: Shatter?  // A title breaking like glass (shatter.plan).
    let titleSurface: TitleSurface?
    let colour: Colour?
    let wheels: Wheels?
    let film: Film?
    let glow: Glow?
    let key: Key?
    let maskPath: String?
    let blend: String?
    let blurBox: BlurBoxPlan?  // A blur box (gpu_render.blur_box_plan): its soft mask posed, what lies under it blurred or in blocks.
    let composite: CompositePlan?  // Colour match, edge tightening and light wrap (gpu_render.composite_plan).
    let rotation: [Double]?
    let zoomBlur: ZoomBlur?
    let fx: Fx?  // Stylised clip effects (gpu_fx.plan): the picture worked on in its fitted working canvas (stylised).
    let kind: String  // "image" or "video"
    let path: String
    let paths: [String]?  // An image item that changes picture (a karaoke title): the pictures, and which one each frame shows.
    let shown: [Int]?
    let start: Int  // First frame on the timeline.
    let frames: Int
    let sourceIn: Double  // Source seconds at the item's first frame.
    let stretch: Double?  // Width against height, before the picture is fitted (timeline_schema.Clip.stretch).
    let crop: [Double]?  // The part of the picture shown: x0, y0, x1, y1 as shares, top left (timeline_schema.Crop).
    let times: [Double]?  // A speed ramp: the source second each frame shows (ramp.py). Otherwise sourceIn + frame × speed.
    let speed: Double
    let x: [Double]  // Per frame of the item: centre, as a fraction of the frame (y down).
    let y: [Double]
    let scale: [Double]  // Of the picture fitted inside the frame.
    let opacity: [Double]
    let dx: [Double]?
    let dy: [Double]?
    let zoom: [Double]?
    let blur: [Double]?
    let transition: Transition?  // Mixes this item with the one before it (same layer) over its first frames.
    let shutter: [Int]?  // Per frame, 1 where motion blur may smear the item (Timeline.shutter_blur; gpu_render.plan).
    let splitLeft: [Double]?  // Per frame: only what lies right of this x shows (pixels; a before / after divider's compared clip).
    let turn: [Double]?  // The clip's own turn (adjust_filters): quarter turns clockwise (0, 90, 180, 270), then flip across, flip up and down (0 or 1).
    let hdr: Hdr?  // An HDR video, tone mapped to BT.709 as the export's HDR_TO_BT709 does (hdrKernel).
    let shape: ShapeCut?  // A shape mask: only the posed frame inside it shows (gpu_render.shape_plan, shapeCut).
}

struct ShapeCut: Decodable {
    let points: [[Double]]  // Corners in frame pixels, y down.
    let feather: Double  // The soft edge: a Gaussian's sigma in pixels.
}

struct AssTitle: Decodable {
    let masks: [String]  // Grey PNGs, in libass's drawing order (shadow, outline, fill).
    let colours: [[Double]]  // Each mask's colour, 0-255, alpha as ffmpeg reads it (255 - libass's transparency).
    let origins: [[Double]]  // Each mask's top left in the frame (pixels, y down).
    let cover: Bool?  // A caption: laid over black and over white, its cover taken from the two (ass_masks.cover).
    let knockout: Knockout?  // Video inside the words: a card in this colour, the letters cut out (title_finish).
    let fill: Fill?  // Gold, a gradient or a picture refilling the white letters' body (title_finish, text_fill).
    struct Knockout: Decodable { let colour: [Double]; let wash: Double; let ring: Double }
    struct Fill: Decodable { let kind: String; let box: [Double]; let colours: [[Double]]; let picture: String }
}

// A laid-out title (title_design.layout): its word parts as libass's masks, bottom to top, over a backing of groups of
// shapes (title_art), each group drawn at its scale (2: twice the size, then shrunk, as title_art.draw does with Pillow).
struct DesignTitle: Decodable {
    struct Part: Decodable {
        let kind: String  // ellipse, round, polygon, line (drawn at the group's scale); ramp, rect (whole pixels).
        let colour: [Double]  // 0-255, straight; a ramp's or rect's alpha is its opacity.
        let box: [Double]?  // Frame pixels, y down: x0, y0, x1, y1.
        let radius: Double?
        let points: [[Double]]?
        let offset: Double?  // A polygon moved by this much both ways (the paper's shadow).
        let width: Double?  // A line's width in drawn pixels.
        let opacity: Double?
        let solid: Double?  // A ramp is solid to here, then fades out over `fade` (title_design: the gradient bar).
        let fade: Double?
    }
    struct Group: Decodable { let scale: Int; let parts: [Part]; let blur: Double?; let grain: Double?; let seed: Double?; let alpha: Double? }
    let words: [AssTitle]
    let groups: [Group]
    // Finished as render_text_image finishes the design's picture: a knockout card cut by its whole cover, or its white
    // body refilled (the box found here, designFinished).
    let knockout: AssTitle.Knockout?
    let fill: Fill?
    struct Fill: Decodable { let kind: String; let colours: [[Double]]; let picture: String }
}

struct Sprites: Decodable {
    struct Post: Decodable { let shadow: [Double]?; let glow: Double?; let blur: Double?; let chalk: String?; let board: String?; let crop: [Double]? }
    let paths: [String]
    let origins: [[Double]]  // Each sprite's top left in the frame (pixels, y down).
    let states: [[[Double]]]  // Per state, bottom to top: [sprite, strength, dx, dy, clip x (-1: none)], and optionally
                              // [mode, a, b, c, d]: 1 a rect clip, 2 written on to a soft edge, 3 a sweep, 4 enlarged and moved (sprite_parts._encoded).
    let post: Post?  // Over the whole graphic: a backlight's softening blur, neon's glow, the clean style's shadow (chart_graphics.shadowed);
                     // on a board the chalk's grain and the board under it (sprite_parts.board_post).
}

// The clean style's shadow (chart_graphics.shadowed): black, as opaque as the tighter or the softer blur of the ink.
let shadeKernel = CIColorKernel(source: """
kernel vec4 shade(__sample tight, __sample soft) {
    float a = max(tight.a * 0.85, min(1.0, soft.a * 1.4));
    return vec4(0.0, 0.0, 0.0, a);
}
""")!

struct Colour: Decodable {
    let tint: [Double]
    let power: Double
    let fade: Double
    let contrast: Double
    let saturation: Double
}

/// Colour wheels (colour_wheels.py): lift, gamma and gain per channel, after the colour constants.
struct Wheels: Decodable {
    let lift: [Double]
    let gamma: [Double]
    let gain: [Double]
}

/// A clip's chroma key (key_constants in gpu_render.py): key colour in BT.709 limited-range chroma, and its despill.
struct Key: Decodable {
    let u: Double
    let v: Double
    let similarity: Double
    let softness: Double
    let spill: Double
    let kind: Int  // 1 green screen, 2 blue
}

/// Old film stock (old_film_filters): a warm faded channel mix, then grain that changes every frame.
struct Film: Decodable {
    let mix: [Double]  // rr, rg, gg, gb, bb
    let grain: Double  // Strength in 8-bit levels.
}

// The export's colorchannelmixer, then uniform noise of the same strength in each channel (ffmpeg's noise=allf=t+u
// is random too, so the two match in strength, not grain for grain). Alpha is left as it is.
let filmKernel = CIColorKernel(source: """
float filmHash(vec2 p, float n) { return fract(sin(dot(p, vec2(12.9898, 78.233)) + n * 37.719) * 43758.5453); }
kernel vec4 film(__sample s, vec3 mixA, vec2 mixB, float grain, float frame) {
    vec3 c = s.a > 0.0 ? s.rgb / s.a : vec3(0.0);
    c = vec3(mixA.x * c.r + mixA.y * c.g, mixA.z * c.g + mixB.x * c.b, mixB.y * c.b);
    vec2 p = destCoord();
    vec3 noise = vec3(filmHash(p, frame), filmHash(p, frame + 0.31), filmHash(p, frame + 0.67)) * 2.0 - 1.0;
    c = clamp(c + noise * grain / 255.0, 0.0, 1.0);
    return vec4(c * s.a, s.a);
}
""")!

struct Glow: Decodable {
    let radius: Double
    let amount: Double
    let lift: Double
    let saturation: Double
    let red: Double
    let blue: Double
}

struct ZoomBlur: Decodable {
    let scales: [Double]
    let x: Double
    let y: Double
}

let glowKernel = CIColorKernel(source: """
kernel vec4 soften(__sample sharp, __sample blurred, float amount, float lift, float saturation, float red, float blue) {
    vec3 c = mix(sharp.rgb, blurred.rgb, amount);
    c = clamp(c + lift * sharp.a, 0.0, sharp.a);
    float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
    c = clamp(mix(vec3(luma), c, saturation), 0.0, sharp.a);
    vec3 shadows = clamp((vec3(0.333333) - c) * 3.0, 0.0, 1.0);
    c += shadows * vec3(red, 0.0, blue) * sharp.a;
    return vec4(clamp(c, 0.0, sharp.a), sharp.a);
}
""")!

// Same RGB order as picture_filters. Round at the 8-bit intermediate filter boundaries.
/// A clip's crop: see-through outside the kept box (left, bottom, right, top in image pixels).
// ffmpeg's chromakey in BT.709 limited-range chroma plus its despill, exactly as the preview shader draws them.
let chromaKernel = CIColorKernel(source: """
kernel vec4 chromaKey(__sample s, vec2 key, float similarity, float softness, float spill, float kind) {
    vec3 c = s.a > 0.0 ? s.rgb / s.a : vec3(0.0);
    float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
    vec2 chroma = vec2((128.0 + 224.0 * (c.b - l) / 1.8556) / 255.0, (128.0 + 224.0 * (c.r - l) / 1.5748) / 255.0);
    float a = s.a * clamp((length(chroma - key) / 1.41421356 - similarity) / softness, 0.0, 1.0);
    if (kind < 1.5) c.g -= max(c.g - (c.r + c.b) * 0.5, 0.0) * spill;
    else c.b -= max(c.b - (c.r + c.g) * 0.5, 0.0) * spill;
    c = clamp(c, 0.0, 1.0);
    return vec4(c * a, a);
}
""")!

let cropKernel = CIColorKernel(source: """
kernel vec4 cropTo(__sample s, vec4 box) {
    vec2 at = destCoord();
    return (at.x >= box.x && at.x < box.z && at.y >= box.y && at.y < box.w) ? s : vec4(0.0);
}
""")!

let colourKernel = CIColorKernel(source: """
kernel vec4 grade(__sample s, vec3 tint, float power, float fade, float contrast, float saturation) {
    vec3 c = s.a > 0.0 ? s.rgb / s.a : vec3(0.0);
    c = floor(clamp(c * tint, 0.0, 1.0) * 255.0 + 0.5) / 255.0;
    c = floor(pow(c, vec3(power)) * 255.0) / 255.0;
    c = floor((c * (1.0 - fade) + fade) * 255.0) / 255.0;
    c = floor(clamp((c - 0.5) * contrast + 0.5, 0.0, 1.0) * 255.0) / 255.0;
    float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
    c = clamp(mix(vec3(luma), c, saturation), 0.0, 1.0);
    return vec4(c * s.a, s.a);
}
""")!

// As the export's lutrgb: each channel's 8-bit value through the curve, rounded back to 8 bits.
let wheelsKernel = CIColorKernel(source: """
kernel vec4 wheels(__sample s, vec3 lift, vec3 gamma, vec3 gain) {
    vec3 c = s.a > 0.0 ? s.rgb / s.a : vec3(0.0);
    c = floor(clamp(c, 0.0, 1.0) * 255.0 + 0.5) / 255.0;
    c = clamp(pow(max(c + lift * (1.0 - c), 0.0), 1.0 / gamma) * gain, 0.0, 1.0);
    c = floor(c * 255.0 + 0.5) / 255.0;
    return vec4(c * s.a, s.a);
}
""")!

// A Gaussian blur across only (the whip's, as ffmpeg's gblur with sigmaV 0), sigma in pixels.
let sidewaysKernel = CIKernel(source: """
kernel vec4 sideways(sampler src, float sigma) {
    vec2 d = destCoord();
    float step = max(1.0, sigma / 6.0);
    vec4 sum = vec4(0.0); float total = 0.0;
    for (float x = -3.0 * sigma; x <= 3.0 * sigma; x += step) {
        float w = exp(-(x * x) / (2.0 * sigma * sigma));
        sum += sample(src, samplerTransform(src, d + vec2(x, 0.0))) * w; total += w;
    }
    return sum / total;
}
""")!
// The finish's glow: only what is brighter than half, stretched (lutrgb clip((val-128)*2)).
let thresholdKernel = CIColorKernel(source: """
kernel vec4 bright(__sample s) { return vec4(clamp((s.rgb - 0.5) * 2.0, 0.0, 1.0), 1.0); }
""")!
// blend screen with all_opacity: the screened picture mixed back by the glow's amount.
let screenKernel = CIColorKernel(source: """
kernel vec4 screenBy(__sample base, __sample light, float amount) {
    vec3 screened = 1.0 - (1.0 - base.rgb) * (1.0 - light.rgb);
    return vec4(mix(base.rgb, screened, amount), base.a);
}
""")!
// The vignette (finish_service.vignette_mask, multiplied) and the grain (uniform noise on the brightness, new each frame).
let vignetteKernel = CIColorKernel(source: """
float finishHash(vec2 p, float n) { return fract(sin(dot(p, vec2(12.9898, 78.233)) + n * 37.719) * 43758.5453); }
kernel vec4 vignette(__sample s, vec2 size, float amount, float from, float to, float grain, float frame) {
    vec2 p = destCoord();
    float aspect = size.x / size.y;
    vec2 d = vec2((p.x / size.x - 0.5) * aspect, p.y / size.y - 0.5);
    float reach = length(d) / length(vec2(aspect * 0.5, 0.5));
    float t = clamp((reach - from) / (to - from), 0.0, 1.0);
    vec3 c = s.rgb * (1.0 - amount * t * t * (3.0 - 2.0 * t));
    c += (finishHash(p, frame) * 2.0 - 1.0) * grain / 255.0;
    return vec4(clamp(c, 0.0, 1.0), s.a);
}
""")!

struct SplitPanel: Decodable { let rect: [Double]; let move: [Double] }
struct ScreenParts: Decodable { let a: [Double]; let b: [Double] }  // Window [x, y, w, h] and move [dx, dy], top-left pixels (split_screen.py).
/// A title written in light (light_writing.plan): files of floats holding the pen's strokes and its sparks, and each
/// frame's [which table, seconds on its clock], or empty when the title is at rest.
struct LightTable: Decodable {
    let strokes: String
    let sparks: String
    let counts: [Int]
    let end: Double
    let after: Double
    let tall: Double
    let unit: Double
    let leaving: Bool
}
struct Light: Decodable {
    let tables: [LightTable]
    let frames: [[Double]]
}
/// A title of liquid gold, lightning or flowers (title_magic.plan): the shader file it shares with the preview, files of
/// floats holding its bits and the field over its letters, and each frame's [which table, seconds on its clock].
struct MagicTable: Decodable {
    let bits: String
    let count: Int
    let field: String
    let size: [Int]
    let set: [Double]
}
struct Magic: Decodable {
    let shader: String
    let tables: [MagicTable]
    let frames: [[Double]]
}
/// Shards of glass (shatter.plan): files of floats holding each shard's corners and every pose, and which are each frame's:
/// [first, how many, how far the cracks have run, the picture behind's size and light], or empty when nothing breaks.
struct Shatter: Decodable {
    let shards: String
    let poses: String
    let at: [Double]
    let title: Bool
    let frames: [[Double]]
}
/// A portal of sparks (gpu_transitions.plan): the file that says how it looks, how long it takes, which side it opens on
/// (-1, 0, 1), its light's colour and how many sparks. A dream wave is another such file, without sparks.
struct Portal: Decodable {
    let shader: String
    let seconds: Double
    let side: Double
    let color: [Double]
    let sparks: Int
}
struct Transition: Decodable {
    let shatter: Shatter?
    let portal: Portal?
    let slide: [Double]?  // Whip: xfade's progress each frame (1 shows the clip before); the old clip pushed out left.
    let zoom: [[Double]]?  // Cross zoom: each frame the old clip's size, the new one's, and the streaks (moving_transitions).
    let screen: [ScreenParts]?
    let split: [[SplitPanel]]?
    let split_shadow: Double?
    let kind: String?
    let frames: Int
    let weights: [[Double]]  // Per frame: the item before, this item, the fill colour.
    let blur: [Double]  // Per frame: Gaussian blur of the mix, in pixels (cross blur), or 0.
    let fill: [Double]  // RGB, 0...1.
    let ops: [[[Double]]]?  // Moving transitions laid from pieces, per frame (gpu_transitions.py, movedTransition).
    let shape: [Double]?  // Ripple: height share in pixels, waves, speed, half diagonal (gpu_transitions.plan).
}

/// The cinematic finish (finish_service.py), over everything before the first caption.
struct Finish: Decodable {
    let cube: [Float]?
    let cubeSize: Int
    let glow: Double
    let glowSmall: [Int]
    let glowSigma: Double
    let vignette: Double
    let vignetteFrom: Double
    let vignetteTo: Double
    let grain: Double  // 8-bit levels, ± (ffmpeg noise c0s / 2 on the luma).
    let bars: [Int]  // Side, top: pixels.
    let barColour: [Double]
}

struct ProjectLut: Decodable {
    let path: String
    let size: Int
    let amount: Double
}

struct Plan: Decodable {
    let measure: Bool?  // Only find each item's picture's box (measureAndExit), for gpu_title.surface; nothing is written.
    let projectLut: ProjectLut?
    let first: Int?  // The first frame drawn (a look at one moment); it is the clip's frame 0.
    let finish: Finish?
    let finishAt: Int?
    let width: Int
    let height: Int
    let fps: Int
    let frames: Int
    let bitrate: Int
    let output: String
    let items: [Item]  // Bottom to top.
}

struct Hdr: Decodable {
    let transfer: String  // "pq" (smpte2084) or "hlg" (arib-std-b67).
    let peak: Double  // tonemap's signal peak (ff_determine_signal_peak after zscale): MaxCLL or the mastering peak / 100, else 10.
}

/// The orientation that stands a track's frames upright, from its display matrix (ffmpeg's autorotate: transpose, flips).
func uprightOrientation(_ t: CGAffineTransform) -> CGImagePropertyOrientation {
    switch (t.a.rounded(), t.b.rounded(), t.c.rounded(), t.d.rounded()) {
    case (0, 1, -1, 0): return .right
    case (-1, 0, 0, -1): return .down
    case (0, -1, 1, 0): return .left
    case (-1, 0, 0, 1): return .upMirrored
    case (1, 0, 0, -1): return .downMirrored
    case (0, 1, 1, 0): return .leftMirrored
    case (0, -1, -1, 0): return .rightMirrored
    default: return .up
    }
}

/// A picture turned by an orientation, whole pixels only, its corner put back at the origin.
func upright(_ image: CIImage, _ orientation: CGImagePropertyOrientation) -> CIImage {
    guard orientation != .up else { return image }
    let turned = image.oriented(orientation)
    return turned.transformed(by: CGAffineTransform(translationX: -turned.extent.minX, y: -turned.extent.minY))
}

/// A clip's own turn, in adjust_filters' order: transpose=clock (90), hflip+vflip (180) or transpose=cclock (270),
/// then hflip, then vflip.
func turned(_ image: CIImage, _ turn: [Double]) -> CIImage {
    var shown = image
    switch Int(turn[0]) { case 90: shown = upright(shown, .right); case 180: shown = upright(shown, .down); case 270: shown = upright(shown, .left); default: break }
    if turn.count > 1, turn[1] > 0 { shown = upright(shown, .upMirrored) }
    if turn.count > 2, turn[2] > 0 { shown = upright(shown, .downMirrored) }
    return shown
}

// HDR_TO_BT709 (video_edit_service), as zimg and ffmpeg's tonemap compute it (measured against them): zscale to linear
// light with npl=100 (PQ: 10000 nits is 100; HLG: each channel to the power 1.2 for a 1000-nit display, so 1000 nits
// is 10), BT.2020 to BT.709 primaries, tonemap=hable:desat=0 (the brightest channel mapped, the colour scaled with it),
// then zimg's "bt709" transfer, which is BT.1886's inverse (a 1/2.4 power, nothing below 0). Range and matrix are the reader's.
let hdrKernel = CIColorKernel(source: """
float hable(float x) { return (x * (x * 0.15 + 0.05) + 0.004) / (x * (x * 0.15 + 0.5) + 0.06) - 0.02 / 0.3; }
float pq(float e) {
    float p = pow(max(e, 0.0), 1.0 / 78.84375);
    return pow(max(p - 0.8359375, 0.0) / (18.8515625 - 18.6875 * p), 1.0 / 0.1593017578125) * 100.0;
}
float hlg(float e) {
    e = max(e, 0.0);
    return e <= 0.5 ? e * e / 3.0 : (exp((e - 0.55991073) / 0.17883277) + 0.28466892) / 12.0;
}
kernel vec4 toneMap(__sample s, float transfer, float peak) {
    vec3 e = s.rgb;
    vec3 light;
    if (transfer < 0.5) {
        light = vec3(pq(e.r), pq(e.g), pq(e.b));
    } else {
        light = 10.0 * pow(vec3(hlg(e.r), hlg(e.g), hlg(e.b)), vec3(1.2));
    }
    vec3 c = vec3(dot(light, vec3(1.6604910, -0.5876411, -0.0728499)),
                  dot(light, vec3(-0.1245505, 1.1328999, -0.0083494)),
                  dot(light, vec3(-0.0181508, -0.1005789, 1.1187297)));
    float sig = max(max(c.r, c.g), max(c.b, 1e-6));
    c *= (hable(sig) / hable(peak)) / sig;
    return vec4(clamp(pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)), 0.0, 1.0), 1.0);
}
""")!

func toneMapped(_ image: CIImage, _ hdr: Hdr?) -> CIImage {
    guard let hdr = hdr else { return image }
    guard let mapped = hdrKernel.apply(extent: image.extent, arguments: [image, hdr.transfer == "hlg" ? 1.0 : 0.0, hdr.peak]) else { fail("GPU tone mapping failed") }
    return mapped
}

/// Frames of one video clip, read forward once from the clip's in point.
final class VideoSource {
    private let reader: AVAssetReader
    private let output: AVAssetReaderTrackOutput
    private var current: CIImage?
    private var waiting: CMSampleBuffer?
    private let orientation: CGImagePropertyOrientation  // Stood upright as ffmpeg's autorotate does (the track's display matrix).
    private let hdr: Hdr?

    init(path: String, from: Double, hdr: Hdr? = nil) throws {
        let asset = AVURLAsset(url: URL(fileURLWithPath: path))
        guard let track = asset.tracks(withMediaType: .video).first else {
            throw NSError(domain: "gpu_render", code: 2, userInfo: [NSLocalizedDescriptionKey: "No picture in \(path)"])
        }
        reader = try AVAssetReader(asset: asset)
        // Before the source starts (a transition's extra frames), its first frame is held.
        reader.timeRange = CMTimeRange(start: CMTime(seconds: max(0, from), preferredTimescale: 60000), duration: .positiveInfinity)
        orientation = uprightOrientation(track.preferredTransform)
        self.hdr = hdr
        // HDR is read as half floats, still in its own transfer and primaries (no colour matching), and mapped by hdrKernel.
        output = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: hdr == nil ? kCVPixelFormatType_32BGRA : kCVPixelFormatType_64RGBAHalf])
        output.alwaysCopiesSampleData = false
        reader.add(output)
        reader.startReading()
    }

    /// The frame showing at source second `t`: the latest one not after it (the first, before any; the last, after the end).
    func frame(at t: Double) -> CIImage? {
        while true {
            if waiting == nil {
                waiting = output.copyNextSampleBuffer()
                if waiting == nil { return current }
            }
            let shown = CMSampleBufferGetPresentationTimeStamp(waiting!).seconds
            if shown > t + 0.0005 && current != nil { return current }
            if let pixels = CMSampleBufferGetImageBuffer(waiting!) {
                current = toneMapped(upright(CIImage(cvPixelBuffer: pixels, options: [.colorSpace: NSNull()]), orientation), hdr)
            }
            waiting = nil
            if shown > t + 0.0005 { return current }
        }
    }
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

guard CommandLine.arguments.count == 2 else { fail("usage: gpu_render plan.json") }
let plan: Plan
do {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    plan = try decoder.decode(Plan.self, from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1])))
} catch { fail("Could not read the plan: \(error)") }

let W = plan.width, H = plan.height
let frameRect = CGRect(x: 0, y: 0, width: W, height: H)
guard let device = MTLCreateSystemDefaultDevice() else { fail("No GPU found.") }
// No colour management: pictures are combined on their stored values, as ffmpeg does, so the two match.
let context = CIContext(mtlDevice: device, options: [.workingColorSpace: NSNull(), .outputColorSpace: NSNull(), .cacheIntermediates: false])

// A project LUT is loaded once and applied below the brand and captions, ahead of the cinematic finish.
let projectCube: CIFilter? = {
    guard let lut = plan.projectLut else { return nil }
    guard (2...128).contains(lut.size),
          let data = try? Data(contentsOf: URL(fileURLWithPath: lut.path), options: .mappedIfSafe),
          data.count == lut.size * lut.size * lut.size * 16,
          let cube = CIFilter(name: "CIColorCube", parameters: ["inputCubeDimension": lut.size, "inputCubeData": data])
    else { fail("Could not load the project LUT on the GPU.") }
    return cube
}()

func projectFinish(_ frame: CIImage, _ f: Int) -> CIImage {
    var image = frame
    if let lut = plan.projectLut, let cube = projectCube {
        cube.setValue(frame, forKey: kCIInputImageKey)
        guard let graded = cube.outputImage else { fail("The GPU could not apply the project LUT.") }
        image = lut.amount == 1 ? graded : graded.applyingFilter("CIDissolveTransition", parameters: [
            kCIInputTargetImageKey: frame, kCIInputTimeKey: 1-lut.amount])
    }
    return plan.finish.map { finished(image, $0, f) } ?? image
}

let target = URL(fileURLWithPath: plan.output)
try? FileManager.default.removeItem(at: target)
let writer: AVAssetWriter
do { writer = try AVAssetWriter(outputURL: target, fileType: .mp4) } catch { fail("Could not start the file: \(error)") }
let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: W, AVVideoHeightKey: H,
    // No B-frames and a keyframe each second, like the ffmpeg export: the default reordering starved some frames.
    AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: plan.bitrate, AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
                                      AVVideoAllowFrameReorderingKey: false, AVVideoMaxKeyFrameIntervalKey: plan.fps],
    AVVideoColorPropertiesKey: [AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2, AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
                                AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2],
])
input.expectsMediaDataInRealTime = false
// The frames' own pool, not the adaptor's: AVFoundation can still be setting that one up on another thread when the first
// frame asks for it, and with the Mac busy that once crashed the engine (no message, a null read inside Core Video).
let frameAttributes: [String: Any] = [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA, kCVPixelBufferWidthKey as String: W, kCVPixelBufferHeightKey as String: H,
    kCVPixelBufferMetalCompatibilityKey as String: true, kCVPixelBufferIOSurfacePropertiesKey as String: [String: Any](),
]
var madePool: CVPixelBufferPool?
guard CVPixelBufferPoolCreate(nil, nil, frameAttributes as CFDictionary, &madePool) == kCVReturnSuccess, let framePool = madePool else { fail("Could not set up the frames.") }
let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: frameAttributes)
writer.add(input)
guard writer.startWriting() else { fail("Could not start encoding: \(String(describing: writer.error))") }
writer.startSession(atSourceTime: .zero)

let black = CIImage(color: CIColor(red: 0, green: 0, blue: 0)).cropped(to: frameRect)
var pictures: [String: CIImage] = [:]
var changingPictures: [Int: String] = [:]
var videos: [Int: VideoSource] = [:]
var masks: [Int: VideoSource] = [:]

/// Scales a picture's alpha (Core Image keeps colour premultiplied, so this scales every channel evenly).
/// A picture through an item's colour constants and colour wheels, as a clip's own colour is applied.
func graded(_ image: CIImage, _ item: Item) -> CIImage {
    var shown = image
    if let c = item.colour {
        shown = colourKernel.apply(extent: shown.extent, arguments: [shown, CIVector(x: c.tint[0], y: c.tint[1], z: c.tint[2]), c.power, c.fade, c.contrast, c.saturation])!
    }
    if let w = item.wheels {
        shown = wheelsKernel.apply(extent: shown.extent, arguments: [shown, CIVector(x: w.lift[0], y: w.lift[1], z: w.lift[2]), CIVector(x: w.gamma[0], y: w.gamma[1], z: w.gamma[2]), CIVector(x: w.gain[0], y: w.gain[1], z: w.gain[2])])!
    }
    if let g = item.glow {  // An adjustment layer's dreamy glow, over the whole frame (adjust_layer.grade_filters).
        let blurred = shown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: g.radius]).cropped(to: shown.extent)
        shown = glowKernel.apply(extent: shown.extent, arguments: [shown, blurred, g.amount, g.lift, g.saturation, g.red, g.blue])!
    }
    return shown
}

/// The source second frame `k` of a video item shows: its ramp's own time, or a steady speed from its in point.
func sourceTime(_ item: Item, _ k: Int) -> Double {
    if let times = item.times, !times.isEmpty { return times[min(max(0, k), times.count - 1)] }
    return item.sourceIn + Double(k) / Double(plan.fps) * item.speed
}

func weighted(_ image: CIImage, _ amount: Double) -> CIImage {
    amount >= 0.999 ? image : image.applyingFilter("CIColorMatrix", parameters: ["inputAVector": CIVector(x: 0, y: 0, z: 0, w: CGFloat(amount))])
}

/// A frame scaled about its middle, cut to the frame (ffmpeg's scale then centred crop).
func zoomed(_ image: CIImage, _ size: Double) -> CIImage {
    let cx = Double(W) / 2, cy = Double(H) / 2
    return image.transformed(by: CGAffineTransform(translationX: cx, y: cy).scaledBy(x: size, y: size).translatedBy(x: -cx, y: -cy)).cropped(to: frameRect)
}

/// The cross zoom's streaks: the average of five sizes along lines from the middle (moving_transitions.cross_zoom).
func streaked(_ image: CIImage, _ size: Double, _ streaks: Double) -> CIImage {
    var sum = CIImage.empty().cropped(to: frameRect)
    for t in 0..<5 {
        let tap = weighted(zoomed(image, size * (1 + streaks * Double(t) / 4)), 0.2)
        sum = tap.applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: sum])
    }
    return sum.cropped(to: frameRect)
}

/// The cinematic finish at frame `f` (finish_service.finish_filters, in the same order).
func finished(_ frame: CIImage, _ fin: Finish, _ f: Int) -> CIImage {
    var out = frame.cropped(to: frameRect)
    if let cube = fin.cube {
        let data = cube.withUnsafeBufferPointer { Data(buffer: $0) }
        out = out.applyingFilter("CIColorCube", parameters: ["inputCubeDimension": fin.cubeSize, "inputCubeData": data]).cropped(to: frameRect)
    }
    if fin.glow > 0 {
        let sw = Double(fin.glowSmall[0]), sh = Double(fin.glowSmall[1])
        let small = out.transformed(by: CGAffineTransform(scaleX: sw / Double(W), y: sh / Double(H)))
        let light = thresholdKernel.apply(extent: small.extent, arguments: [small])!
            .clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: fin.glowSigma]).cropped(to: small.extent)
            .transformed(by: CGAffineTransform(scaleX: Double(W) / sw, y: Double(H) / sh)).cropped(to: frameRect)
        out = screenKernel.apply(extent: frameRect, arguments: [out, light, fin.glow])!
    }
    if fin.vignette > 0 || fin.grain > 0 {
        out = vignetteKernel.apply(extent: frameRect, arguments: [out, CIVector(x: CGFloat(W), y: CGFloat(H)), fin.vignette, fin.vignetteFrom, fin.vignetteTo, fin.grain, Double(f % 997)])!
    }
    let colour = CIColor(red: CGFloat(fin.barColour[0]), green: CGFloat(fin.barColour[1]), blue: CGFloat(fin.barColour[2]))
    if fin.bars[1] > 0 {
        let bar = CGFloat(fin.bars[1])
        for rect in [CGRect(x: 0, y: 0, width: CGFloat(W), height: bar), CGRect(x: 0, y: CGFloat(H) - bar, width: CGFloat(W), height: bar)] {
            out = CIImage(color: colour).cropped(to: rect).composited(over: out)
        }
    }
    if fin.bars[0] > 0 {
        let bar = CGFloat(fin.bars[0])
        for rect in [CGRect(x: 0, y: 0, width: bar, height: CGFloat(H)), CGRect(x: CGFloat(W) - bar, y: 0, width: bar, height: CGFloat(H))] {
            out = CIImage(color: colour).cropped(to: rect).composited(over: out)
        }
    }
    return out.cropped(to: frameRect)
}

/// Item `index` at its own frame `k`, placed on the frame: fitted inside it, sized, centred where the plan says (Core
/// Image counts y from the bottom), and as see-through as the plan says. Nil when it shows nothing.
struct TitleSurface: Decodable {
    struct State: Decodable {
        let corners: [[[Double]]]
        let alpha, blur, sweep: Double
        let reveal: [Double]
        let glint: Double?  // The sparkle's pulse this frame (title_glint.glint_face); 0 or missing when the title has none.
        let letters: [[Double]]?  // Each letter's [dx, dy (pixels, y down), scale, opacity] (animation.letter_looks); missing at rest.
        let trick: [Double]?  // [split px, trick, reveal, soft, rise, line, streak px] (title3d_render.picture_tricks); missing when none.
        let fly: [Double]?  // A fly-reveal's [opened, title] (fly_reveal.state_at); missing outside it.
    }
    let letters, bounds, colour, shades: [Double]
    let lineColour: [Double]?
    let labels: String?  // The letter map (title_letters.letters_for): a grey PNG, each pixel its letter's number (0: none).
    let boxes: [[Double]]?  // Each letter's box, x0, y0, x1, y1 (pixels, y down, exclusive).
    let material: Int
    let bevel, shine: Double
    let states: [State]
}

// Source coordinates stay attached to the glyphs while the finished surface is projected.
let titleFaceKernel = CIKernel(source: """
float maskAt(sampler s, vec2 p) { return sample(s, samplerTransform(s,p)).a; }
kernel vec4 titleFace(sampler s, vec4 box, vec4 mat, vec2 anim, vec4 side, vec4 glint) {
    vec2 p=destCoord();
    vec2 uv=vec2((p.x-box.x)/box.z,(box.y-p.y)/box.w);
    vec4 c=sample(s,samplerTransform(s,p));
    float a=c.a;
    if(side.w>=0. && side.w<2.) c=vec4(side.rgb*a,a);
    else if(mat.x>0.) {
        float r=max(1.,box.w*.025*mat.y);
        vec2 dx=vec2(r,0.), dy=vec2(0.,r);
        float edge=clamp(a-.25*(maskAt(s,p+dx)+maskAt(s,p-dx)+maskAt(s,p+dy)+maskAt(s,p-dy)),0.,1.)*mat.y;
        vec3 lo=vec3(.32,.12,.025), hi=vec3(1.,.83,.36);
        if(mat.x==2.) { lo=vec3(.12,.18,.27);hi=vec3(.91,.97,1.); }
        if(mat.x==3.) { lo=vec3(.27,.25,.23);hi=vec3(.68,.65,.59); }
        if(mat.x==4.) { lo=vec3(.12,.5,.65);hi=vec3(.35,.95,1.); }
        if(mat.x==5.) { lo=vec3(.38,.65,.76);hi=vec3(.87,.98,1.); }
        float band=.5+.5*cos((uv.y*2.6-.35)*3.14159265);
        float d=(uv.y-.3)/.055, m=(uv.x+(uv.y-.5)*.35-mat.w)/.045;
        float shine=exp(-d*d)*mat.z*.55+(mat.w > -1. ? exp(-m*m)*.8 : 0.);
        c.rgb=min(vec3(a),a*(mix(lo,hi,band)+shine)+edge*.8);
        if(mat.x==5.) { c.a=a*.38+edge*.6;c.rgb=min(vec3(c.a),c.rgb*.38+edge*.6); }
        if(mat.x==3. || mat.x==4.) {
            r=max(1.,box.w*.045);dx=vec2(r,0.);dy=vec2(0.,r);
            float halo=maskAt(s,p-dx+dy)+maskAt(s,p+dy)+maskAt(s,p+dx+dy);
            if(mat.x==4.) halo=(halo+maskAt(s,p-dx)+maskAt(s,p+dx)+maskAt(s,p-dy)+maskAt(s,p-dx-dy)+maskAt(s,p+dx-dy))*.55/8.;
            else halo=halo*.1;
            c+=vec4(mat.x==4. ? vec3(.12,.7,1.) : vec3(0.),1.)*halo*(1.-a);
        }
    }
    if(glint.w>0. && side.w<0.) {
        // The title's glint: three soft lobes at a fixed spot on the letters, pulsing; drawn over the front face only.
        vec2 d=vec2((p.x-glint.x)/glint.z,(glint.y-p.y)/glint.z);
        float spark=clamp((exp(-pow(d.x/.22,2.)-pow(d.y/.012,2.))+exp(-pow(d.x/.012,2.)-pow(d.y/.16,2.))+.4*exp(-pow(d.x/.07,2.)-pow(d.y/.07,2.)))*glint.w,0.,1.);
        c.rgb=mix(c.rgb,vec3(1.,.92,.68),spark);
        c.a=spark+c.a*(1.-spark);
    }
    if(anim.x>0.) {
        float wave=.06*sin(uv.y*17.+3.*sin(uv.x*9.))+.035*sin(uv.x*43.+uv.y*29.);
        float field=uv.x+wave;
        if(anim.x==2.) field=1.-uv.y+.12*sin(uv.x*19.+anim.y*4.)+.06*sin(uv.y*16.+uv.x*12.);
        float softness=anim.x==2. ? .19 : .035;
        float d=anim.y*1.65-.32-field;
        float show=smoothstep(-softness,softness,d);
        if(anim.x==3. && side.w<0.) c.rgb=mix(c.rgb,c.a*vec3(1.,.33,.035),1.-smoothstep(0.,.10,abs(d)));
        c*=show;
    }
    return c;
}
""")

// title3d_render.moving_letters: the picture with no letter's pixels, and one letter's pixels faded (label == n).
let noLetterKernel = CIColorKernel(source: """
kernel vec4 noLetter(__sample s, __sample labels) { return floor(labels.r*255.+.5) < .5 ? s : vec4(0.); }
""")!
let oneLetterKernel = CIColorKernel(source: """
kernel vec4 oneLetter(__sample s, __sample labels, float n, float opacity) { return abs(floor(labels.r*255.+.5)-n) < .5 ? s*opacity : vec4(0.); }
""")!
// The sides in the depth colour, after the tricks: the shape's cover × colour × shade (premultiplied).
let sideKernel = CIColorKernel(source: "kernel vec4 sideColour(__sample s, vec3 tint) { return vec4(tint*s.a, s.a); }")!
// picture_tricks' sideways streak: STREAK_TAPS (8) samples either side, out to three widths, bell weighted.
let streakKernel = CIKernel(source: """
kernel vec4 streak(sampler s, float sigma) {
    vec2 p=destCoord(); vec4 sum=vec4(0.); float total=0.;
    for(int k=-8;k<=8;k++) {
        float x=float(k)*3./8.; float w=exp(-.5*x*x);
        sum+=w*sample(s,samplerTransform(s,p+vec2(x*sigma,0.)));
        total+=w;
    }
    return sum/total;
}
""")!
// picture_tricks' copies (1 chromatic, 2 prism, 3 echo) and wipes (reveal, soft edge, rise, line). box: the letters'
// x0, y0 (down), width, height; copy: split pixels, trick, frame height, split share. y is turned to the picture's
// (down) for the wipes; a copy moved by (dx, dy) down is sampled at (x − dx, y + dy) here.
let trickKernel = CIKernel(source: """
vec4 at(sampler s, vec2 p) { return sample(s,samplerTransform(s,p)); }
kernel vec4 tricks(sampler s, vec4 box, vec4 copy, vec4 wipe, vec3 lineColour) {
    vec2 p=destCoord();
    vec4 c=at(s,p), o=c;
    float d=copy.x;
    if(copy.y==1.) {
        vec4 red=at(s,p+vec2(d,0.)), blue=at(s,p-vec2(d,0.));
        o=vec4(red.r,c.g,blue.b,max(max(red.a,c.a),blue.a));
    } else if(copy.y==2.) {
        float w=.7*min(1.,copy.w/.05);
        for(int i=0;i<4;i++) {
            float k=i==0 ? -2. : i==1 ? -1. : i==2 ? 1. : 2.;
            vec3 tint=i==0 ? vec3(1.,.25,.25) : i==1 ? vec3(1.,.85,.2) : i==2 ? vec3(.2,.9,1.) : vec3(.6,.3,1.);
            vec4 moved=at(s,p+vec2(-k*d*.94,k*d*.34));
            o.rgb+=w*moved.rgb*tint; o.a+=w*moved.a;
        }
        o.a=clamp(o.a,0.,1.); o.rgb=min(o.rgb,vec3(o.a));
    } else if(copy.y==3.) {
        vec4 behind=vec4(0.);
        for(int k=4;k>=1;k--) {
            vec4 moved=at(s,p+vec2(0.,float(k)*d/4.))*pow(.5,float(k));
            behind=moved+behind*(1.-moved.a);
        }
        o=c+behind*(1.-c.a);
    }
    float x=p.x, y=copy.z-p.y;
    vec2 lo=box.xy, size=box.zw;
    if(wipe.x<1.) {
        float soft=max(wipe.y,.01), edge=wipe.x*(1.+soft);
        o*=1.-smoothstep(edge-soft,edge,(x-lo.x)/size.x);
    }
    if(wipe.z<1.) {
        float edge=wipe.z*1.02;
        o*=1.-smoothstep(edge-.02,edge,1.-(y-lo.y)/size.y);
    }
    if(wipe.w>=0.) {
        float thick=max(2.,.05*size.y), bottom=lo.y+size.y;
        float across=clamp(wipe.w/2.*size.x-abs(x-(lo.x+size.x/2.))+.5,0.,1.);
        float down=clamp(min(y-(bottom-thick),bottom-y)+.5,0.,1.);
        float a=across*down;
        o=vec4(lineColour.rgb*a,a)+o*(1.-a);
    }
    return o;
}
""")!
// fly_reveal.overlay: the title faded to `title` over a black matte outside the letters' window until it opens.
let flyKernel = CIColorKernel(source: """
kernel vec4 flyMatte(__sample face, __sample window, float opened, float title) {
    float a=face.a*title, black=(1.-window.a)*(1.-opened);
    return vec4(face.rgb*title, a+black*(1.-a));
}
""")!
var letterMaps: [String: CIImage] = [:]

/// title3d_render.moving_letters on one face (a picture the size of `area`): each letter moved, sized about its
/// middle and faded, laid in reading order over the pixels of no letter. cv2's warp maps pixel centres; so does this.
func movedLetters(_ face: CIImage, _ surface: TitleSurface, _ looks: [[Double]], _ area: CGRect) -> CIImage {
    guard let path = surface.labels, let boxes = surface.boxes else { return face }
    if letterMaps[path] == nil {
        guard let map = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.colorSpace: NSNull()]) else { fail("Could not read \(path)") }
        letterMaps[path] = map
    }
    let labels = letterMaps[path]!, h = Double(H)
    var out = noLetterKernel.apply(extent: area, arguments: [face, labels])!.insertingIntermediate(cache: false)
    for (n, box) in boxes.enumerated() where n < looks.count {
        let look = looks[n]
        if look[3] <= 0 || box[2] <= box[0] { continue }
        let rect = CGRect(x: box[0] - 1, y: h - box[3] - 1, width: box[2] - box[0] + 2, height: box[3] - box[1] + 2).intersection(area)
        if rect.isEmpty { continue }
        // Made on the pixel grid first: the map must be read at pixel centres, not between them by the warp's sampling.
        let mine = oneLetterKernel.apply(extent: rect, arguments: [face, labels, Double(n + 1), look[3]])!.insertingIntermediate(cache: false)
        let cx = (box[0] + box[2]) / 2 + 0.5, cy = h - ((box[1] + box[3]) / 2 + 0.5), s = look[2]
        let moved = mine.transformed(by: CGAffineTransform(a: s, b: 0, c: 0, d: s, tx: cx - s * cx + look[0], ty: cy - s * cy - look[1]))
        out = moved.composited(over: out)
    }
    return out.cropped(to: area).insertingIntermediate(cache: false)
}

/// title3d_render.picture_tricks on one face: the streak, then the copies and wipes.
func tricked(_ face: CIImage, _ surface: TitleSurface, _ t: [Double], _ area: CGRect) -> CIImage {
    var out = face
    if t[6] > 0 {
        let reach = CGFloat(3 * t[6] + 2)
        out = streakKernel.apply(extent: area, roiCallback: { _, rect in rect.insetBy(dx: -reach, dy: 0) }, arguments: [out, t[6]])!
    }
    let l = surface.letters, reach = CGFloat(2.2 * t[0] + 2), rgb = surface.lineColour ?? [1, 1, 1]
    let lh = max(1, l[3] - l[1])
    return trickKernel.apply(extent: area, roiCallback: { _, rect in rect.insetBy(dx: -reach, dy: -reach) },
                             arguments: [out, CIVector(x: l[0], y: l[1], z: max(1, l[2] - l[0]), w: lh), CIVector(x: t[0], y: t[1], z: Double(H), w: t[0] / lh),
                                         CIVector(x: t[2], y: t[3], z: t[4], w: t[5]), CIVector(x: rgb[0], y: rgb[1], z: rgb[2])])!.cropped(to: area)
}

func drawTitle(_ image: CIImage, _ surface: TitleSurface, _ k: Int) -> CIImage {
    let state = surface.states[k], b = surface.bounds, l = surface.letters
    let h = Double(plan.height)
    let bounds = CGRect(x: b[0], y: h-b[3], width: b[2]-b[0], height: b[3]-b[1])
    // frame_at's crop: only the bounds' whole pixels of the picture, clear around them.
    let area = CGRect(x: b[0].rounded(), y: h - b[3].rounded(), width: b[2].rounded() - b[0].rounded(), height: b[3].rounded() - b[1].rounded())
    let source = image.cropped(to: area)
    let letters = CIVector(x: l[0], y: h-l[1], z: max(1,l[2]-l[0]), w: max(1,l[3]-l[1]))
    let material = CIVector(x: Double(surface.material), y: surface.bevel, z: surface.shine, w: state.sweep)
    let reveal = CIVector(x: state.reveal[0], y: state.reveal[1])
    let none = CIVector(x: 0, y: 0, z: 0, w: 0)
    let glintCentre = CIVector(x: l[2] - 0.12 * max(1, l[3] - l[1]), y: h - (l[1] + 0.2 * max(1, l[3] - l[1])), z: max(1, l[3] - l[1]), w: state.glint ?? 0)
    let roi: CIKernelROICallback = { _, rect in rect.insetBy(dx: -ceil(letters.w * 0.05)-2, dy: -ceil(letters.w * 0.05)-2) }
    guard var front = titleFaceKernel?.apply(extent: bounds, roiCallback: roi, arguments: [source, letters, material, reveal, CIVector(x: 0, y: 0, z: 0, w: -1), glintCentre]) else { fail("GPU title shader failed") }
    // The plain picture (with its reveal) gives the sides and a fly-reveal's window.
    var plain: CIImage? = nil
    if state.corners.count > 1 || state.fly != nil {
        plain = titleFaceKernel?.apply(extent: bounds, roiCallback: roi, arguments: [source, letters, none, reveal, CIVector(x: 0, y: 0, z: 0, w: 2), none])
    }
    if let looks = state.letters {
        front = movedLetters(front, surface, looks, area)
        plain = plain.map { movedLetters($0, surface, looks, area) }
    }
    if let t = state.trick {
        front = tricked(front, surface, t, area)
        plain = plain.map { tricked($0, surface, t, area) }
    }
    // CIPerspectiveTransform maps the input's extent to the corners: keep it the bounds.
    let clear = CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: bounds)
    front = front.composited(over: clear).cropped(to: bounds)
    plain = plain.map { $0.composited(over: clear).cropped(to: bounds) }
    func warped(_ face: CIImage, _ corners: [[Double]]) -> CIImage {
        let pts = corners.map { CIVector(x: $0[0], y: h-$0[1]) }
        return face.applyingFilter("CIPerspectiveTransform", parameters: ["inputTopLeft": pts[0], "inputTopRight": pts[1], "inputBottomRight": pts[2], "inputBottomLeft": pts[3]])
    }
    var result = CIImage.empty()
    for (i, corners) in state.corners.enumerated() {
        let face: CIImage
        if i == state.corners.count - 1 {
            face = front
        } else {
            let side = surface.shades[i], rgb = surface.colour
            face = sideKernel.apply(extent: bounds, arguments: [plain!, CIVector(x: rgb[0]*side, y: rgb[1]*side, z: rgb[2]*side)])!
        }
        result = weighted(warped(face, corners), state.alpha).composited(over: result)
    }
    if state.blur > 0 { result = result.applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: state.blur]) }
    if let fly = state.fly, let window = plain, let corners = state.corners.last {
        var seen = weighted(warped(window, corners), state.alpha)
        if state.blur > 0 { seen = seen.applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: state.blur]) }
        result = flyKernel.apply(extent: frameRect, arguments: [result, seen, fly[0], fly[1]])!
    }
    return result.cropped(to: frameRect)
}

let penKernel = CIColorKernel(source: """
kernel vec4 writeOn(__sample s, vec2 size, float phase) {
    vec2 uv=destCoord()/size;
    float edge=phase*1.12+.03*sin(uv.y*17.+phase*9.);
    float reveal=1.-smoothstep(edge-.10,edge,uv.x);
    float d=(uv.x-edge+.05)/.04;
    return vec4(min(vec3(s.a),s.rgb+exp(-d*d)*vec3(1.,.82,.38)*.9*s.a*s.a),s.a)*reveal;
}
""")

// particle_frames.particle_frame on the GPU: each cell of a 150 x 90 grid flies in from its own random offset (nearest
// sample, clear outside), tinted magic colours on the way, and fades in at its own moment.
let particleKernel = CIKernel(source: """
float pHash(vec2 p) { return fract(sin(p.x*127.1+p.y*311.7)*43758.5453123); }
kernel vec4 particles(sampler s, vec2 size, float progress, float mode) {
    vec2 uv=destCoord()/size;
    vec2 cell=floor(uv*vec2(150.,90.));
    float rx=pHash(cell+13.), ry=pHash(cell.yx+71.), hue=pHash(cell+109.);
    float travel=pow(1.-progress,1.7)*(mode==2. ? .20 : .34);
    vec2 su=uv+(vec2(rx,ry)-.5)*travel;
    vec2 px=floor(su*size);
    if (px.x<0. || px.y<0. || px.x>=size.x || px.y>=size.y) return vec4(0.);
    vec4 c=sample(s,samplerTransform(s,px+.5));
    vec3 tint=hue<.33 ? vec3(.35,.85,1.) : hue<.66 ? vec3(.85,.35,1.) : vec3(1.,.68,.18);
    float a=smoothstep(hue*.72,min(1.,hue*.72+.24),progress);
    return clamp(vec4(c.rgb*(tint*(1.-progress)+progress)*a,c.a*a),0.,1.);
}
""")

// particle_frames.dust_frame on the GPU, and dusted in playback.ts: the letters blown away as gold dust, or gathering out
// of it. Ten winds are followed back from each pixel to the letter it came from; each grain belongs to one of them.
let dustKernel = CIKernel(source: """
float dustHash(vec2 p) { vec2 k = fract(p*.1031); float d = k.x*(k.y+33.33)+k.y*(k.x+33.33)+k.x*(k.x+33.33); return fract((k.x+k.y+2.*d)*(k.x+d)); }
kernel vec4 dusted(sampler s, vec2 size, float progress) {
    vec2 uv = destCoord()/size, R = size*1920./max(size.x,size.y);
    vec2 P = uv * R;
    vec4 total = vec4(0.);
    float gone = 1. - progress;
    for (int i = 0; i < 10; i++) {
        float f = float(i), a = fract(f*.618+.17), b = fract(f*.414+.53), age = 0.;
        vec2 q = P;
        for (int n = 0; n < 4; n++) {
            float order = .62*(1.-smoothstep(.08,.92,q.x/R.x)) + .38*(.5+.25*sin(q.x*.031+q.y*.047+1.7)+.25*sin(q.x*.071-q.y*.039+b*6.28));
            age = clamp((gone-order*.55)/.45, 0., 1.);
            float reach = (.35+1.1*a*a+.2*b)*260.*pow(age,1.5);
            q = P - reach*vec2(1.,.28+.5*b) - age*(vec2(sin(q.y*.024+f*2.4+age*2.),cos(q.x*.021+f*1.7))*38. + vec2(sin(q.y*.11+f*4.1),cos(q.x*.093+f*3.3))*12.);
        }
        vec2 cell = floor(q/2.6);
        if (floor(dustHash(cell+7.)*10.) == f && q.x >= 0. && q.y >= 0. && q.x < R.x && q.y < R.y) {
            vec4 c = sample(s,samplerTransform(s,floor(q/R*size)+.5));
            float own = dustHash(cell+vec2(31.,53.)), size = 2.6*mix(.80,.30+.35*own,smoothstep(0.,.45,age));
            float cover = age <= 0. ? 1. : (1.-smoothstep(size-.5,size+.5,length(q-(cell+.5)*2.6)))*(1.-smoothstep(.45+.45*own,1.,age));
            vec3 lit = min(vec3(c.a), mix(c.rgb, vec3(1.,.80,.46)*(.75+.5*own)*c.a, .55*smoothstep(0.,.4,age)));
            total += vec4(lit, c.a)*cover*(1.-total.a);
        }
    }
    return total;
}
""")

func musicBars(_ bars: MusicBars, _ k: Int) -> CIImage {
    let b = bars.bounds
    let area = CGRect(x: b[0], y: b[1], width: b[2], height: b[3])
    func rounded(_ rect: CGRect, _ radius: Double, _ colour: CIColor) -> CIImage {
        CIFilter(name: "CIRoundedRectangleGenerator", parameters: ["inputExtent": CIVector(cgRect: rect),
            "inputRadius": radius, "inputColor": colour])!.outputImage!.cropped(to: rect)
    }
    let rgb = bars.rgb
    let main = CIColor(red: rgb[0], green: rgb[1], blue: rgb[2])
    var accent = bars.style == "bold-colour" ? CIColor(red: 105/255, green: 170/255, blue: 235/255) : CIColor(red: 245/255, green: 193/255, blue: 27/255)
    if accent == main { accent = .white }
    let share = Double(k) / Double(plan.fps) / bars.length
    let row = bars.levels[min(bars.levels.count-1,Int((share*Double(bars.levels.count-1)+1e-9).rounded(.down)))]
    let peak = row.max().flatMap { $0 > 0 ? row.firstIndex(of: $0) : nil }
    let w = max(1,(area.width-2*bars.pad-bars.gap*Double(row.count-1))/Double(row.count))
    let h = area.height-2*bars.pad
    var ink = CIImage.empty()
    if let wave = bars.wave {
        ink = musicWave(wave, row, peak, main, accent)
    } else {
    for (index, amplitude) in row.enumerated() {
        let height = max(bars.mode == "mirror" ? 2 : 1, h*amplitude)
        let y = bars.mode == "mirror" ? area.midY-height/2 : area.minY+bars.pad
        var rect = CGRect(x: area.minX+bars.pad+Double(index)*(w+bars.gap), y: y, width: w, height: height)
        var radius = min(w/4,height/2)
        if let laid = bars.laid {
            // _draw's own rounding at twice the size: Pillow fills its box's last row and column too.
            let tall = max(2, amplitude * laid.inner), half = max(2, amplitude * laid.inner / 2)
            let (top, bottom) = bars.mode == "mirror" ? ((laid.mid - half).rounded(), (laid.mid + half).rounded()) : ((laid.floor - tall).rounded(), laid.floor.rounded())
            let left = laid.x[index].rounded(), right = (laid.x[index] + laid.width).rounded()
            rect = CGRect(x: left / 2, y: Double(H) - (bottom + 1) / 2, width: (right + 1 - left) / 2, height: (bottom + 1 - top) / 2)
            radius = min(laid.radius / 2, rect.height / 2, rect.width / 2)
        }
        ink = rounded(rect, radius, index == peak ? accent : main).composited(over: ink)
    }
    }
    if bars.style == "clean" {
        // chart_graphics.shadowed, as the sprite graphics lay it: black, as opaque as the tighter or softer blur.
        ink = ink.composited(over: CIImage(color: .clear).cropped(to: frameRect)).cropped(to: frameRect)
        let grown = ink.applyingFilter("CIMorphologyMaximum", parameters: [kCIInputRadiusKey: 1])
        let tight = grown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: max(1, Double(H) * 0.0018)]).cropped(to: frameRect)
        let soft = ink.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: max(2, Double(H) * 0.006)]).cropped(to: frameRect)
        ink = ink.composited(over: shadeKernel.apply(extent: frameRect, arguments: [tight, soft])!)
    } else if ["documentary", "dark-band", "bold-colour"].contains(bars.style) {
        let c = bars.style == "bold-colour" ? [30.0,36,58,238] : bars.style == "dark-band" ? [12.0,15,21,235] : [28.0,27,24,238]
        let panel = rounded(area,max(2.5,area.height/24),CIColor(red:c[0]/255,green:c[1]/255,blue:c[2]/255,alpha:c[3]/255))
        ink = ink.composited(over: panel)
    }
    return ink.composited(over: CIImage(color: .clear).cropped(to: frameRect)).cropped(to: frameRect)
}

/// The visualizer's wave as visualizer_graphics._draw lays it, in its order: each dot, then the line into it from a
/// gap left of it at the previous level, the loudest one (and its line) in the accent. Edges are a pixel's soft
/// coverage, as the CPU picture's twice-size drawing halved gives.
func musicWave(_ wave: MusicWave, _ row: [Double], _ peak: Int?, _ main: CIColor, _ accent: CIColor) -> CIImage {
    let height = Double(H)
    let y = { (level: Double) -> Double in height - (wave.mid - (level - 0.5) * 2 * wave.span) }
    var ink = CIImage.empty()
    for (index, level) in row.enumerated() {
        let colour = index == peak ? accent : main
        let centre = CIVector(x: wave.x[index], y: y(level))
        let dot = CIFilter(name: "CIRadialGradient", parameters: ["inputCenter": centre, "inputRadius0": max(0, wave.radius - 0.5),
            "inputRadius1": wave.radius + 0.5, "inputColor0": colour, "inputColor1": CIColor(red: 0, green: 0, blue: 0, alpha: 0)])!.outputImage!
        ink = dot.cropped(to: CGRect(x: centre.x - wave.radius - 1, y: centre.y - wave.radius - 1, width: 2 * wave.radius + 2, height: 2 * wave.radius + 2)).composited(over: ink)
        if index > 0 {
            let start = CGPoint(x: wave.from[index], y: y(row[index - 1])), end = CGPoint(x: centre.x, y: centre.y)
            let length = hypot(end.x - start.x, end.y - start.y)
            // A bar of the line's width along +x, turned and moved onto the segment; its edges sample soft.
            let bar = CIImage(color: colour).cropped(to: CGRect(x: 0, y: -wave.width / 2, width: length, height: wave.width))
            let turned = bar.transformed(by: CGAffineTransform(translationX: start.x, y: start.y).rotated(by: atan2(end.y - start.y, end.x - start.x)))
            ink = turned.composited(over: ink)
        }
    }
    return ink
}

var spriteSheets: [Int: [CIImage]] = [:]
var spriteBoards: [Int: (chalk: CIImage?, board: CIImage)] = [:]

// A sprite cut as sprite_parts._clipped cuts it, in frame pixels (y down, pixel centres): mode 2 written on up to
// v.x with a soft edge v.y wide (board_graphics.write_mask, sampled as the CPU's twice-size columns average); mode 3
// only what lies within v.w degrees clockwise of v.z about (v.x, v.y), as Pillow's pieslice measures angles.
let spriteCutKernel = CIKernel(source: """
kernel vec4 spriteCut(sampler image, float mode, vec4 v, float height) {
    vec2 d = destCoord();
    vec4 p = sample(image, samplerCoord(image));
    if (mode < 2.5) { return p * clamp((v.x + 0.25 - d.x) / max(0.5, v.y), 0.0, 1.0); }
    float a = degrees(atan(height - d.y - v.y, d.x - v.x));
    return mod(a - v.z, 360.0) <= v.w ? p : vec4(0.0);
}
""")!

// The chalk's grain: the ink (premultiplied) times a fixed grey picture, as board_graphics.lay multiplies its alpha.
let chalkKernel = CIColorKernel(source: """
kernel vec4 chalk(__sample ink, __sample grain) { return ink * grain.r; }
""")!

/// One state of a sprite diagram: its sprites laid bottom to top on a clear frame, each at its strength and offset.
/// Pillow's GaussianBlur (three box blurs, edges extended), so a very soft light fades out at the frame's edges as
/// the CPU picture does; CIGaussianBlur differs there. CIBoxBlur's radius is the box's whole width.
func boxGaussian(_ image: CIImage, _ radius: Double) -> CIImage {
    let s2 = radius * radius / 3, wide = (12 * s2 + 1).squareRoot(), l = ((wide - 1) / 2).rounded(.down)
    let box = l + (2 * l + 1) * (l * (l + 1) - 3 * s2) / (6 * (s2 - (l + 1) * (l + 1)))
    var blurred = image
    for _ in 0..<3 {
        blurred = blurred.clampedToExtent().applyingFilter("CIBoxBlur", parameters: [kCIInputRadiusKey: box * 2 + 1]).cropped(to: frameRect)
    }
    return blurred
}

// ffmpeg's ass filter (ff_blend_mask, alpha=1), step for step in its 8-bit integers: every channel, alpha too, moves
// towards the colour by mask × alpha, with its 32-bit unsigned wrap. The values held here are straight (not
// premultiplied) as in ffmpeg's frame; assPicture premultiplies at the end.
// v = d·0x1010101 + a·(colour − d), a = mask·K; out = (v mod 2³²) >> 24. v reaches 2³² (255·0x1010101 over white),
// past fp32's exact integers, so it is summed in 12-bit limbs, every step an exact integer:
// d·0x1010101 = d·2²⁴ + 4096·16d + 257d, a = 4096·ah + al (K = 4096·kHigh + kLow), and
// out = (d + ⌊M / 4096⌋) mod 256 with L = 257d + al·q, M = 16d + ah·q + ⌊L / 4096⌋, q = colour − d.
let assKernel = CIColorKernel(source: """
kernel vec4 assBlend(__sample dst, __sample mask, vec4 colour, float kHigh, float kLow) {
    float m = floor(mask.r * 255.0 + 0.5);
    float lowRaw = m * kLow;
    float ah = m * kHigh + floor(lowRaw / 4096.0);
    float al = lowRaw - floor(lowRaw / 4096.0) * 4096.0;
    vec4 d = floor(dst * 255.0 + 0.5);
    vec4 q = colour - d;
    vec4 L = d * 257.0 + al * q;
    vec4 M = d * 16.0 + ah * q + floor(L / 4096.0);
    return mod(d + floor(M / 4096.0), 256.0) / 255.0;
}
""")!
let premultiplyKernel = CIColorKernel(source: """
kernel vec4 premultiplyStraight(__sample s) { return vec4(s.rgb * s.a, s.a); }
""")!
// A caption's cover from its laying over black and over white (ass_masks.cover): alpha = 1 − mean(white − black), the
// colour black ÷ alpha, each rounded to 8 bits as the picture path saves them; premultiplied for the engine.
let coverKernel = CIColorKernel(source: """
kernel vec4 assCover(__sample black, __sample white) {
    float a = floor(clamp(1.0 - dot(white.rgb - black.rgb, vec3(1.0 / 3.0)), 0.0, 1.0) * 255.0 + 0.5) / 255.0;
    vec3 c = floor(clamp(black.rgb / max(a, 1.0 / 255.0), 0.0, 1.0) * 255.0 + 0.5) / 255.0;
    return vec4(c * a, a);
}
""")!
// A knockout title (render_text_image): a card in the colour whose cover is 255 − the letters' cover, so what lies
// under the title shows through them. Soft: the card's cover is the wash's share of that (truncated to 8 bits) or a
// thin ring round each letter (the letters grown by `ring` less the letters), whichever is more. Premultiplied out.
let knockoutKernel = CIColorKernel(source: """
kernel vec4 knockout(__sample letters, __sample grown, vec3 colour, float wash) {
    float hole = floor(letters.a * 255.0 + 0.5);
    float a = 255.0 - hole;
    if (wash > 0.0) {
        float ring = clamp(floor(grown.a * 255.0 + 0.5) - hole, 0.0, 255.0);
        a = max(floor(a * wash), ring);
    }
    a = a / 255.0;
    return vec4(colour / 255.0 * a, a);
}
""")!

// A filled title (text_fill): the white letters' body, (min channel − 40) / 215 where there is any cover, moves to the
// fill's colour there; the dark outline and shadow stay. Gold is a ramp down the letters' box, a gradient leans 0.65
// down and 0.35 across it, and a picture (`picture`, fitted into the box, white elsewhere) is taken as it is.
let fillKernel = CIColorKernel(source: """
vec3 goldAt(float y) {
    vec3 c0 = vec3(122.0, 86.0, 18.0), c1 = vec3(247.0, 224.0, 138.0), c2 = vec3(201.0, 149.0, 43.0), c3 = vec3(255.0, 238.0, 170.0), c4 = vec3(140.0, 98.0, 22.0);
    if (y < 0.38) return mix(c0, c1, y / 0.38);
    if (y < 0.5) return mix(c1, c2, (y - 0.38) / 0.12);
    if (y < 0.62) return mix(c2, c3, (y - 0.5) / 0.12);
    return mix(c3, c4, (y - 0.62) / 0.38);
}
kernel vec4 fillLetters(__sample s, __sample picture, vec4 box, float mode, vec3 first, vec3 second, float height) {
    vec2 d = destCoord();
    float row = height - d.y - 0.5, col = d.x - 0.5;
    float ys = clamp((row - box.y) / max(1.0, box.w - box.y), 0.0, 1.0);
    float xs = clamp((col - box.x) / max(1.0, box.z - box.x), 0.0, 1.0);
    vec3 fill = mode < 0.5 ? goldAt(ys) : (mode < 1.5 ? mix(first, second, clamp(0.65 * ys + 0.35 * xs, 0.0, 1.0)) : floor(picture.rgb * 255.0 + 0.5));
    vec4 c = floor(s * 255.0 + 0.5);
    float body = clamp((min(c.r, min(c.g, c.b)) - 40.0) / 215.0, 0.0, 1.0) * step(0.5, c.a);
    vec3 rgb = floor(clamp(c.rgb + body * (fill - 255.0), 0.0, 255.0)) / 255.0;  // astype(uint8): truncated.
    float a = c.a / 255.0;
    return vec4(rgb * a, a);
}
""")!

func filled(_ laid: CIImage, _ fill: AssTitle.Fill) -> CIImage {
    let b = fill.box, white = CIImage(color: CIColor(red: 1, green: 1, blue: 1, alpha: 1)).cropped(to: frameRect)
    var picture = white
    if fill.kind == "picture", let source = CIImage(contentsOf: URL(fileURLWithPath: fill.picture), options: [.colorSpace: NSNull(), .applyOrientationProperty: true]) {
        // ImageOps.fit: the middle of the picture at the box's shape, scaled (Lanczos) into the box.
        let bw = b[2] - b[0] + 1, bh = b[3] - b[1] + 1, e = source.extent
        let cw = min(e.width, e.height * bw / bh), ch = min(e.height, e.width * bh / bw)
        let middle = source.cropped(to: CGRect(x: e.minX + (e.width - cw) / 2, y: e.minY + (e.height - ch) / 2, width: cw, height: ch))
        let moved = middle.transformed(by: CGAffineTransform(translationX: -middle.extent.minX, y: -middle.extent.minY))
        let scaled = moved.applyingFilter("CILanczosScaleTransform", parameters: [kCIInputScaleKey: bh / ch, kCIInputAspectRatioKey: (bw / cw) / (bh / ch)])
        let placed = scaled.transformed(by: CGAffineTransform(translationX: b[0], y: Double(H) - b[1] - bh)).cropped(to: CGRect(x: b[0], y: Double(H) - b[1] - bh, width: bw, height: bh))
        picture = placed.composited(over: white)
    }
    let mode: Double = fill.kind == "gold" ? 0 : (fill.kind == "gradient" ? 1 : 2)
    let first = fill.colours.first ?? [255, 255, 255], second = fill.colours.count > 1 ? fill.colours[1] : [255, 255, 255]
    return fillKernel.apply(extent: frameRect, arguments: [laid, picture, CIVector(x: b[0], y: b[1], z: b[2], w: b[3]), mode,
                                                         CIVector(x: first[0], y: first[1], z: first[2]), CIVector(x: second[0], y: second[1], z: second[2]), Double(H)])!
}

var assPictures: [Int: (state: Int, picture: CIImage)] = [:]

func assLaid(_ title: AssTitle, on ground: CIImage) -> CIImage {
    var frame = ground
    for (n, path) in title.masks.enumerated() {
        guard let mask = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.colorSpace: NSNull()]) else { fail("Could not read \(path)") }
        let origin = title.origins[n], c = title.colours[n]
        let placed = mask.transformed(by: CGAffineTransform(translationX: origin[0] - mask.extent.minX, y: Double(H) - origin[1] - mask.extent.height - mask.extent.minY))
        // ff_blend_mask's alpha: mask (0-255) × ((0x10307 × alpha + 3) >> 8); the colour in 0-255.
        let scale = (0x10307 * Int(c[3]) + 3) >> 8
        frame = assKernel.apply(extent: frameRect, arguments: [frame, placed, CIVector(x: c[0], y: c[1], z: c[2], w: c[3]), Double(scale >> 12), Double(scale & 4095)])!
    }
    return frame
}

func assPicture(_ index: Int, _ title: AssTitle, state: Int = 0) -> CIImage {
    if let done = assPictures[index], done.state == state { return done.picture }
    let picture: CIImage
    if title.cover == true {
        let black = assLaid(title, on: CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 1)).cropped(to: frameRect))
        let white = assLaid(title, on: CIImage(color: CIColor(red: 1, green: 1, blue: 1, alpha: 1)).cropped(to: frameRect))
        picture = coverKernel.apply(extent: frameRect, arguments: [black, white])!
    } else {
        let laid = assLaid(title, on: CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: frameRect))
        if let card = title.knockout {
            let grown = card.wash > 0 ? laid.applyingFilter("CIMorphologyMaximum", parameters: [kCIInputRadiusKey: card.ring]).cropped(to: frameRect) : laid
            picture = knockoutKernel.apply(extent: frameRect, arguments: [laid, grown, CIVector(x: card.colour[0], y: card.colour[1], z: card.colour[2]), card.wash])!
        } else if let fill = title.fill {
            picture = filled(laid, fill)
        } else {
            picture = premultiplyKernel.apply(extent: frameRect, arguments: [laid])!
        }
    }
    assPictures[index] = (state, picture)  // One state kept per item: a caption moving to its next word drops the last.
    return picture
}

func laidSprites(_ index: Int, _ sheet: Sprites, _ state: Int) -> CIImage {
    if spriteSheets[index] == nil {
        spriteSheets[index] = sheet.paths.map { path in
            guard let picture = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.colorSpace: NSNull()]) else { fail("Could not read \(path)") }
            return picture
        }
    }
    let pictures = spriteSheets[index]!
    var canvas = CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: frameRect)
    for part in sheet.states[min(state, sheet.states.count - 1)] {
        let n = Int(part[0])
        let picture = pictures[n], origin = sheet.origins[n]
        let x = origin[0] + part[2], top = origin[1] + part[3]
        var placed = picture.transformed(by: CGAffineTransform(translationX: x - picture.extent.minX, y: Double(H) - top - picture.extent.height - picture.extent.minY))
        if part.count > 4 && part[4] >= 0 {  // Words being typed: only what lies left of the cut (frame pixels, before the move).
            placed = placed.cropped(to: CGRect(x: -1e6, y: -1e6, width: 1e6 + part[4] + part[2], height: 2e6))
        }
        if part.count > 9 {
            let mode = part[5], dx = part[2], dy = part[3]
            if mode == 4 {  // A map's land drawn at a nearby zoom: edge coordinates (y down) e go to k·e + t (sprite_parts 'scaled').
                let k = part[6]
                placed = placed.transformed(by: CGAffineTransform(a: k, b: 0, c: 0, d: k, tx: part[7], ty: Double(H) * (1 - k) - part[8]))
            } else if mode == 1 {  // Only what lies inside a rectangle (left, top, right, bottom).
                placed = placed.cropped(to: CGRect(x: part[6] + dx, y: Double(H) - part[9] - dy, width: max(0, part[8] - part[6]), height: max(0, part[9] - part[7])))
            } else {
                let v = mode == 2 ? CIVector(x: part[6] + dx, y: part[7], z: 0, w: 0) : CIVector(x: part[6] + dx, y: part[7] + dy, z: part[8], w: part[9])
                let extent = placed.extent
                placed = spriteCutKernel.apply(extent: extent, roiCallback: { _, rect in rect }, arguments: [placed, mode, v, Double(H)])!
            }
        }
        canvas = weighted(placed, part[1]).composited(over: canvas)
    }
    canvas = canvas.cropped(to: frameRect)
    // A map shows only its own box (map_graphics.crop_box): after the clean style's shadow, before neon's glow.
    let cropBox = sheet.post?.crop.map { CGRect(x: $0[0], y: Double(H) - $0[3], width: $0[2] - $0[0], height: $0[3] - $0[1]) }
    // The picture keeps the frame's extent, so the item is not fitted to the box.
    let clear = CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: frameRect)
    if let box = cropBox, sheet.post?.shadow == nil { canvas = canvas.cropped(to: box).composited(over: clear) }
    if let radius = sheet.post?.blur {
        canvas = boxGaussian(canvas, radius)
    }
    if let radius = sheet.post?.glow {  // A neon backlight is softened first, then glows.
        let glow = canvas.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: radius]).cropped(to: frameRect)
        canvas = canvas.composited(over: glow)
    } else if let radii = sheet.post?.shadow {
        let grown = canvas.applyingFilter("CIMorphologyMaximum", parameters: [kCIInputRadiusKey: 1])
        let tight = grown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: radii[0]]).cropped(to: frameRect)
        let soft = canvas.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: radii[1]]).cropped(to: frameRect)
        canvas = canvas.composited(over: shadeKernel.apply(extent: frameRect, arguments: [tight, soft])!)
        if let box = cropBox { canvas = canvas.cropped(to: box).composited(over: clear) }
    }
    if let boardPath = sheet.post?.board {
        if spriteBoards[index] == nil {
            let read = { (path: String) -> CIImage in
                guard let picture = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.colorSpace: NSNull()]) else { fail("Could not read \(path)") }
                return picture
            }
            spriteBoards[index] = (sheet.post!.chalk.map(read), read(boardPath))
        }
        let (grain, board) = spriteBoards[index]!
        if let grain = grain {
            canvas = chalkKernel.apply(extent: frameRect, arguments: [canvas, grain])!
        }
        canvas = canvas.composited(over: board).cropped(to: frameRect)
    }
    return canvas
}

// Laid-out titles (title_design, title_art): the backing's shapes drawn here as Pillow draws them in title_art.draw, at
// twice the size with hard edges, then softened and shrunk (Lanczos) as there. Pillow's rules, measured against it: a
// pixel i sits at i; a polygon's corners and an ellipse's box are cut to whole pixels, a polygon filled with its edges
// (designEdges) and an ellipse reaching half a pixel past its box's end pixels; a rounded box is Pillow's own pieces
// (rounded corners and whole-pixel rectangles); a wide line is Pillow's own pieces (designLine). Each shape gives a
// coverage mask (1 in, 0 out); tinting colours it, premultiplied.
let designEllipseKernel = CIColorKernel(source: """
kernel vec4 designEllipse(vec4 box, float height) {
    vec2 d = destCoord();
    vec2 p = vec2(d.x - 0.5, height - d.y - 0.5);
    vec2 r = (box.zw - box.xy + 1.0) * 0.5;
    vec2 q = (p - (box.xy + box.zw) * 0.5) / r;
    return vec4(dot(q, q) <= 1.0 ? 1.0 : 0.0);
}
""")!
// A polygon, eight edges at a time: whether a ray from the pixel to the right crosses an odd number of them. The
// pieces' answers are joined by designParity (|a − b|: exclusive or), so the whole polygon fills even-odd. Kernels
// with no picture in are evaluated past their extent when laid over another (seen in this engine), so the generators
// here that are not zero outside clear what lies outside their rect themselves.
let designCrossingsKernel = CIColorKernel(source: """
float crossed(vec4 s, vec2 p) {
    if ((s.y > p.y) == (s.w > p.y)) return 0.0;
    float x = s.x + (p.y - s.y) * (s.z - s.x) / (s.w - s.y);
    return p.x < x ? 1.0 : 0.0;
}
kernel vec4 designCrossings(vec4 a, vec4 b, vec4 c, vec4 e, vec4 f, vec4 g, vec4 h, vec4 i, float height, vec4 rect) {
    vec2 d = destCoord();
    if (d.x < rect.x || d.y < rect.y || d.x > rect.z || d.y > rect.w) return vec4(0.0);
    vec2 p = vec2(d.x - 0.5, height - d.y - 0.5);
    float n = crossed(a, p) + crossed(b, p) + crossed(c, p) + crossed(e, p) + crossed(f, p) + crossed(g, p) + crossed(h, p) + crossed(i, p);
    return vec4(mod(n, 2.0));
}
""")!
// A polygon's own edges, which Pillow fills too: on each row, from its first edge to its last, it fills every pixel
// whose centre lies within half a pixel of the span (ROUND_UP, ROUND_DOWN), its top and bottom rows included.
let designEdgesKernel = CIColorKernel(source: """
float onEdge(vec4 s, vec2 p) {
    if (s.y == s.w) return p.y == s.y && p.x >= min(s.x, s.z) - 0.5 && p.x <= max(s.x, s.z) + 0.5 ? 1.0 : 0.0;
    if (p.y < min(s.y, s.w) || p.y > max(s.y, s.w)) return 0.0;
    return abs(s.x + (p.y - s.y) * (s.z - s.x) / (s.w - s.y) - p.x) <= 0.5 ? 1.0 : 0.0;
}
kernel vec4 designEdges(vec4 a, vec4 b, vec4 c, vec4 e, vec4 f, vec4 g, vec4 h, vec4 i, float height) {
    vec2 d = destCoord();
    vec2 p = vec2(d.x - 0.5, height - d.y - 0.5);
    return vec4(max(max(max(onEdge(a, p), onEdge(b, p)), max(onEdge(c, p), onEdge(e, p))), max(max(onEdge(f, p), onEdge(g, p)), max(onEdge(h, p), onEdge(i, p)))));
}
""")!
// A wide line as Pillow draws one (ImagingDrawWideLine): each piece a four-cornered polygon of whole pixels, filled
// with its edges as a polygon is, two pieces at a time (four edges each); designLine works out the corners.
let designQuadsKernel = CIColorKernel(source: """
float crossed(vec4 s, vec2 p) {
    if ((s.y > p.y) == (s.w > p.y)) return 0.0;
    float x = s.x + (p.y - s.y) * (s.z - s.x) / (s.w - s.y);
    return p.x < x ? 1.0 : 0.0;
}
float onEdge(vec4 s, vec2 p) {
    if (s.y == s.w) return p.y == s.y && p.x >= min(s.x, s.z) - 0.5 && p.x <= max(s.x, s.z) + 0.5 ? 1.0 : 0.0;
    if (p.y < min(s.y, s.w) || p.y > max(s.y, s.w)) return 0.0;
    return abs(s.x + (p.y - s.y) * (s.z - s.x) / (s.w - s.y) - p.x) <= 0.5 ? 1.0 : 0.0;
}
float inQuad(vec4 a, vec4 b, vec4 c, vec4 e, vec2 p) {
    float n = crossed(a, p) + crossed(b, p) + crossed(c, p) + crossed(e, p);
    return max(mod(n, 2.0), max(max(onEdge(a, p), onEdge(b, p)), max(onEdge(c, p), onEdge(e, p))));
}
kernel vec4 designQuads(vec4 a, vec4 b, vec4 c, vec4 e, vec4 f, vec4 g, vec4 h, vec4 i, float height) {
    vec2 d = destCoord();
    vec2 p = vec2(d.x - 0.5, height - d.y - 0.5);
    return vec4(max(inQuad(a, b, c, e, p), inQuad(f, g, h, i, p)));
}
""")!
let designParityKernel = CIColorKernel(source: "kernel vec4 designParity(__sample a, __sample b) { return abs(a - b); }")!
let designUnionKernel = CIColorKernel(source: "kernel vec4 designUnion(__sample a, __sample b) { return max(a, b); }")!
let designClampKernel = CIColorKernel(source: """
kernel vec4 designClamp(__sample s) { float a = clamp(s.a, 0.0, 1.0); return vec4(clamp(s.rgb, vec3(0.0), vec3(a)), a); }
""")!
let designTintKernel = CIColorKernel(source: "kernel vec4 designTint(__sample mask, vec4 colour) { return colour * mask.a; }")!
// The gradient and formal bars, whole pixels (title_art.draw at scale 1): a ramp's alpha is opacity × (1 − (x − solid)
// / fade) clamped, x the column's centre; a rect's is its opacity. Straight colour 0-1 in, premultiplied out. Also a
// drawn rectangle's mask (white, opacity 1).
let designBarKernel = CIColorKernel(source: """
kernel vec4 designBar(vec4 colour, vec3 ramp, float kind, vec4 rect) {
    vec2 d = destCoord();
    if (d.x < rect.x || d.y < rect.y || d.x > rect.z || d.y > rect.w) return vec4(0.0);
    float a = kind > 0.5 ? colour.a * clamp(1.0 - (destCoord().x - ramp.x) / ramp.y, 0.0, 1.0) : colour.a;
    return vec4(colour.rgb * a, a);
}
""")!
// The paper's grain: a normal spread added to the straight colour, clamped, as title_art.draw adds NumPy's (the same
// spread, its own noise).
let designGrainKernel = CIColorKernel(source: """
float designHash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}
kernel vec4 designGrain(__sample s, float spread, float seed) {
    if (s.a <= 0.0) return s;
    vec2 d = destCoord();
    float u = max(designHash(d + vec2(seed, 0.37 * seed)), 0.0000001), v = designHash(d.yx + vec2(13.1 + seed, 7.7));
    float n = spread * sqrt(-2.0 * log(u)) * cos(6.2831853 * v);
    return vec4(clamp(s.rgb / s.a + n, 0.0, 1.0) * s.a, s.a);
}
""")!

/// Whole drawn pixels round a box given in Pillow's coordinates (y down), as a Core Image rect (y up), with a margin.
func designRect(_ x0: Double, _ y0: Double, _ x1: Double, _ y1: Double, _ height: Double, _ margin: Double = 2) -> CGRect {
    let left = (x0 - margin).rounded(.down), right = (x1 + margin).rounded(.up), top = (y0 - margin).rounded(.down), bottom = (y1 + margin).rounded(.up)
    return CGRect(x: left, y: height - bottom - 1, width: right - left + 1, height: bottom - top + 1)
}

/// A polygon's edges as vec4s (x0, y0, x1, y1), eight to a kernel, the last group padded with edges that never count.
func designPieces(_ points: [[Double]]) -> [[CIVector]] {
    var pieces: [CIVector] = []
    for n in 0..<points.count {
        let a = points[n], b = points[(n + 1) % points.count]
        pieces.append(CIVector(x: a[0], y: a[1], z: b[0], w: b[1]))
    }
    let pad = CIVector(x: -1e7, y: -1e7, z: -1e7, w: -1e7)
    return stride(from: 0, to: pieces.count, by: 8).map { at in (0..<8).map { at + $0 < pieces.count ? pieces[at + $0] : pad } }
}

func designEllipse(_ box: [Double], _ height: Double) -> CIImage {
    let b = box.map { $0.rounded(.towardZero) }
    let rect = designRect(b[0], b[1], b[2], b[3], height)
    return designEllipseKernel.apply(extent: rect, arguments: [CIVector(x: b[0], y: b[1], z: b[2], w: b[3]), height])!.cropped(to: rect)
}

/// Whole pixels x0...x1, y0...y1 (ends included), as Pillow's rectangle.
func designBox(_ box: [Double], _ height: Double) -> CIImage {
    let b = box.map { $0.rounded(.towardZero) }
    let rect = CGRect(x: b[0], y: height - b[3] - 1, width: b[2] - b[0] + 1, height: b[3] - b[1] + 1)
    return designBarKernel.apply(extent: rect, arguments: [CIVector(x: 1, y: 1, z: 1, w: 1), CIVector(x: 0, y: 1, z: 0), 0.0,
                                                           CIVector(x: rect.minX, y: rect.minY, z: rect.maxX, w: rect.maxY)])!.cropped(to: rect)
}

func designJoined(_ pieces: [CIImage]) -> CIImage? {
    pieces.dropFirst().reduce(pieces.first) { mask, piece in
        let rect = mask!.extent.union(piece.extent)
        return designUnionKernel.apply(extent: rect, arguments: [mask!, piece])!.cropped(to: rect)
    }
}

/// Pillow's rounded_rectangle as it draws one: the box rounded to whole pixels, then rounded corners (whole ellipses,
/// as the rest of each lies under the rectangles) and the rectangles between them.
func designRounded(_ box: [Double], _ radius: Double, _ height: Double) -> CIImage? {
    var d = min(box[2] - box[0], box[3] - box[1], radius * 2)
    let x0 = box[0].rounded(.toNearestOrEven), y0 = box[1].rounded(.toNearestOrEven), x1 = box[2].rounded(.toNearestOrEven), y1 = box[3].rounded(.toNearestOrEven)
    let fullX = d >= x1 - x0 - 1
    if fullX { d = x1 - x0 }
    let fullY = d >= y1 - y0 - 1
    if fullY { d = y1 - y0 }
    if fullX && fullY { return designEllipse(box, height) }
    if d == 0 { return designBox(box, height) }
    let r = (d / 2).rounded(.down)
    var pieces: [CIImage]
    if fullX {
        pieces = [designEllipse([x0, y0, x0 + d, y0 + d], height), designEllipse([x0, y1 - d, x0 + d, y1], height), designBox([x0, y0 + r + 1, x1, y1 - r - 1], height)]
    } else {
        pieces = (fullY ? [[x0, y0, x0 + d, y0 + d], [x1 - d, y0, x1, y0 + d]]
                        : [[x0, y0, x0 + d, y0 + d], [x1 - d, y0, x1, y0 + d], [x1 - d, y1 - d, x1, y1], [x0, y1 - d, x0 + d, y1]]).map { designEllipse($0, height) }
        if x1 - r - 1 >= x0 + r + 1 { pieces.append(designBox([x0 + r + 1, y0, x1 - r - 1, y1], height)) }
        if !fullY { pieces += [designBox([x0, y0 + r + 1, x0 + r, y1 - r - 1], height), designBox([x1 - r, y0 + r + 1, x1, y1 - r - 1], height)] }
    }
    return designJoined(pieces)
}

/// Pillow's line(width:, joint: "curve"): each piece from its ends cut to whole pixels, widened by ImagingDrawWideLine's
/// whole-pixel offsets (its ROUND_UP and ROUND_DOWN), and past four pixels wide a round joint (a pieslice, drawn whole:
/// the rest of it lies under the pieces) at each bend. Pillow's small gap-filling lines at the joints are left out.
func designLine(_ points: [[Double]], _ width: Double, _ height: Double) -> CIImage? {
    guard points.count > 1 else { return nil }
    func up(_ f: Double) -> Double { f >= 0 ? (f + 0.5).rounded(.down) : -(abs(f) + 0.5).rounded(.down) }
    func down(_ f: Double) -> Double { f >= 0 ? (f - 0.5).rounded(.up) : -(abs(f) - 0.5).rounded(.up) }
    var quads: [[[Double]]] = []
    for n in 0..<(points.count - 1) {
        let x0 = points[n][0].rounded(.towardZero), y0 = points[n][1].rounded(.towardZero)
        let x1 = points[n + 1][0].rounded(.towardZero), y1 = points[n + 1][1].rounded(.towardZero)
        let dx = x1 - x0, dy = y1 - y0
        if dx == 0 && dy == 0 { quads.append([[x0, y0], [x0, y0], [x0, y0], [x0, y0]]); continue }
        let big = (dx * dx + dy * dy).squareRoot(), small = (width - 1) / 2
        let most = up(small) / big, least = down(small) / big
        let dxmin = down(least * dy), dxmax = down(most * dy), dymin = down(least * dx), dymax = down(most * dx)
        quads.append([[x0 - dxmin, y0 + dymax], [x1 - dxmin, y1 + dymax], [x1 + dxmax, y1 - dymin], [x0 + dxmax, y0 - dymin]])
    }
    let far = [[-1e7, -1e7], [-1e7, -1e7], [-1e7, -1e7], [-1e7, -1e7]]
    var pieces: [CIImage] = []
    for at in stride(from: 0, to: quads.count, by: 2) {
        let pair = [quads[at], at + 1 < quads.count ? quads[at + 1] : far]
        let edges = pair.flatMap { q in (0..<4).map { CIVector(x: q[$0][0], y: q[$0][1], z: q[($0 + 1) % 4][0], w: q[($0 + 1) % 4][1]) } }
        let corners = pair.flatMap { $0 }.filter { $0[0] > -1e6 }
        let rect = designRect(corners.map { $0[0] }.min()!, corners.map { $0[1] }.min()!, corners.map { $0[0] }.max()!, corners.map { $0[1] }.max()!, height)
        pieces.append(designQuadsKernel.apply(extent: rect, arguments: edges + [height])!.cropped(to: rect))
    }
    if width > 4 && points.count > 2 {
        for point in points[1..<(points.count - 1)] {
            pieces.append(designEllipse([point[0] - width / 2 + 1, point[1] - width / 2 + 1, point[0] + width / 2 - 1, point[1] + width / 2 - 1], height))
        }
    }
    return designJoined(pieces)
}

func designMask(_ part: DesignTitle.Part, _ s: Double, _ height: Double) -> CIImage? {
    switch part.kind {
    case "ellipse":
        return designEllipse(part.box!.map { $0 * s }, height)
    case "round":
        return designRounded(part.box!.map { $0 * s }, (part.radius ?? 0) * s, height)
    case "polygon":
        let shift = (part.offset ?? 0) * s, points = part.points!.map { [($0[0] * s + shift).rounded(.towardZero), ($0[1] * s + shift).rounded(.towardZero)] }
        guard points.count > 2 else { return nil }
        let left = points.map { $0[0] }.min()!
        var inside: CIImage?
        var edges: [CIImage] = []
        for group in designPieces(points) {
            let real = group.filter { $0.y > -1e6 }
            let rect = designRect(left, real.map { min($0.y, $0.w) }.min()!, real.map { max($0.x, $0.z) }.max()!, real.map { max($0.y, $0.w) }.max()!, height)
            let piece = designCrossingsKernel.apply(extent: rect, arguments: group + [height, CIVector(x: rect.minX, y: rect.minY, z: rect.maxX, w: rect.maxY)])!.cropped(to: rect)
            inside = inside.map { mask in
                let both = mask.extent.union(rect)
                return designParityKernel.apply(extent: both, arguments: [mask, piece])!.cropped(to: both)
            } ?? piece
            let near = designRect(real.map { min($0.x, $0.z) }.min()!, real.map { min($0.y, $0.w) }.min()!, real.map { max($0.x, $0.z) }.max()!, real.map { max($0.y, $0.w) }.max()!, height)
            edges.append(designEdgesKernel.apply(extent: near, arguments: group + [height])!.cropped(to: near))
        }
        return designJoined([inside!] + edges)
    case "line":
        return designLine(part.points!.map { [$0[0] * s, $0[1] * s] }, part.width ?? 1, height)
    default:
        return nil
    }
}

// Pillow's box blur, its fractional radius l + a included: the 2l + 1 pixels about each one, and the next one out each
// side weighted a, over 2(l + a) + 1. CIBoxBlur only takes whole odd widths, which drops a small radius altogether.
let designBoxKernel = CIKernel(source: """
kernel vec4 designBox(sampler src, vec2 dir, float l, float a) {
    vec2 d = destCoord();
    vec4 sum = sample(src, samplerTransform(src, d));
    for (int k = 1; k <= 128; k++) {
        if (float(k) > l) break;
        sum += sample(src, samplerTransform(src, d + dir * float(k))) + sample(src, samplerTransform(src, d - dir * float(k)));
    }
    sum += a * (sample(src, samplerTransform(src, d + dir * (l + 1.0))) + sample(src, samplerTransform(src, d - dir * (l + 1.0))));
    return sum / (2.0 * (l + a) + 1.0);
}
""")!

/// Pillow's GaussianBlur over a drawn canvas, in that canvas's own rect: three box blurs each way of the radius
/// Pillow works out for a standard deviation (_gaussian_blur_radius), edges extended.
func designBlur(_ image: CIImage, _ radius: Double, _ rect: CGRect) -> CIImage {
    let s2 = radius * radius / 3, wide = (12 * s2 + 1).squareRoot(), l = ((wide - 1) / 2).rounded(.down)
    let box = l + (2 * l + 1) * (l * (l + 1) - 3 * s2) / (6 * (s2 - (l + 1) * (l + 1)))
    let whole = box.rounded(.down), part = box - whole, reach = CGFloat(whole + 2)
    var blurred = image
    for dir in [CIVector(x: 1, y: 0), CIVector(x: 0, y: 1)] {
        for _ in 0..<3 {
            let source = blurred.clampedToExtent()
            blurred = designBoxKernel.apply(extent: rect, roiCallback: { _, r in r.insetBy(dx: dir.x > 0 ? -reach : 0, dy: dir.y > 0 ? -reach : 0) },
                                            arguments: [source, dir, whole, part])!.cropped(to: rect)
        }
    }
    return blurred
}

/// One group of a backing, premultiplied, the frame's size (title_art.draw).
func designGroup(_ group: DesignTitle.Group) -> CIImage {
    let clear = CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0))
    if group.scale <= 1 {
        var canvas = clear.cropped(to: frameRect)
        for part in group.parts {
            let b = part.box!, c = part.colour
            let rect = CGRect(x: b[0], y: Double(H) - b[3], width: b[2] - b[0], height: b[3] - b[1])
            let bar = designBarKernel.apply(extent: rect, arguments: [CIVector(x: c[0] / 255, y: c[1] / 255, z: c[2] / 255, w: part.opacity ?? 1),
                                                                       CIVector(x: part.solid ?? 0, y: part.fade ?? 1, z: 0), part.kind == "ramp" ? 1.0 : 0.0,
                                                                       CIVector(x: rect.minX, y: rect.minY, z: rect.maxX, w: rect.maxY)])!.cropped(to: rect)
            canvas = bar.composited(over: canvas)
        }
        return canvas.cropped(to: frameRect)
    }
    let s = Double(group.scale), drawn = CGRect(x: 0, y: 0, width: Double(W) * s, height: Double(H) * s)
    var canvas = clear.cropped(to: drawn)
    for part in group.parts {
        guard let mask = designMask(part, s, drawn.height) else { continue }
        let c = part.colour, a = c[3] / 255
        canvas = designTintKernel.apply(extent: mask.extent, arguments: [mask, CIVector(x: c[0] / 255 * a, y: c[1] / 255 * a, z: c[2] / 255 * a, w: a)])!.cropped(to: mask.extent).composited(over: canvas)
    }
    canvas = canvas.cropped(to: drawn)
    if let radius = group.blur, radius > 0 {
        // Pillow blurs the straight channels (clear pixels black), then the shrink premultiplies.
        canvas = premultiplyKernel.apply(extent: drawn, arguments: [designBlur(canvas.applyingFilter("CIUnpremultiply"), radius * s, drawn)])!
    }
    // Shrunk as Pillow's LANCZOS shrinks (premultiplied), its overshoot clipped as Pillow's 8 bits clip it.
    let shrunk = canvas.clampedToExtent().applyingFilter("CILanczosScaleTransform", parameters: [kCIInputScaleKey: 1 / s, kCIInputAspectRatioKey: 1]).cropped(to: frameRect)
    var out = designClampKernel.apply(extent: frameRect, arguments: [shrunk])!
    if let spread = group.grain, spread > 0 {
        out = designGrainKernel.apply(extent: frameRect, arguments: [out, spread, group.seed ?? 0])!
    }
    if let alpha = group.alpha, alpha < 1 { out = weighted(out, alpha) }
    return out
}

// Where a picture is drawn, found on the GPU: each pixel inside marks itself with its column and row (and their distance
// from the far edges), CIAreaMaximum keeps the largest of each, read back as four floats. Inside: alpha over
// title3d.ALPHA_EDGE (8 of 255) as alpha_box counts it, or for a fill the white body text_fill measures (the lightest
// channel over 147 of a straight 8-bit picture, any cover). Returns x0, y0, x1, y1 in pixels (y down, inclusive).
let edgesKernel = CIColorKernel(source: """
kernel vec4 edgesOf(__sample s, float body, float height, float width) {
    vec4 c = floor(s * 255.0 + 0.5);
    float inside = body < 0.5 ? step(8.5, c.a) : step(147.5, min(c.r, min(c.g, c.b))) * step(0.5, c.a);
    vec2 d = destCoord();
    float col = floor(d.x), row = height - 1.0 - floor(d.y);
    return inside * vec4(col + 1.0, row + 1.0, width - col, height - row);
}
""")!
let measureContext = CIContext(mtlDevice: device, options: [.workingColorSpace: NSNull(), .outputColorSpace: NSNull(), .workingFormat: CIFormat.RGBAf, .cacheIntermediates: false])

func edges(_ image: CIImage, body: Bool) -> [Double]? {
    let marked = edgesKernel.apply(extent: frameRect, arguments: [image, body ? 1.0 : 0.0, Double(H), Double(W)])!
    let most = marked.applyingFilter("CIAreaMaximum", parameters: [kCIInputExtentKey: CIVector(cgRect: frameRect)])
    var found = [Float](repeating: 0, count: 4)
    measureContext.render(most, toBitmap: &found, rowBytes: 16, bounds: CGRect(x: 0, y: 0, width: 1, height: 1), format: .RGBAf, colorSpace: nil)
    if found[0] < 0.5 { return nil }
    return [Double(W) - Double(found[2]), Double(H) - Double(found[3]), Double(found[0]) - 1, Double(found[1]) - 1]
}

/// A design's knockout card or fill (render_text_image's knockout and fill branches over render_design's picture).
func designFinished(_ picture: CIImage, _ design: DesignTitle) -> CIImage {
    if let card = design.knockout {
        let grown = card.wash > 0 ? picture.applyingFilter("CIMorphologyMaximum", parameters: [kCIInputRadiusKey: card.ring]).cropped(to: frameRect) : picture
        return knockoutKernel.apply(extent: frameRect, arguments: [picture, grown, CIVector(x: card.colour[0], y: card.colour[1], z: card.colour[2]), card.wash])!
    }
    if let fill = design.fill {
        let straight = picture.applyingFilter("CIUnpremultiply").cropped(to: frameRect)
        let box = edges(straight, body: true) ?? [0, 0, Double(W - 1), Double(H - 1)]
        return filled(straight, AssTitle.Fill(kind: fill.kind, box: box, colours: fill.colours, picture: fill.picture))
    }
    return picture
}

/// The measuring run (gpu_render.measure_boxes): each item's picture as posed at its first frame, its box printed.
func measureAndExit() {
    for index in plan.items.indices {
        if let picture = posed(index, 0), let box = edges(picture, body: false) {
            print("box \(index) \(Int(box[0])) \(Int(box[1])) \(Int(box[2])) \(Int(box[3]))")
        } else {
            print("box \(index) none")
        }
    }
    fflush(stdout)
    exit(0)
}

var designPictures: [Int: CIImage] = [:]
let designQueue = device.makeCommandQueue()

/// A laid-out title: the backing's groups bottom to top, then each word part laid from its masks (assLaid) and
/// premultiplied, as title_design.design_picture lays them. Drawn once and kept.
func designPicture(_ index: Int, _ design: DesignTitle, at frame: Int) -> CIImage {
    if let done = designPictures[index] { return done }
    // A frame-sized texture each: those of titles already over are let go.
    designPictures = designPictures.filter { plan.items[$0.key].start + plan.items[$0.key].frames > frame }
    var picture = CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: frameRect)
    for group in design.groups { picture = designGroup(group).composited(over: picture) }
    for words in design.words {
        let laid = assLaid(words, on: CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: frameRect))
        picture = premultiplyKernel.apply(extent: frameRect, arguments: [laid])!.composited(over: picture)
    }
    picture = designFinished(picture, design)
    // Drawn once into a texture on the GPU and kept there: the shapes are not worked out again each frame.
    let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Float, width: W, height: H, mipmapped: false)
    description.usage = [.shaderRead, .shaderWrite, .renderTarget]
    description.storageMode = .private
    guard let texture = device.makeTexture(descriptor: description), let commands = designQueue?.makeCommandBuffer() else { fail("Could not keep a title design on the GPU") }
    context.render(picture.cropped(to: frameRect), to: texture, commandBuffer: commands, bounds: frameRect, colorSpace: CGColorSpaceCreateDeviceRGB())
    commands.commit()
    commands.waitUntilCompleted()
    guard let drawn = CIImage(mtlTexture: texture, options: [.colorSpace: NSNull()]) else { fail("Could not read a title design back") }
    designPictures[index] = drawn
    return drawn
}

// zoom_reveal.frames: the card scaled by scale × zoom about its middle, put at the moved centre, the frame around it
// filled with the card's colour (cv2's border), then faded. cv2 maps pixel centres (y down); here edges, y up.
func knockoutPosed(_ card: CIImage, _ around: [Double], _ item: Item, _ k: Int) -> CIImage {
    let w = Double(W), h = Double(H), zoom = item.zoom?[k] ?? 1, s = item.scale[k] * zoom
    let cx = w / 2 + (item.x[k] * w - w / 2) * zoom + (item.dx?[k] ?? 0) * w
    let cy = h / 2 + (item.y[k] * h - h / 2) * zoom + (item.dy?[k] ?? 0) * h
    let tx = cx - s * w / 2 + 0.5 - 0.5 * s, ty = cy - s * h / 2 + 0.5 - 0.5 * s
    let placed = card.transformed(by: CGAffineTransform(a: s, b: 0, c: 0, d: s, tx: tx, ty: h - s * h - ty))
    let a = around[3] / 255
    let fill = CIImage(color: CIColor(red: around[0] / 255 * a, green: around[1] / 255 * a, blue: around[2] / 255 * a, alpha: a)).cropped(to: frameRect)
    let inside = CIImage(color: CIColor(red: 1, green: 1, blue: 1, alpha: 1)).cropped(to: placed.extent)
    let laid = placed.applyingFilter("CIBlendWithMask", parameters: [kCIInputBackgroundImageKey: fill, kCIInputMaskImageKey: inside]).cropped(to: frameRect)
    return weighted(laid, item.opacity[k])
}

// Strokes and icons (stroke_graphics): each state's layers drawn by a compute kernel from each pixel centre's distance
// to the shape (lines as capsules round every segment, discs, rings, rounded panels, a spotlight's hole), laid bottom to
// top premultiplied, as stroke_graphics.laid works it out; then the callout's words (libass's masks), the glows, the clean shadow and a
// board, and the whole state kept in a texture until the next state.
struct Strokes: Decodable {
    struct State: Decodable { let layers: [Double]; let segments: [Double]; let hole: [Double]?; let shade: Double; let label: Double }
    let states: [State]
    let glow: [Double]?
    let shadow: [Double]?
    let holeBlur: Double?
    let words: AssTitle?  // A callout's words: libass's masks, laid as a title's (assLaid), premultiplied as laid.
    let chalk: String?
    let board: String?
}

let strokeSource = """
#include <metal_stdlib>
using namespace metal;
kernel void strokes(texture2d<float, access::write> out [[texture(0)]], constant float4 *layers [[buffer(0)]],
                    constant float4 *segments [[buffer(1)]], constant uint &count [[buffer(2)]], uint2 gid [[thread_position_in_grid]]) {
    if (gid.x >= out.get_width() || gid.y >= out.get_height()) return;
    float2 p = float2(gid) + 0.5;
    float4 acc = float4(0.0);
    for (uint l = 0; l < count; l++) {
        float4 head = layers[4 * l], colour = layers[4 * l + 1], box = layers[4 * l + 2], v = layers[4 * l + 3];
        int kind = int(head.x);
        if (kind != 2 && (p.x < box.x || p.y < box.y || p.x > box.z || p.y > box.w)) continue;
        float cover = 0.0;
        if (kind == 0) {
            float d = 1e9;
            int first = int(head.y), n = int(head.z);
            for (int s = first; s < first + n; s++) {
                float4 g = segments[s];
                float2 a = g.xy, e = g.zw - g.xy;
                float t = clamp(dot(p - a, e) / max(dot(e, e), 1e-12), 0.0, 1.0);
                d = min(d, length(p - a - e * t));
            }
            cover = head.w + 0.5 - d;
        } else if (kind == 1) {
            cover = v.z + 0.5 - distance(p, v.xy);
        } else if (kind == 2) {
            float2 q = (p - v.xy) / v.zw;
            cover = dot(q, q) > 1.0 ? 1.0 : 0.0;
        } else if (kind == 3) {
            float2 c = (v.xy + v.zw) * 0.5, e = (v.zw - v.xy) * 0.5 - head.w;
            float2 q = abs(p - c) - e;
            cover = 0.5 - (length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - head.w);
        } else if (kind == 5) {
            float d = 1e9;
            bool inside = false;
            int first = int(head.y), n = int(head.z);
            for (int s = first; s < first + n; s++) {
                float4 g = segments[s];
                float2 a = g.xy, e = g.zw - g.xy;
                float t = clamp(dot(p - a, e) / max(dot(e, e), 1e-12), 0.0, 1.0);
                d = min(d, length(p - a - e * t));
                if ((g.y > p.y) != (g.w > p.y) && p.x < e.x * (p.y - a.y) / e.y + a.x) inside = !inside;
            }
            cover = 0.5 + (inside ? d : -d);
        } else {
            cover = head.w + 0.5 - abs(distance(p, v.xy) - v.z);
        }
        float4 c = float4(colour.rgb * colour.a, colour.a) * clamp(cover, 0.0, 1.0);
        acc = c + acc * (1.0 - c.a);
    }
    out.write(acc, uint2(gid.x, out.get_height() - 1 - gid.y));
}
"""

let strokePipeline: MTLComputePipelineState = {
    do {
        let library = try device.makeLibrary(source: strokeSource, options: nil)
        return try device.makeComputePipelineState(function: library.makeFunction(name: "strokes")!)
    } catch { fail("Could not build the stroke kernel: \(error)") }
}()
var strokePictures: [Int: (state: Int, picture: CIImage)] = [:]
var strokeWords: [Int: CIImage] = [:]
var strokeBoards: [Int: (chalk: CIImage?, board: CIImage)] = [:]

func keptTexture(_ draw: (MTLTexture, MTLCommandBuffer) -> Void) -> CIImage {
    let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Float, width: W, height: H, mipmapped: false)
    description.usage = [.shaderRead, .shaderWrite, .renderTarget]
    description.storageMode = .private
    guard let texture = device.makeTexture(descriptor: description), let commands = designQueue?.makeCommandBuffer() else { fail("Could not draw strokes on the GPU") }
    draw(texture, commands)
    commands.commit()
    commands.waitUntilCompleted()
    guard let drawn = CIImage(mtlTexture: texture, options: [.colorSpace: NSNull()]) else { fail("Could not read strokes back") }
    return drawn
}

// Shards of glass (shatter.py; the preview's SHATTER shaders in playback.ts are the same): each a flat polygon of the
// picture, posed in true perspective by its matrix, lit as it turns, its cut edge bright and its bevel soft. Drawn in the
// order given, the furthest first.
let shatterSource = """
#include <metal_stdlib>
using namespace metal;
struct Shared { float2 frame; float2 at; float cracked; float unit; float title; float spare; };
struct Shown { float4 position [[position]]; float2 p; uint row [[flat]]; };
vertex Shown shardPoint(uint corner [[vertex_id]], uint one [[instance_id]], constant float4 *shards [[buffer(0)]],
                        constant float4 *poses [[buffer(1)]], constant Shared &all [[buffer(2)]]) {
    constant float4 *pose = poses + 4 * one, *shard = shards + 5 * uint(pose[0].x);
    uint fan = corner / 3, step = corner % 3, last = uint(shard[0].x) - 1;
    uint n = step == 0 ? 0 : min(fan + step, last);  // A fan of triangles; those past the last corner are flat.
    float4 pair = shard[1 + n / 2];
    float3 p = float3(n % 2 == 0 ? pair.xy : pair.zw, 1.0);
    float X = dot(pose[0].yzw, p), Y = dot(pose[1].xyz, p), w = dot(float3(pose[1].w, pose[2].xy), p);
    Shown out;
    out.position = float4(2.0 * X / all.frame.x - w, 2.0 * Y / all.frame.y - w, 0.5 * w, w);  // Core Image keeps the top row last.
    out.p = p.xy;
    out.row = one;
    return out;
}
fragment float4 shardDrawn(Shown in [[stage_in]], constant float4 *shards [[buffer(0)]], constant float4 *poses [[buffer(1)]],
                           constant Shared &all [[buffer(2)]], texture2d<float> picture [[texture(0)]]) {
    constant float4 *pose = poses + 4 * in.row, *shard = shards + 5 * uint(pose[0].x);
    int corners = int(shard[0].x);
    float inside = 1e9;
    float2 a = (corners - 1) % 2 == 0 ? shard[1 + (corners - 1) / 2].xy : shard[1 + (corners - 1) / 2].zw;
    for (int n = 0; n < corners; n++) {
        float2 b = n % 2 == 0 ? shard[1 + n / 2].xy : shard[1 + n / 2].zw, e = b - a;
        inside = min(inside, (e.x * (in.p.y - a.y) - e.y * (in.p.x - a.x)) / max(length(e), 1e-6));
        a = b;
    }
    float light = pose[2].z, flash = pose[2].w, shows = pose[3].x, loose = pose[3].y, shine = pose[3].z;
    float cover = loose > 0.5 ? clamp(inside / max(length(float2(dfdx(inside), dfdy(inside))), 1e-6), 0.0, 1.0) : 1.0;
    float reach = loose > 0.5 ? 1.0 : 1.0 - clamp((distance(in.p, all.at) - all.cracked) / (40.0 * all.unit) + 0.5, 0.0, 1.0);
    constexpr sampler smoothly(filter::linear, address::clamp_to_edge);
    float4 c = picture.sample(smoothly, float2(in.p.x / all.frame.x, 1.0 - in.p.y / all.frame.y));
    float deep = inside / all.unit;
    float edge = 1.0 - smoothstep(0.5, 1.6, deep), bevel = clamp(1.0 - deep / 9.0, 0.0, 1.0);
    float glow = (mix(0.7, 0.4, all.title) * edge + 0.1 * bevel) * reach * shine + flash;
    return float4(clamp(c.rgb * light + glow * float3(0.92, 0.97, 1.0) * c.a, 0.0, c.a), c.a) * cover * shows;
}
"""
let shatterPipeline: MTLRenderPipelineState = {
    do {
        let library = try device.makeLibrary(source: shatterSource, options: nil)
        let description = MTLRenderPipelineDescriptor()
        description.vertexFunction = library.makeFunction(name: "shardPoint")
        description.fragmentFunction = library.makeFunction(name: "shardDrawn")
        let target = description.colorAttachments[0]!
        target.pixelFormat = .rgba16Float
        target.isBlendingEnabled = true
        target.sourceRGBBlendFactor = .one; target.sourceAlphaBlendFactor = .one
        target.destinationRGBBlendFactor = .oneMinusSourceAlpha; target.destinationAlphaBlendFactor = .oneMinusSourceAlpha
        return try device.makeRenderPipelineState(descriptor: description)
    } catch { fail("Could not build the shatter shaders: \(error)") }
}()
var shatterTables: [String: MTLBuffer] = [:]
func shatterTable(_ path: String) -> MTLBuffer {
    if let kept = shatterTables[path] { return kept }
    guard let data = FileManager.default.contents(atPath: path), !data.isEmpty,
          let buffer = data.withUnsafeBytes({ device.makeBuffer(bytes: $0.baseAddress!, length: data.count) }) else { fail("Could not read \(path)") }
    if shatterTables.count > 12 { shatterTables.removeAll() }
    shatterTables[path] = buffer
    return buffer
}

/// The shards of `picture` this frame, over nothing.
func shattered(_ picture: CIImage, _ glass: Shatter, _ frame: [Double]) -> CIImage {
    let whole = picture.cropped(to: frameRect)
    return keptTexture { texture, commands in
        let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Float, width: W, height: H, mipmapped: false)
        description.usage = [.shaderRead, .shaderWrite, .renderTarget]
        description.storageMode = .private
        guard let source = device.makeTexture(descriptor: description) else { fail("Could not draw the shards on the GPU") }
        context.render(whole, to: source, commandBuffer: commands, bounds: frameRect, colorSpace: CGColorSpaceCreateDeviceRGB())
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = texture
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
        pass.colorAttachments[0].storeAction = .store
        guard let encoder = commands.makeRenderCommandEncoder(descriptor: pass) else { fail("Could not draw the shards on the GPU") }
        encoder.setRenderPipelineState(shatterPipeline)
        var all = [Float(W), Float(H), Float(glass.at[0]), Float(glass.at[1]), Float(frame[2]), Float(max(W, H)) / 1920, glass.title ? 1 : 0, 0]
        let shards = shatterTable(glass.shards), poses = shatterTable(glass.poses)
        encoder.setVertexBuffer(shards, offset: 0, index: 0); encoder.setFragmentBuffer(shards, offset: 0, index: 0)
        encoder.setVertexBuffer(poses, offset: Int(frame[0]) * 64, index: 1); encoder.setFragmentBuffer(poses, offset: Int(frame[0]) * 64, index: 1)
        encoder.setVertexBytes(&all, length: 32, index: 2); encoder.setFragmentBytes(&all, length: 32, index: 2)
        encoder.setFragmentTexture(source, index: 0)
        if frame[1] > 0 { encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 18, instanceCount: Int(frame[1])) }
        encoder.endEncoding()
    }
}

// Written in light (light_writing.py holds the maths and says what each number is; the preview's LIGHT shaders in
// playback.ts are the same). First, once for a title: when the pen reaches each pixel, the nearest stroke winning by its
// depth. Then each frame: the light in the air, added up from the strokes just written, the pen and its sparks; and the
// letters under it, still hot where they are new.
let lightSource = """
#include <metal_stdlib>
using namespace metal;
constant float3 HOT = float3(1.0, 0.96, 0.86), GOLD = float3(1.0, 0.74, 0.32), EMBER = float3(1.0, 0.42, 0.10);
constant float TRAIL = 0.24, COOL = 0.36, BURN = 0.10, SOFT = 0.3, FALL = 420.0, DRAG = 2.2;
struct Clock { float2 frame; float t, tall, unit, end, after, leaving; };
struct Lit { float4 position [[position]]; float2 p; uint row [[flat]]; };
float lasting(constant Clock &all) { return 1.0 - smoothstep(all.end, all.end + all.after, all.t); }
float4 placed(float2 p, float2 frame) { return float4(2.0 * p.x / frame.x - 1.0, 2.0 * p.y / frame.y - 1.0, 0.0, 1.0); }  // Core Image keeps the top row last.
float erfish(float x) {
    float a = abs(x), v = 1.0 + a * (0.278393 + a * (0.230389 + a * (0.000972 + a * 0.078108)));
    return sign(x) * (1.0 - 1.0 / (v * v * v * v));
}
float2 corner(uint n) { return float2(n % 2, n / 2); }
// A box round what `one` lights, `room` beyond its stroke; nothing when it lights nothing.
vertex Lit arrivalPoint(uint n [[vertex_id]], uint one [[instance_id]], constant float4 *rows [[buffer(0)]], constant Clock &all [[buffer(2)]]) {
    float4 line = rows[2 * one]; float room = rows[2 * one + 1].z + 0.5 * all.tall + 1.0;
    Lit out;
    out.p = mix(min(line.xy, line.zw) - room, max(line.xy, line.zw) + room, corner(n));
    out.position = placed(out.p, all.frame); out.row = one;
    return out;
}
struct Arrived { float2 when [[color(0)]]; float key [[depth(any)]]; };
fragment Arrived arrivalDrawn(Lit in [[stage_in]], constant float4 *rows [[buffer(0)]], constant Clock &all [[buffer(2)]]) {
    float4 line = rows[2 * in.row], more = rows[2 * in.row + 1];
    float2 e = line.zw - line.xy;
    float along = clamp(dot(in.p - line.xy, e) / max(dot(e, e), 1e-6), 0.0, 1.0);
    float far = distance(in.p, line.xy + e * along), reach = 0.5 * all.tall, when = mix(more.x, more.y, along);
    if (far >= more.z + reach) discard_fragment();
    Arrived out;
    out.when = float2(when, clamp((far - more.z) / reach, 0.0, 1.0));
    out.key = far < more.z ? 0.5 * when / max(all.end, 1e-6) : 0.5 + 0.5 * far / (more.z + reach);
    return out;
}
float nibOf(float4 more, constant Clock &all) { return all.t < more.x ? 0.0 : all.t < more.y ? 1.0 : more.w > 0.5 ? exp(-(all.t - more.y) / 0.07) * lasting(all) : 0.0; }
float2 reached(float4 line, float4 more, float t) { return mix(line.xy, line.zw, more.y > more.x ? clamp((t - more.x) / (more.y - more.x), 0.0, 1.0) : 1.0); }
vertex Lit glowPoint(uint n [[vertex_id]], uint one [[instance_id]], constant float4 *rows [[buffer(0)]], constant Clock &all [[buffer(2)]]) {
    float4 line = rows[2 * one], more = rows[2 * one + 1];
    float warm = exp(-max(0.0, all.t - more.y) / TRAIL) * lasting(all), nib = nibOf(more, all);
    float2 to = reached(line, more, all.t);
    float room = nib > 0.01 ? 1.4 * all.tall : 0.72 * all.tall + more.z;
    Lit out;
    out.p = mix(min(line.xy, to) - room, max(line.xy, to) + room, corner(n));
    out.position = all.t < more.x || max(warm, nib) <= 0.01 ? float4(2.0, 2.0, 0.0, 1.0) : placed(out.p, all.frame);
    out.row = one;
    return out;
}
fragment float4 glowDrawn(Lit in [[stage_in]], constant float4 *rows [[buffer(0)]], constant Clock &all [[buffer(2)]]) {
    float4 line = rows[2 * in.row], more = rows[2 * in.row + 1];
    float2 to = reached(line, more, all.t), e = to - line.xy;
    float len = length(e); float2 u = len > 1e-4 ? e / len : float2(1.0, 0.0), q = in.p - line.xy;
    float s = dot(q, u), d = q.y * u.x - q.x * u.y, tight = 1.5 * more.z + all.unit, wide = 0.30 * all.tall;
    float warm = exp(-max(0.0, all.t - more.y) / TRAIL) * lasting(all);
    float3 light = GOLD * (0.8 * warm * exp(-d * d / (tight * tight)) * 0.5 * (erfish(s / tight) - erfish((s - len) / tight)))
                 + EMBER * (0.34 * warm * exp(-d * d / (wide * wide)) * 0.5 * (erfish(s / wide) - erfish((s - len) / wide)));
    float nib = nibOf(more, all);
    if (nib > 0.01) {
        float2 o = in.p - to; float d2 = dot(o, o), core = 1.4 * more.z + all.unit, thin = 1.1 * all.unit;
        float rays = exp(-abs(o.x) / (0.32 * all.tall) - o.y * o.y / (thin * thin)) + exp(-abs(o.y) / (0.11 * all.tall) - o.x * o.x / (thin * thin));
        light += nib * (HOT * (2.2 * exp(-d2 / (core * core)) + 1.1 * rays) + GOLD * 0.65 * exp(-sqrt(d2) / (0.168 * all.tall)));
    }
    return float4(light, 0.0);
}
struct Spark { float2 at, u; float len, shine; float3 colour; };
Spark sparkAt(float4 from, float4 more, constant Clock &all) {
    float age = all.t - more.x, slow = exp(-DRAG * age), q = clamp(age / more.y, 0.0, 1.0);
    float2 v = from.zw * slow + float2(0.0, FALL * all.unit * age);
    Spark s;
    s.at = from.xy + from.zw * (1.0 - slow) / DRAG + float2(0.0, 0.5 * FALL * all.unit * age * age);
    float fast = length(v);
    s.u = fast > 1e-3 ? v / fast : float2(1.0, 0.0); s.len = min(0.02 * fast, 9.0 * all.unit);
    s.shine = age < 0.0 || age >= more.y ? 0.0 : pow(1.0 - q, 1.3) * (0.75 + 0.25 * sin(age * 40.0 + more.w * 20.0)) * 1.5 * lasting(all);
    s.colour = mix(GOLD, HOT, more.w * (1.0 - q));
    return s;
}
vertex Lit sparkPoint(uint n [[vertex_id]], uint one [[instance_id]], constant float4 *rows [[buffer(0)]], constant Clock &all [[buffer(2)]]) {
    float4 more = rows[2 * one + 1];
    Spark s = sparkAt(rows[2 * one], more, all);
    Lit out;
    out.p = s.at + (corner(n) * 2.0 - 1.0) * (9.0 * more.z + s.len);
    out.position = s.shine <= 0.0 ? float4(2.0, 2.0, 0.0, 1.0) : placed(out.p, all.frame);
    out.row = one;
    return out;
}
fragment float4 sparkDrawn(Lit in [[stage_in]], constant float4 *rows [[buffer(0)]], constant Clock &all [[buffer(2)]]) {
    float4 more = rows[2 * in.row + 1];
    Spark s = sparkAt(rows[2 * in.row], more, all);
    float2 o = in.p - s.at; float a = max(abs(dot(o, s.u)) - 0.5 * s.len, 0.0), d = o.y * s.u.x - o.x * s.u.y;
    float d2 = (a * a + d * d) / (more.z * more.z);
    return float4(s.colour * s.shine * (exp(-d2) + 0.16 * exp(-d2 / 14.0)), 0.0);
}
vertex Lit wholePoint(uint n [[vertex_id]], constant Clock &all [[buffer(2)]]) {
    Lit out; out.p = corner(n) * all.frame; out.position = placed(out.p, all.frame); out.row = 0;
    return out;
}
fragment float4 writtenDrawn(Lit in [[stage_in]], constant Clock &all [[buffer(2)]], texture2d<float> picture [[texture(0)]],
                             texture2d<float> arrival [[texture(1)]], texture2d<float> air [[texture(2)]]) {
    uint2 at = uint2(in.position.xy);
    float4 c = picture.read(at); float2 when = arrival.read(at).xy;
    float age = all.t - when.x, since = max(age, 0.0), last = lasting(all), cover, heat;
    if (all.leaving > 0.5) { cover = age < 0.0 ? 1.0 : exp(-since / BURN) * last; heat = age < 0.0 ? 0.0 : 1.0 - exp(-since / 0.03); }
    else { cover = smoothstep(-0.012, 0.012 + SOFT * min(1.0, 5.0 * when.y), age); heat = exp(-since / COOL) * last; }
    float3 own = c.a > 0.0 ? c.rgb / c.a : float3(0.0);
    float amount = heat * smoothstep(0.12, 0.5, max(own.r, max(own.g, own.b)));
    float3 hot = all.leaving > 0.5 ? mix(EMBER, HOT, exp(-since / BURN)) : mix(GOLD, HOT, smoothstep(0.45, 0.95, heat));
    float3 rgb = mix(own, hot, amount), light = 1.0 - exp(-air.read(at).rgb);
    float seen = max(light.r, max(light.g, light.b)), alpha = c.a * cover;
    return float4(light + rgb * alpha * (1.0 - seen), seen + alpha * (1.0 - seen));
}
"""
struct LightPipelines { let arrival, glow, sparks, whole: MTLRenderPipelineState; let nearest: MTLDepthStencilState }
let lightPipelines: LightPipelines = {
    do {
        let library = try device.makeLibrary(source: lightSource, options: nil)
        func made(_ vertex: String, _ fragment: String, _ format: MTLPixelFormat, depth: Bool = false, adding: Bool = false) throws -> MTLRenderPipelineState {
            let description = MTLRenderPipelineDescriptor()
            description.vertexFunction = library.makeFunction(name: vertex)
            description.fragmentFunction = library.makeFunction(name: fragment)
            description.colorAttachments[0].pixelFormat = format
            if depth { description.depthAttachmentPixelFormat = .depth32Float }
            if adding {
                description.colorAttachments[0].isBlendingEnabled = true
                description.colorAttachments[0].destinationRGBBlendFactor = .one; description.colorAttachments[0].destinationAlphaBlendFactor = .one
            }
            return try device.makeRenderPipelineState(descriptor: description)
        }
        let depth = MTLDepthStencilDescriptor()
        depth.depthCompareFunction = .less; depth.isDepthWriteEnabled = true
        return LightPipelines(arrival: try made("arrivalPoint", "arrivalDrawn", .rg32Float, depth: true), glow: try made("glowPoint", "glowDrawn", .rgba16Float, adding: true),
                              sparks: try made("sparkPoint", "sparkDrawn", .rgba16Float, adding: true), whole: try made("wholePoint", "writtenDrawn", .rgba16Float),
                              nearest: device.makeDepthStencilState(descriptor: depth)!)
    } catch { fail("Could not build the light shaders: \(error)") }
}()
var lightArrivals: [String: MTLTexture] = [:]  // When the pen reaches each pixel, for the titles on now.

/// `picture`, a title, being written in light at one moment.
func writtenInLight(_ picture: CIImage, _ table: LightTable, _ t: Double) -> CIImage {
    let whole = picture.cropped(to: frameRect)
    return keptTexture { texture, commands in
        func canvas(_ format: MTLPixelFormat) -> MTLTexture {
            let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: W, height: H, mipmapped: false)
            description.usage = format == .depth32Float ? .renderTarget : [.shaderRead, .shaderWrite, .renderTarget]
            description.storageMode = .private
            guard let made = device.makeTexture(descriptor: description) else { fail("Could not write in light on the GPU") }
            return made
        }
        func pass(_ target: MTLTexture, clear: MTLClearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0), depth: MTLTexture? = nil, _ draw: (MTLRenderCommandEncoder) -> Void) {
            let description = MTLRenderPassDescriptor()
            description.colorAttachments[0].texture = target
            description.colorAttachments[0].loadAction = .clear
            description.colorAttachments[0].clearColor = clear
            description.colorAttachments[0].storeAction = .store
            if let depth { description.depthAttachment.texture = depth; description.depthAttachment.loadAction = .clear; description.depthAttachment.clearDepth = 1; description.depthAttachment.storeAction = .dontCare }
            guard let encoder = commands.makeRenderCommandEncoder(descriptor: description) else { fail("Could not write in light on the GPU") }
            var all = [Float(W), Float(H), Float(t), Float(table.tall), Float(table.unit), Float(table.end), Float(table.after), table.leaving ? 1 : 0]
            encoder.setVertexBytes(&all, length: 32, index: 2); encoder.setFragmentBytes(&all, length: 32, index: 2)
            draw(encoder)
            encoder.endEncoding()
        }
        func rows(_ encoder: MTLRenderCommandEncoder, _ path: String, _ count: Int, _ pipeline: MTLRenderPipelineState) {
            guard count > 0 else { return }
            encoder.setRenderPipelineState(pipeline)
            let buffer = shatterTable(path)
            encoder.setVertexBuffer(buffer, offset: 0, index: 0); encoder.setFragmentBuffer(buffer, offset: 0, index: 0)
            encoder.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: count)
        }
        if lightArrivals[table.strokes] == nil {
            if lightArrivals.count >= 6 { lightArrivals.removeAll() }
            let arrival = canvas(.rg32Float)
            pass(arrival, clear: MTLClearColor(red: table.end, green: 1, blue: 0, alpha: 0), depth: canvas(.depth32Float)) { encoder in
                encoder.setDepthStencilState(lightPipelines.nearest)
                rows(encoder, table.strokes, table.counts[0], lightPipelines.arrival)
            }
            lightArrivals[table.strokes] = arrival
        }
        let source = canvas(.rgba16Float), air = canvas(.rgba16Float)
        context.render(whole, to: source, commandBuffer: commands, bounds: frameRect, colorSpace: CGColorSpaceCreateDeviceRGB())
        pass(air) { encoder in
            rows(encoder, table.strokes, table.counts[0], lightPipelines.glow)
            rows(encoder, table.sparks, table.counts[1], lightPipelines.sparks)
        }
        pass(texture) { encoder in
            encoder.setRenderPipelineState(lightPipelines.whole)
            for (index, read) in [source, lightArrivals[table.strokes]!, air].enumerated() { encoder.setFragmentTexture(read, index: index) }
            encoder.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4)
        }
    }
}

// Looks written once for the preview and for here, in frontend/src/editor/*.glsl: these lines and look-helpers.glsl before
// one make it Metal.
let lookBefore = """
#include <metal_stdlib>
using namespace metal;
#define vec2 float2
#define vec3 float3
#define vec4 float4
#define uvec2 uint2
#define TEX texture2d<float>
#define OUT(T) thread T &
#define SPOT(uv) float2((uv).x, 1.0 - (uv).y)
constexpr sampler magicSampler(filter::linear, address::clamp_to_edge);
#define SEE(from, uv) from.sample(magicSampler, uv)
#define WORDS(from, uv) from.sample(magicSampler, uv)
"""
/// The look in a file, ready to be compiled with what comes `after` it.
func lookLibrary(_ path: String, _ after: String) -> MTLLibrary {
    let helpers = URL(fileURLWithPath: path).deletingLastPathComponent().appendingPathComponent("look-helpers.glsl").path
    guard let shared = try? String(contentsOfFile: helpers, encoding: .utf8), let look = try? String(contentsOfFile: path, encoding: .utf8) else { fail("Could not read \(path)") }
    do { return try device.makeLibrary(source: [lookBefore, shared, look, after].joined(separator: "\n"), options: nil) } catch { fail("Could not build \(path): \(error)") }
}

// Liquid gold, lightning and flowers (title_magic.py): title-magic.glsl.
let magicAfter = """
struct Laid { float4 position [[position]]; float2 p; uint row [[flat]]; };
#define SETTINGS allOf(set[0], set[1], set[2], set[3], set[4], set[5])
float4 laidAt(float2 p, float2 frame) { return float4(2.0 * p.x / frame.x - 1.0, 2.0 * p.y / frame.y - 1.0, 0.0, 1.0); }  // Core Image keeps the top row last.
vertex Laid bitPoint(uint n [[vertex_id]], uint one [[instance_id]], constant float4 *rows [[buffer(0)]], constant float4 *set [[buffer(1)]]) {
    All all = SETTINGS;
    float3 at = bitAt(all, rows[3 * one], rows[3 * one + 1], rows[3 * one + 2], float2(n % 2, n / 2));
    Laid out;
    out.p = at.xy; out.row = one;
    out.position = at.z > 0.5 ? laidAt(at.xy, all.frame) : float4(2.0, 2.0, 0.0, 1.0);
    return out;
}
fragment float4 bitShown(Laid in [[stage_in]], constant float4 *rows [[buffer(0)]], constant float4 *set [[buffer(1)]], texture2d<float> field [[texture(1)]]) {
    return bitDrawn(SETTINGS, rows[3 * in.row], rows[3 * in.row + 1], rows[3 * in.row + 2], in.p, field);
}
vertex Laid wholeFrame(uint n [[vertex_id]], constant float4 *set [[buffer(1)]]) {
    Laid out;
    out.p = float2(n % 2, n / 2) * set[0].xy; out.position = laidAt(out.p, set[0].xy); out.row = 0;
    return out;
}
fragment float4 litShown(Laid in [[stage_in]], constant float4 *set [[buffer(1)]], texture2d<float> words [[texture(0)]], texture2d<float> field [[texture(1)]], texture2d<float> air [[texture(2)]]) {
    return lit(SETTINGS, in.p, words, field, air);
}
fragment float4 softShown(Laid in [[stage_in]], constant float4 *set [[buffer(1)]], texture2d<float> from [[texture(0)]]) {
    return softened(from, SPOT(in.p / set[0].xy), set[5].zw);
}
fragment float4 titleShown(Laid in [[stage_in]], constant float4 *set [[buffer(1)]], texture2d<float> words [[texture(0)]], texture2d<float> field [[texture(1)]],
                           texture2d<float> air [[texture(2)]], texture2d<float> near [[texture(3)]], texture2d<float> wide [[texture(4)]]) {
    return finished(SETTINGS, in.p, words, field, air, near, wide);
}
"""
struct MagicPipelines { let bits, lit, soft, title: MTLRenderPipelineState }
var magicPipelines: MagicPipelines?
func magicMade(_ path: String) -> MagicPipelines {
    if let made = magicPipelines { return made }
    let library = lookLibrary(path, magicAfter)
    do {
        func made(_ vertex: String, _ fragment: String, over: Bool = false) throws -> MTLRenderPipelineState {
            let description = MTLRenderPipelineDescriptor()
            description.vertexFunction = library.makeFunction(name: vertex)
            description.fragmentFunction = library.makeFunction(name: fragment)
            description.colorAttachments[0].pixelFormat = .rgba16Float
            if over {
                description.colorAttachments[0].isBlendingEnabled = true
                description.colorAttachments[0].destinationRGBBlendFactor = .oneMinusSourceAlpha; description.colorAttachments[0].destinationAlphaBlendFactor = .oneMinusSourceAlpha
            }
            return try device.makeRenderPipelineState(descriptor: description)
        }
        let all = MagicPipelines(bits: try made("bitPoint", "bitShown", over: true), lit: try made("wholeFrame", "litShown"), soft: try made("wholeFrame", "softShown"), title: try made("wholeFrame", "titleShown"))
        magicPipelines = all
        return all
    } catch { fail("Could not build the title shaders: \(error)") }
}
var magicFields: [String: MTLTexture] = [:]
func magicField(_ table: MagicTable) -> MTLTexture {
    if let kept = magicFields[table.field] { return kept }
    let (width, height) = (table.size[0], table.size[1])
    let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Float, width: width, height: height, mipmapped: false)
    description.usage = .shaderRead
    guard let data = FileManager.default.contents(atPath: table.field), data.count == width * height * 8, let texture = device.makeTexture(descriptor: description) else { fail("Could not read \(table.field)") }
    data.withUnsafeBytes { texture.replace(region: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0, withBytes: $0.baseAddress!, bytesPerRow: width * 8) }
    if magicFields.count >= 8 { magicFields.removeAll() }
    magicFields[table.field] = texture
    return texture
}

/// `picture`, a title, made of gold, lightning or flowers at one moment.
func magicPicture(_ picture: CIImage, _ magic: Magic, _ frame: [Double]) -> CIImage {
    let whole = picture.cropped(to: frameRect), table = magic.tables[Int(frame[0])], pipelines = magicMade(magic.shader), field = magicField(table)
    let glows = table.set[8] < 1.5, tall = table.set[4]
    return keptTexture { texture, commands in
        func canvas(_ share: Int = 1) -> MTLTexture {
            let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Float, width: max(1, W / share), height: max(1, H / share), mipmapped: false)
            description.usage = [.shaderRead, .shaderWrite, .renderTarget]
            description.storageMode = .private
            guard let made = device.makeTexture(descriptor: description) else { fail("Could not draw the title on the GPU") }
            return made
        }
        func pass(_ target: MTLTexture, stage: Double = 0, step: (Double, Double) = (0, 0), clear: Bool = true, _ pipeline: MTLRenderPipelineState, _ textures: [MTLTexture], bits: Bool = false) {
            let description = MTLRenderPassDescriptor()
            description.colorAttachments[0].texture = target
            description.colorAttachments[0].loadAction = clear ? .clear : .load
            description.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
            description.colorAttachments[0].storeAction = .store
            guard let encoder = commands.makeRenderCommandEncoder(descriptor: description) else { fail("Could not draw the title on the GPU") }
            var set = table.set.map(Float.init) + [Float(stage), Float(W) / Float(target.width), Float(step.0), Float(step.1)]
            set[2] = Float(frame[1])
            encoder.setRenderPipelineState(pipeline)
            encoder.setVertexBytes(&set, length: set.count * 4, index: 1); encoder.setFragmentBytes(&set, length: set.count * 4, index: 1)
            for (index, read) in textures.enumerated() { encoder.setFragmentTexture(read, index: index) }
            if bits {
                let rows = shatterTable(table.bits)
                encoder.setVertexBuffer(rows, offset: 0, index: 0); encoder.setFragmentBuffer(rows, offset: 0, index: 0)
            }
            encoder.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: bits ? max(1, table.count) : 1)
            encoder.endEncoding()
        }
        let source = canvas(), air = canvas()
        context.render(whole, to: source, commandBuffer: commands, bounds: frameRect, colorSpace: CGColorSpaceCreateDeviceRGB())
        pass(air, stage: 0, pipelines.bits, [source, field], bits: true)
        if !glows { pass(air, stage: 1, clear: false, pipelines.bits, [source, field], bits: true) }
        var near = air, wide = air
        if glows {
            let small = canvas(4), other = canvas(4), smaller = canvas(8), last = canvas(8)
            let close = 0.13 * tall, away = 0.62 * tall
            pass(small, pipelines.lit, [source, field, air])
            pass(other, step: (close / Double(W), 0), pipelines.soft, [small])
            pass(small, step: (0, close / Double(H)), pipelines.soft, [other])
            pass(smaller, step: (away / Double(W), 0), pipelines.soft, [small])
            pass(last, step: (0, away / Double(H)), pipelines.soft, [smaller])
            near = small; wide = last
        }
        pass(texture, pipelines.title, [source, field, air, near, wide])
    }
}

// A portal of sparks between two clips (portal.glsl), or a dream wave (dream.glsl).
let portalAfter = """
struct Laid { float4 position [[position]]; float2 p; float one [[flat]]; };
#define DOOR doorOf(set[0], set[1], set[2])
float4 laidAt(float2 p, float2 frame) { return float4(2.0 * p.x / frame.x - 1.0, 2.0 * p.y / frame.y - 1.0, 0.0, 1.0); }  // Core Image keeps the top row last.
vertex Laid sparkPoint(uint n [[vertex_id]], uint one [[instance_id]], constant float4 *set [[buffer(0)]]) {
    float3 at = sparkCorner(DOOR, float(one), float2(n % 2, n / 2));
    Laid out;
    out.p = at.xy; out.one = float(one);
    out.position = at.z > 0.5 ? laidAt(at.xy, set[0].xy) : float4(2.0, 2.0, 0.0, 1.0);
    return out;
}
fragment float4 sparkShown(Laid in [[stage_in]], constant float4 *set [[buffer(0)]]) { return sparkDrawn(DOOR, in.one, in.p); }
vertex Laid doorPoint(uint n [[vertex_id]], constant float4 *set [[buffer(0)]]) {
    Laid out;
    out.p = float2(n % 2, n / 2) * set[0].xy; out.position = laidAt(out.p, set[0].xy); out.one = 0.0;
    return out;
}
fragment float4 doorShown(Laid in [[stage_in]], constant float4 *set [[buffer(0)]], texture2d<float> before [[texture(0)]], texture2d<float> after [[texture(1)]], texture2d<float> air [[texture(2)]]) {
    return portal(DOOR, in.p, before, after, air);
}
"""
struct PortalPipelines { let sparks, whole: MTLRenderPipelineState }
var portalPipelines: [String: PortalPipelines] = [:]  // By the file of the look.
func portalMade(_ path: String) -> PortalPipelines {
    if let made = portalPipelines[path] { return made }
    let library = lookLibrary(path, portalAfter)
    func made(_ vertex: String, _ fragment: String, adds: Bool) -> MTLRenderPipelineState {
        let description = MTLRenderPipelineDescriptor()
        description.vertexFunction = library.makeFunction(name: vertex)
        description.fragmentFunction = library.makeFunction(name: fragment)
        description.colorAttachments[0].pixelFormat = .rgba16Float
        if adds {
            description.colorAttachments[0].isBlendingEnabled = true
            description.colorAttachments[0].destinationRGBBlendFactor = .one; description.colorAttachments[0].destinationAlphaBlendFactor = .one
        }
        do { return try device.makeRenderPipelineState(descriptor: description) } catch { fail("Could not build the portal shaders: \(error)") }
    }
    let all = PortalPipelines(sparks: made("sparkPoint", "sparkShown", adds: true), whole: made("doorPoint", "doorShown", adds: false))
    portalPipelines[path] = all
    return all
}

/// The frame `q` of the way from the clip before to the clip after, through a portal.
func portalPicture(_ before: CIImage, _ after: CIImage, _ portal: Portal, _ q: Double) -> CIImage {
    let pipelines = portalMade(portal.shader)
    return keptTexture { texture, commands in
        func canvas() -> MTLTexture {
            let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba16Float, width: W, height: H, mipmapped: false)
            description.usage = [.shaderRead, .shaderWrite, .renderTarget]
            description.storageMode = .private
            guard let made = device.makeTexture(descriptor: description) else { fail("Could not draw the portal on the GPU") }
            return made
        }
        let old = canvas(), next = canvas(), air = canvas()
        for (picture, target) in [(before, old), (after, next)] {
            context.render(picture.cropped(to: frameRect), to: target, commandBuffer: commands, bounds: frameRect, colorSpace: CGColorSpaceCreateDeviceRGB())
        }
        var set = [Double(W), Double(H), q, portal.seconds, portal.side, 1, 0, 0, portal.color[0], portal.color[1], portal.color[2], 0].map(Float.init)
        for (target, pipeline, count) in [(air, pipelines.sparks, portal.sparks), (texture, pipelines.whole, 1)] {
            let description = MTLRenderPassDescriptor()
            description.colorAttachments[0].texture = target
            description.colorAttachments[0].loadAction = .clear
            description.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
            description.colorAttachments[0].storeAction = .store
            guard let encoder = commands.makeRenderCommandEncoder(descriptor: description) else { fail("Could not draw the portal on the GPU") }
            encoder.setRenderPipelineState(pipeline)
            encoder.setVertexBytes(&set, length: set.count * 4, index: 0); encoder.setFragmentBytes(&set, length: set.count * 4, index: 0)
            if target === texture { for (index, read) in [old, next, air].enumerated() { encoder.setFragmentTexture(read, index: index) } }
            if count > 0 { encoder.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: count) }
            encoder.endEncoding()
        }
    }
}

/// One state's layers (16 numbers each) and segments drawn by the stroke kernel into a frame-sized texture.
func strokeLayers(_ layers: [Double], _ segments: [Double]) -> CIImage {
    return keptTexture { texture, commands in
        guard let encoder = commands.makeComputeCommandEncoder() else { fail("Could not draw strokes on the GPU") }
        encoder.setComputePipelineState(strokePipeline)
        encoder.setTexture(texture, index: 0)
        let layerData = (layers.isEmpty ? [0, 0, 0, 0] : layers).map { Float($0) }
        let segmentData = (segments.isEmpty ? [0, 0, 0, 0] : segments).map { Float($0) }
        encoder.setBytes(layerData, length: layerData.count * 4, index: 0)
        encoder.setBuffer(device.makeBuffer(bytes: segmentData, length: segmentData.count * 4), offset: 0, index: 1)
        var count = UInt32(layers.count / 16)
        encoder.setBytes(&count, length: 4, index: 2)
        let group = MTLSize(width: 16, height: 16, depth: 1)
        encoder.dispatchThreadgroups(MTLSize(width: (W + 15) / 16, height: (H + 15) / 16, depth: 1), threadsPerThreadgroup: group)
        encoder.endEncoding()
    }
}

func strokePicture(_ index: Int, _ strokes: Strokes, _ state: Int, at frame: Int) -> CIImage {
    if let kept = strokePictures[index], kept.state == state { return kept.picture }
    // A frame-sized texture each: those of graphics already over are let go.
    strokePictures = strokePictures.filter { plan.items[$0.key].start + plan.items[$0.key].frames > frame }
    let read = { (path: String) -> CIImage in
        guard let picture = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.colorSpace: NSNull()]) else { fail("Could not read \(path)") }
        return picture
    }
    let now = strokes.states[min(state, strokes.states.count - 1)]
    var canvas = CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: frameRect)
    if let hole = now.hole, now.shade > 0 {  // A spotlight's shade: the frame bar the light's ellipse, softened.
        let shape = strokeLayers([2, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0] + hole, [])
        canvas = weighted(boxGaussian(shape, strokes.holeBlur ?? 2), now.shade)
    }
    canvas = strokeLayers(now.layers, now.segments).composited(over: canvas)
    if let words = strokes.words, now.label > 0 {
        if strokeWords[index] == nil {
            strokeWords[index] = assLaid(words, on: CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: frameRect))
        }
        canvas = weighted(strokeWords[index]!, now.label).composited(over: canvas)
    }
    canvas = canvas.cropped(to: frameRect)
    for radius in strokes.glow ?? [] {
        canvas = canvas.composited(over: boxGaussian(canvas, radius)).cropped(to: frameRect)
    }
    if let radii = strokes.shadow {  // As chart_graphics.shadowed (laidSprites lays the same).
        let grown = canvas.applyingFilter("CIMorphologyMaximum", parameters: [kCIInputRadiusKey: 1])
        let tight = grown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: radii[0]]).cropped(to: frameRect)
        let soft = canvas.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: radii[1]]).cropped(to: frameRect)
        canvas = canvas.composited(over: shadeKernel.apply(extent: frameRect, arguments: [tight, soft])!)
    }
    if let boardPath = strokes.board {
        if strokeBoards[index] == nil { strokeBoards[index] = (strokes.chalk.map(read), read(boardPath)) }
        let (grain, board) = strokeBoards[index]!
        if let grain = grain { canvas = chalkKernel.apply(extent: frameRect, arguments: [canvas, grain])! }
        canvas = canvas.composited(over: board)
    }
    let finished = canvas.cropped(to: frameRect)
    let kept = keptTexture { texture, commands in
        context.render(finished, to: texture, commandBuffer: commands, bounds: frameRect, colorSpace: CGColorSpaceCreateDeviceRGB())
    }
    strokePictures[index] = (state, kept)
    return kept
}

// MARK: Stylised clip effects (gpu_fx.py): echo, mirror, zoom blur, tilt-shift, old film's marks and weave, signal
// damage, lens surface, colour splash, dreamy glow and tone grade, in clip_chain's order and in its working canvas's
// own whole pixels: the picture is fitted into the canvas, worked on, padded, worked on again, and posed as that canvas.
struct Fx: Decodable {
    struct Echo: Decodable { let smear: Bool; let decay: Double; let weights: [Double] }
    struct Mirror: Decodable { let mode: Int; let wedge: Double; let turn: Double }
    struct Tilt: Decodable { let sigma: Double; let focus: Double; let edge: Double; let saturation: Double }
    struct Marks: Decodable { let scratch: Double; let dust: Double; let weave: [Int] }
    struct Signal: Decodable { let shift: Int; let jitter: Int; let rate: Double; let lines: Double; let spacing: Int; let noise: Double; let vhs: Bool; let saturation: Double }
    struct Lens: Decodable { let dirt: Bool; let cell: Double; let across: Double; let down: Double; let middle: Double; let radius: Double; let shade: Double; let shift: Double; let inner: Double; let lift: Double }
    struct Splash: Decodable { let cb: Double; let cr: Double; let intensity: Double; let tolerance: Double; let softness: Double }
    struct Tone: Decodable { let duotone: Bool; let shadow: [Double]; let highlight: [Double]; let balance: Double; let intensity: Double }
    let canvas: [Int]
    let fit: [Int]
    let pad: [Int]
    let held: Int
    let film: Film?
    let echo: Echo?
    let mirror: Mirror?
    let zoom: ZoomBlur?
    let tilt: Tilt?
    let marks: Marks?
    let signal: Signal?
    let lens: Lens?
    let splash: Splash?
    let glow: Glow?
    let tone: Tone?
}

// Pixel (X, Y) in ffmpeg's terms (whole pixels, y down), and the centre of such a pixel in Core Image's.
let fxHelpers = """
vec2 fxPixel(vec2 p, float height) { return vec2(floor(p.x), height - 1.0 - floor(p.y)); }
vec2 fxAt(vec2 q, float height) { return vec2(q.x + 0.5, height - q.y - 0.5); }
vec3 fxStraight(vec4 c) { return c.a > 0.0 ? c.rgb / c.a : vec3(0.0); }

"""

// mirror_filters' halves: the left (or top) half flipped onto the other half, laid over it as ffmpeg's overlay lays it.
let mirrorHalfKernel = CIKernel(source: fxHelpers + """
kernel vec4 mirrorHalf(sampler s, vec2 size, float vertical) {
    vec2 q = fxPixel(destCoord(), size.y);
    vec4 own = sample(s, samplerTransform(s, fxAt(q, size.y)));
    vec2 from = q;
    if (vertical < 0.5) {
        if (q.x < size.x - floor(size.x / 2.0)) return own;
        from = vec2(size.x - 1.0 - q.x, q.y);
    } else {
        if (q.y < size.y - floor(size.y / 2.0)) return own;
        from = vec2(q.x, size.y - 1.0 - q.y);
    }
    vec4 over = sample(s, samplerTransform(s, fxAt(from, size.y)));
    return over + own * (1.0 - over.a);
}
""")!

// The kaleidoscope's remap: each pixel takes the one its angle folds back to in the first wedge (maps in whole pixels).
let kaleidoKernel = CIKernel(source: fxHelpers + """
kernel vec4 kaleido(sampler s, vec2 size, float wedge, float turn) {
    vec2 q = fxPixel(destCoord(), size.y);
    float W = size.x, H = size.y;
    float dx = ((q.x + 0.5) / W - 0.5) * W / H, dy = (q.y + 0.5) / H - 0.5;
    float a = atan(dy, dx) + turn + 25.132741228718345;
    float folded = a - wedge * floor(a / wedge);
    float angle = min(folded, wedge - folded) - turn;
    float r = sqrt(dx * dx + dy * dy);
    float x = floor(clamp((0.5 + r * cos(angle) * H / W) * W - 0.5, 0.0, W - 1.0));
    float y = floor(clamp((0.5 + r * sin(angle)) * H - 0.5, 0.0, H - 1.0));
    return sample(s, samplerTransform(s, fxAt(vec2(x, y), H)));
}
""")!

// tilt_shift_filters: maskedmerge of the picture and its blur through a smoothstep band (an 8-bit mask), then saturation.
let tiltKernel = CIColorKernel(source: fxHelpers + """
kernel vec4 tilt(__sample sharp, __sample blurred, float height, float focus, float edge, float saturation, float blurOn) {
    float y = height - 1.0 - floor(destCoord().y);
    float t = clamp((abs((y + 0.5) / height - focus) - edge) / (0.18 + edge), 0.0, 1.0);
    float m = blurOn > 0.5 ? floor(255.0 * t * t * (3.0 - 2.0 * t)) / 255.0 : 0.0;
    vec4 c = mix(sharp, blurred, m);
    vec3 straight = fxStraight(c);
    float luma = dot(straight, vec3(0.2126, 0.7152, 0.0722));
    straight = clamp(vec3(luma) + (straight - vec3(luma)) * saturation, 0.0, 1.0);
    return vec4(straight * c.a, c.a);
}
""")!

// old_film_filters' scratches (white, a pixel wide) and dust (black, 3 by 3), blended as drawbox does: straight colour,
// alpha kept.
let marksKernel = CIColorKernel(source: fxHelpers + """
kernel vec4 marks(__sample s, float height, vec3 scratchX, float scratch, vec3 dustX, vec3 dustY, float dust) {
    vec2 q = fxPixel(destCoord(), height);
    vec3 c = fxStraight(s);
    if (scratch > 0.0) {
        if (q.x == scratchX.x) c = c * (1.0 - scratch) + scratch;
        if (q.x == scratchX.y) c = c * (1.0 - scratch) + scratch;
        if (q.x == scratchX.z) c = c * (1.0 - scratch) + scratch;
    }
    if (dust > 0.0) {
        if (q.x >= dustX.x && q.x < dustX.x + 3.0 && q.y >= dustY.x && q.y < dustY.x + 3.0) c *= 1.0 - dust;
        if (q.x >= dustX.y && q.x < dustX.y + 3.0 && q.y >= dustY.y && q.y < dustY.y + 3.0) c *= 1.0 - dust;
        if (q.x >= dustX.z && q.x < dustX.z + 3.0 && q.y >= dustY.z && q.y < dustY.z + 3.0) c *= 1.0 - dust;
    }
    return vec4(c * s.a, s.a);
}
""")!

// signal_damage_filters' rgbashift: red from `shift` to the left, blue from the right, edges smeared.
let shiftKernel = CIKernel(source: fxHelpers + """
kernel vec4 rgbShift(sampler s, vec2 size, float shift) {
    vec2 q = fxPixel(destCoord(), size.y);
    vec4 own = sample(s, samplerTransform(s, fxAt(q, size.y)));
    vec4 left = sample(s, samplerTransform(s, fxAt(vec2(clamp(q.x - shift, 0.0, size.x - 1.0), q.y), size.y)));
    vec4 right = sample(s, samplerTransform(s, fxAt(vec2(clamp(q.x + shift, 0.0, size.x - 1.0), q.y), size.y)));
    vec3 c = fxStraight(own);
    c.r = fxStraight(left).r;
    c.b = fxStraight(right).b;
    return vec4(c * own.a, own.a);
}
""")!

// drawgrid=w=iw:h=spacing:t=1: every `spacing`th row from the top and the first column, darkened.
let linesKernel = CIColorKernel(source: fxHelpers + """
kernel vec4 scanlines(__sample s, float height, float spacing, float amount) {
    vec2 q = fxPixel(destCoord(), height);
    if (q.x > 0.5 && q.y - spacing * floor(q.y / spacing) > 0.5) return s;
    return vec4(s.rgb * (1.0 - amount), s.a);
}
""")!

// eq=saturation, which works in YUV (BT.601 weights): the VHS look's faded colour.
let saturateKernel = CIColorKernel(source: fxHelpers + """
kernel vec4 saturate601(__sample s, float amount) {
    vec3 c = fxStraight(s);
    float luma = dot(c, vec3(0.299, 0.587, 0.114));
    c = clamp(vec3(luma) + (c - vec3(luma)) * amount, 0.0, 1.0);
    return vec4(c * s.a, s.a);
}
""")!

// lens_surface_filters: a grid of spots, each row's and column's shifted by a sine; raindrops bend the picture inside
// them (geq's bilinear read) and brighten their rim, dirt darkens inside.
let lensKernel = CIKernel(source: fxHelpers + """
kernel vec4 lens(sampler s, vec2 size, vec4 grid, vec4 drop, float dirt) {
    vec2 q = fxPixel(destCoord(), size.y);
    float cell = grid.x;
    float ax = q.x + sin(floor(q.y / cell) * 12.37) * grid.y;
    float ay = q.y + sin(floor(q.x / cell) * 7.91) * grid.z;
    float dx = ax - cell * floor(ax / cell) - grid.w;
    float dy = ay - cell * floor(ay / cell) - grid.w;
    float d = sqrt(dx * dx + dy * dy);
    float inside = d < drop.x ? 1.0 : 0.0;
    vec4 own = sample(s, samplerTransform(s, fxAt(q, size.y)));
    if (dirt > 0.5) {
        return vec4(fxStraight(own) * (inside > 0.5 ? drop.y : 1.0) * own.a, own.a);
    }
    float sx = clamp(q.x + dx / max(d, 1.0) * drop.y * inside, 0.0, size.x - 1.0);
    float sy = clamp(q.y + dy / max(d, 1.0) * drop.y * inside, 0.0, size.y - 1.0);
    vec3 c = fxStraight(sample(s, samplerTransform(s, vec2(sx + 0.5, size.y - sy - 0.5))));
    float edge = (d >= drop.z && d <= drop.x) ? 1.0 : 0.0;
    c = clamp(c + edge * drop.w * vec3(1.0, 1.0, 1.2), 0.0, 1.0);
    return vec4(c * own.a, own.a);
}
""")!

// colour_splash_filters: everything away from one colour's chroma fades to grey.
let splashKernel = CIColorKernel(source: fxHelpers + """
kernel vec4 splash(__sample s, vec2 target, vec3 amount) {
    vec3 c = fxStraight(s);
    float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
    vec2 chroma = vec2((c.b - luma) / 1.8556, (c.r - luma) / 1.5748);
    float fade = amount.x * clamp((distance(chroma, target) - amount.y) / amount.z, 0.0, 1.0);
    c = c * (1.0 - fade) + luma * fade;
    return vec4(clamp(c, 0.0, 1.0) * s.a, s.a);
}
""")!

// tone_grade_filters: duotone (own colour mixed with a ramp from shadow to highlight by brightness) or split-tone (the
// shadows and highlights each pulled towards their own colour).
let toneKernel = CIColorKernel(source: fxHelpers + """
kernel vec4 tone(__sample s, vec3 shadow, vec3 highlight, vec3 settings) {
    vec3 c = fxStraight(s);
    float t = clamp(dot(c, vec3(0.2126, 0.7152, 0.0722)) + settings.x, 0.0, 1.0);
    float k = settings.y;
    if (settings.z > 0.5) {
        c = c * (1.0 - k) + k * (shadow + (highlight - shadow) * t);
    } else {
        c = c + k * ((shadow - 0.5) * 0.55 * (1.0 - t) * (1.0 - t) + (highlight - 0.5) * 0.55 * t * t);
    }
    return vec4(clamp(c, 0.0, 1.0) * s.a, s.a);
}
""")!

let fxQueue = device.makeCommandQueue()

/// A picture drawn once into its own texture on the GPU and kept there (an echo's earlier frames, a smear's last).
func keptPicture(_ image: CIImage) -> CIImage {
    let e = image.extent.integral
    let description = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .rgba8Unorm, width: Int(e.width), height: Int(e.height), mipmapped: false)
    description.usage = [.shaderRead, .shaderWrite, .renderTarget]
    description.storageMode = .private
    guard let texture = device.makeTexture(descriptor: description), let commands = fxQueue?.makeCommandBuffer() else { fail("Could not keep an echo on the GPU") }
    let bounds = CGRect(x: 0, y: 0, width: e.width, height: e.height)
    context.render(image.transformed(by: CGAffineTransform(translationX: -e.minX, y: -e.minY)), to: texture, commandBuffer: commands, bounds: bounds, colorSpace: CGColorSpaceCreateDeviceRGB())
    commands.commit()
    commands.waitUntilCompleted()
    guard let kept = CIImage(mtlTexture: texture, options: [.colorSpace: NSNull()]) else { fail("Could not read an echo back") }
    return kept.transformed(by: CGAffineTransform(translationX: e.minX, y: e.minY))
}

/// Each echoing clip's recent frames (newest last) and, for a smear, its last result.
var echoes: [Int: (last: Int, frames: [CIImage], output: CIImage)] = [:]

/// echo_filter at the timeline's rate, on the frames as read: tmix (its first frame standing in for those before the
/// stream starts, as tmix does) or lagfun (each channel the brighter of now and the last result faded by `decay`).
/// A clip met part way through (a window render) is warmed up on the frames before, as the export reads them all.
func echoFrame(_ index: Int, _ item: Item, _ echo: Fx.Echo, _ k: Int) -> CIImage? {
    let source = videos[index]!
    if let state = echoes[index], state.last == k { return state.output }
    var state: (last: Int, frames: [CIImage], output: CIImage)
    if let known = echoes[index], known.last == k - 1 {
        state = known
    } else {
        // How far back still shows: tmix's trails, or until a smear has faded below half a level.
        let reach = echo.smear ? Int((log(0.5 / 255) / log(max(echo.decay, 0.01))).rounded(.up)) : echo.weights.count - 1
        let from = max(0, k - reach)
        guard let first = source.frame(at: sourceTime(item, from)) else { return nil }
        let kept = keptPicture(first)
        state = (from, Array(repeating: kept, count: max(1, echo.weights.count)), kept)
        for j in stride(from: from + 1, to: k, by: 1) {
            guard let raw = source.frame(at: sourceTime(item, j)) else { break }
            state = echoStep(state, keptPicture(raw), echo, j)
        }
        if k == from { echoes[index] = state; return state.output }
    }
    guard let raw = source.frame(at: sourceTime(item, k)) else { return state.output }
    state = echoStep(state, keptPicture(raw), echo, k)
    echoes[index] = state
    return state.output
}

func echoStep(_ state: (last: Int, frames: [CIImage], output: CIImage), _ raw: CIImage, _ echo: Fx.Echo, _ k: Int) -> (last: Int, frames: [CIImage], output: CIImage) {
    if echo.smear {
        let faded = state.output.applyingFilter("CIColorMatrix", parameters: [
            "inputRVector": CIVector(x: CGFloat(echo.decay), y: 0, z: 0, w: 0), "inputGVector": CIVector(x: 0, y: CGFloat(echo.decay), z: 0, w: 0),
            "inputBVector": CIVector(x: 0, y: 0, z: CGFloat(echo.decay), w: 0), "inputAVector": CIVector(x: 0, y: 0, z: 0, w: CGFloat(echo.decay))])
        let brighter = raw.applyingFilter("CILightenBlendMode", parameters: [kCIInputBackgroundImageKey: faded]).cropped(to: raw.extent)
        return (k, [raw], keptPicture(brighter))
    }
    var frames = state.frames
    frames.append(raw)
    frames.removeFirst(frames.count - echo.weights.count)
    let total = echo.weights.reduce(0, +)
    var mixed = CIImage.empty().cropped(to: raw.extent)
    for (age, weight) in echo.weights.enumerated() {  // Newest first.
        let frame = frames[frames.count - 1 - age]
        mixed = weighted(frame, weight / total).applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: mixed])
    }
    return (k, frames, mixed.cropped(to: raw.extent))
}

/// ffmpeg's crop of a canvas-sized picture by `inset` on each side (moved by `x`, `y`), scaled back up bicubically.
func reframed(_ image: CIImage, _ canvas: CGRect, inset: (Int, Int), at: (Int, Int)) -> CIImage {
    let cw = canvas.width, ch = canvas.height
    let w = cw - 2 * CGFloat(inset.0), h = ch - 2 * CGFloat(inset.1)
    let cut = image.cropped(to: canvas).transformed(by: CGAffineTransform(translationX: -CGFloat(at.0), y: -(ch - CGFloat(at.1) - h)))
        .cropped(to: CGRect(x: 0, y: 0, width: w, height: h)).clampedToExtent()
    return cut.applyingFilter("CIBicubicScaleTransform", parameters: [kCIInputScaleKey: ch / h, kCIInputAspectRatioKey: (cw / w) / (ch / h), "inputB": 0, "inputC": 0.6])
        .cropped(to: canvas)
}

/// A clip's picture, after its colour, as clip_chain draws it from the fit onwards: returned as its whole working canvas.
func stylised(_ picture: CIImage, _ fx: Fx, _ k: Int) -> CIImage {
    let fps = Double(plan.fps)
    let step = max(k, fx.held)  // The source's first frame is held, as tpad clones it, effects and all.
    let t = Double(step - fx.held) / fps
    let ow = CGFloat(fx.fit[0]), oh = CGFloat(fx.fit[1])
    let fitRect = CGRect(x: 0, y: 0, width: ow, height: oh)
    // Fitted into the canvas: bicubic as ffmpeg's scale, Lanczos when it shrinks (swscale widens its filter then too).
    let e = picture.extent
    let sx = ow / e.width, sy = oh / e.height
    let origin = picture.transformed(by: CGAffineTransform(translationX: -e.minX, y: -e.minY)).clampedToExtent()
    var shown: CIImage
    if sx < 1 || sy < 1 {
        shown = origin.applyingFilter("CILanczosScaleTransform", parameters: [kCIInputScaleKey: sy, kCIInputAspectRatioKey: sx / sy])
    } else {
        shown = origin.applyingFilter("CIBicubicScaleTransform", parameters: [kCIInputScaleKey: sy, kCIInputAspectRatioKey: sx / sy, "inputB": 0, "inputC": 0.6])
    }
    shown = shown.cropped(to: fitRect)
    let fitSize = CIVector(x: ow, y: oh)
    if let m = fx.mirror {
        if m.mode == 3 {
            shown = kaleidoKernel.apply(extent: fitRect, roiCallback: { _, _ in fitRect }, arguments: [shown, fitSize, m.wedge, m.turn])!
        } else {
            if m.mode == 0 || m.mode == 2 { shown = mirrorHalfKernel.apply(extent: fitRect, roiCallback: { _, _ in fitRect }, arguments: [shown, fitSize, 0.0])! }
            if m.mode == 1 || m.mode == 2 { shown = mirrorHalfKernel.apply(extent: fitRect, roiCallback: { _, _ in fitRect }, arguments: [shown, fitSize, 1.0])! }
        }
    }
    if let effect = fx.zoom {
        let cx = ow * effect.x, cy = oh * (1 - effect.y)
        var mixed = CIImage.empty().cropped(to: fitRect)
        for scale in effect.scales {
            let copy = shown.transformed(by: CGAffineTransform(translationX: -cx, y: -cy)).transformed(by: CGAffineTransform(scaleX: scale, y: scale))
                .transformed(by: CGAffineTransform(translationX: cx, y: cy)).cropped(to: fitRect)
            mixed = weighted(copy, 1 / Double(effect.scales.count)).applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: mixed])
        }
        shown = mixed.cropped(to: fitRect)
    }
    if let tilt = fx.tilt {
        let blurred = tilt.sigma > 0 ? shown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: tilt.sigma]).cropped(to: fitRect) : shown
        shown = tiltKernel.apply(extent: fitRect, arguments: [shown, blurred, Double(oh), tilt.focus, tilt.edge, tilt.saturation, tilt.sigma > 0 ? 1.0 : 0.0])!
    }
    // Padded into the canvas, see-through around it.
    let cw = CGFloat(fx.canvas[0]), ch = CGFloat(fx.canvas[1])
    let canvas = CGRect(x: 0, y: 0, width: cw, height: ch)
    let size = CIVector(x: cw, y: ch)
    shown = shown.transformed(by: CGAffineTransform(translationX: CGFloat(fx.pad[0]), y: ch - CGFloat(fx.pad[1]) - oh))
        .composited(over: CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: canvas)).cropped(to: canvas)
    if let f = fx.film {
        shown = filmKernel.apply(extent: canvas, arguments: [shown, CIVector(x: f.mix[0], y: f.mix[1], z: f.mix[2]), CIVector(x: f.mix[3], y: f.mix[4]), f.grain, Double(step)])!
    }
    if let marks = fx.marks {
        func at(_ speed: Double, _ share: Double, _ span: CGFloat) -> CGFloat {
            let v = t * speed + Double(span) * share
            return CGFloat(floor(v - Double(span) * floor(v / Double(span))))
        }
        let scratchX = CIVector(x: at(83, 0.17, cw), y: at(47, 0.53, cw), z: at(109, 0.81, cw))
        let dustX = CIVector(x: at(61, 0.23, cw), y: at(89, 0.67, cw), z: at(127, 0.42, cw))
        let dustY = CIVector(x: at((61 * 0.37 * 1000).rounded() / 1000, 0.31, ch), y: at((89 * 0.37 * 1000).rounded() / 1000, 0.72, ch), z: at((127 * 0.37 * 1000).rounded() / 1000, 0.13, ch))
        if marks.scratch > 0 || marks.dust > 0 {
            shown = marksKernel.apply(extent: canvas, arguments: [shown, Double(ch), scratchX, marks.scratch, dustX, dustY, marks.dust])!
        }
        if marks.weave[0] > 0 {
            let ex = marks.weave[0], ey = marks.weave[1]
            let x = Int(Double(ex) + sin(t * 19) * Double(ex)), y = Int(Double(ey) + sin(t * 13) * Double(ey))
            shown = reframed(shown, canvas, inset: (ex, ey), at: (x, y))
        }
    }
    if let s = fx.signal {
        if s.shift > 0 {
            shown = shiftKernel.apply(extent: canvas, roiCallback: { _, _ in canvas }, arguments: [shown, size, Double(s.shift)])!
        }
        if s.jitter > 0 {
            let x = Int(Double(s.jitter) + sin(t * s.rate) * Double(s.jitter))
            shown = reframed(shown, canvas, inset: (s.jitter, 0), at: (x, 0))
        }
        if s.lines > 0 {
            shown = linesKernel.apply(extent: canvas, arguments: [shown, Double(ch), Double(s.spacing), s.lines])!
        }
        if s.noise > 0 {
            shown = filmKernel.apply(extent: canvas, arguments: [shown, CIVector(x: 1, y: 0, z: 1), CIVector(x: 0, y: 1), s.noise, Double(step) + 0.5])!
        }
        if s.vhs {
            shown = shown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: 0.35]).cropped(to: canvas)
            shown = saturateKernel.apply(extent: canvas, arguments: [shown, s.saturation])!
        }
    }
    if let lens = fx.lens {
        let source = shown.clampedToExtent()
        shown = lensKernel.apply(extent: canvas, roiCallback: { _, _ in canvas }, arguments: [
            source, size, CIVector(x: lens.cell, y: lens.across, z: lens.down, w: lens.middle),
            CIVector(x: lens.radius, y: lens.dirt ? lens.shade : lens.shift, z: lens.inner, w: lens.lift), lens.dirt ? 1.0 : 0.0])!
    }
    if let sp = fx.splash {
        shown = splashKernel.apply(extent: canvas, arguments: [shown, CIVector(x: sp.cb, y: sp.cr), CIVector(x: sp.intensity, y: sp.tolerance, z: sp.softness)])!
    }
    if let g = fx.glow {
        let blurred = shown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: g.radius]).cropped(to: canvas)
        shown = glowKernel.apply(extent: canvas, arguments: [shown, blurred, g.amount, g.lift, g.saturation, g.red, g.blue])!
    }
    if let tone = fx.tone {
        shown = toneKernel.apply(extent: canvas, arguments: [shown, CIVector(x: tone.shadow[0], y: tone.shadow[1], z: tone.shadow[2]),
                                                            CIVector(x: tone.highlight[0], y: tone.highlight[1], z: tone.highlight[2]),
                                                            CIVector(x: tone.balance, y: tone.intensity, z: tone.duotone ? 1 : 0)])!
    }
    return shown.cropped(to: canvas)
}
// MARK: End of stylised clip effects.

// MARK: Shape masks (Builder.shape, write_shape_mask)

// write_shape_mask fills the polygon at four times the size and shrinks it: here each pixel counts which of its 4×4
// sample points lie inside (even-odd), written y down as the other kept textures are.
let shapeSource = """
#include <metal_stdlib>
using namespace metal;
kernel void shapeCover(texture2d<float, access::write> out [[texture(0)]], constant float2 *points [[buffer(0)]],
                       constant uint &count [[buffer(1)]], uint2 gid [[thread_position_in_grid]]) {
    if (gid.x >= out.get_width() || gid.y >= out.get_height()) return;
    float inside = 0.0;
    for (uint sy = 0; sy < 4; sy++) {
        for (uint sx = 0; sx < 4; sx++) {
            float2 p = float2(gid) + (float2(sx, sy) + 0.5) / 4.0;
            bool hit = false;
            for (uint i = 0, j = count - 1; i < count; j = i++) {
                float2 a = points[i], b = points[j];
                if ((a.y > p.y) != (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x) hit = !hit;
            }
            inside += hit ? 1.0 : 0.0;
        }
    }
    out.write(float4(inside / 16.0), uint2(gid.x, out.get_height() - 1 - gid.y));
}
"""

let shapePipeline: MTLComputePipelineState = {
    do {
        let library = try device.makeLibrary(source: shapeSource, options: nil)
        return try device.makeComputePipelineState(function: library.makeFunction(name: "shapeCover")!)
    } catch { fail("Could not build the shape kernel: \(error)") }
}()
let alphaTimesKernel = CIColorKernel(source: "kernel vec4 alphaTimes(__sample s, __sample m) { return s * m.a; }")!
var shapeCovers: [Int: CIImage] = [:]

/// The posed frame kept only inside the clip's shape: its cover drawn once per clip on the GPU, softened by the feather.
func shapeCut(_ index: Int, _ shape: ShapeCut, _ shown: CIImage) -> CIImage {
    if shapeCovers[index] == nil {
        var cover = keptTexture { texture, commands in
            guard let encoder = commands.makeComputeCommandEncoder() else { fail("Could not draw a shape on the GPU") }
            encoder.setComputePipelineState(shapePipeline)
            encoder.setTexture(texture, index: 0)
            let points = shape.points.flatMap { [Float($0[0]), Float($0[1])] }
            encoder.setBuffer(device.makeBuffer(bytes: points, length: points.count * 4), offset: 0, index: 0)
            var count = UInt32(shape.points.count)
            encoder.setBytes(&count, length: 4, index: 1)
            encoder.dispatchThreadgroups(MTLSize(width: (W + 15) / 16, height: (H + 15) / 16, depth: 1), threadsPerThreadgroup: MTLSize(width: 16, height: 16, depth: 1))
            encoder.endEncoding()
        }
        if shape.feather > 0 {
            let soft = cover.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: shape.feather]).cropped(to: frameRect)
            cover = keptTexture { texture, commands in
                context.render(soft, to: texture, commandBuffer: commands, bounds: frameRect, colorSpace: CGColorSpaceCreateDeviceRGB())
            }
        }
        shapeCovers[index] = cover
    }
    return alphaTimesKernel.apply(extent: frameRect, arguments: [shown.cropped(to: frameRect), shapeCovers[index]!])!
}

// MARK: Motion blur (Timeline.shutter_blur). Mirrored by shutterTaps in playback.ts.

/// A per-frame pose value at fractional frame `f`, straight between the frames either side (held past the ends).
func poseValue(_ values: [Double]?, _ f: Double, _ rest: Double) -> Double {
    guard let values, !values.isEmpty else { return rest }
    let at = min(max(f, 0), Double(values.count - 1))
    let a = Int(at.rounded(.down)), b = min(a + 1, values.count - 1)
    return values[a] + (values[b] - values[a]) * (at - Double(a))
}

let SHUTTER = 0.5  // A 180° shutter: open for half of each frame, centred on it.
/// Where the shutter samples frame k (offsets in frames), or one sample when the item hardly moves. The count grows with
/// how far its middle and size travel while the shutter is open: a sample about every 2 pixels, from 3 to 16.
func shutterTaps(_ item: Item, _ k: Int) -> [Double] {
    func pose(_ f: Double) -> (Double, Double, Double) {
        let zoom = poseValue(item.zoom, f, 1)
        return (0.5 + poseValue(item.dx, f, 0) + (poseValue(item.x, f, 0.5) - 0.5) * zoom,
                0.5 + poseValue(item.dy, f, 0) + (poseValue(item.y, f, 0.5) - 0.5) * zoom,
                poseValue(item.scale, f, 1) * zoom)
    }
    let (x0, y0, s0) = pose(Double(k) - SHUTTER / 2), (x1, y1, s1) = pose(Double(k) + SHUTTER / 2)
    let travel = hypot((x1 - x0) * Double(W), (y1 - y0) * Double(H)) + abs(s1 - s0) * Double(H) / 2
    if travel < 3 { return [0] }
    let count = min(16, Int((travel / 2).rounded(.up)) + 1)
    return (0..<count).map { SHUTTER * ((Double($0) + 0.5) / Double(count) - 0.5) }
}

func posed(_ index: Int, _ k: Int) -> CIImage? {
    let item = plan.items[index]
    var picture: CIImage?
    if let box = item.blurBox {
        picture = blurBoxMask(box)
    } else if let bars = item.bars {
        picture = musicBars(bars, k)
    } else if let title = item.ass {
        picture = assPicture(index, title)
    } else if let design = item.design {
        picture = designPicture(index, design, at: item.start + k)
    } else if let titles = item.assStates {
        let state = item.shown![min(k, item.shown!.count - 1)]
        picture = assPicture(index, titles[min(state, titles.count - 1)], state: state)
    } else if let sheet = item.sprites {
        picture = laidSprites(index, sheet, item.shown![min(k, item.shown!.count - 1)])
    } else if let strokes = item.strokes {
        picture = strokePicture(index, strokes, item.shown![min(k, item.shown!.count - 1)], at: item.start + k)
    } else if item.kind == "image" {
        let path = item.paths.map { $0[item.shown![k]] } ?? item.path
        if item.paths != nil, let previous = changingPictures[index], previous != path {
            pictures.removeValue(forKey: previous)
        }
        if item.paths != nil { changingPictures[index] = path }
        if pictures[path] == nil {
            pictures[path] = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.colorSpace: NSNull(), .applyOrientationProperty: true])
        }
        picture = pictures[path]
    } else {
        if videos[index] == nil {
            do { videos[index] = try VideoSource(path: item.path, from: item.sourceIn, hdr: item.hdr) } catch { fail("Could not read \(item.path): \(error)") }
        }
        if let echo = item.fx?.echo { picture = echoFrame(index, item, echo, k) } else { picture = videos[index]!.frame(at: sourceTime(item, k)) }
    }
    guard var shown = picture, item.opacity[k] > 0.001 else { return nil }
    if let turn = item.turn { shown = turned(shown, turn) }
    if let around = item.around { return knockoutPosed(shown, around, item, k) }
    if let light = item.light, k < light.frames.count, light.frames[k].count == 2 {
        shown = writtenInLight(shown, light.tables[Int(light.frames[k][0])], light.frames[k][1])
    }
    if let magic = item.magic, k < magic.frames.count, magic.frames[k].count == 2 { shown = magicPicture(shown, magic, magic.frames[k]) }
    if let moment = item.particles?[min(k, item.particles!.count-1)], moment[0] > 0, moment[1] < 0.999 {
        let size = CIVector(x: shown.extent.width, y: shown.extent.height)
        if moment[0] == 3 {
            guard let written = penKernel?.apply(extent: shown.extent, arguments: [shown, size, moment[1]]) else { fail("GPU write-on failed") }
            shown = written
        } else if moment[0] == 5 {
            if let glass = item.shatter, k < glass.frames.count, !glass.frames[k].isEmpty { shown = shattered(shown, glass, glass.frames[k]) }
        } else if moment[0] == 4 {
            let words = shown.insertingIntermediate(cache: true)
            guard let blown = dustKernel?.apply(extent: shown.extent, roiCallback: { _, _ in words.extent }, arguments: [words, size, moment[1]]) else { fail("GPU dust failed") }
            shown = blown
        } else {
            // The words are finished as a picture first: folded into this kernel, Core Image reads each letter mask past its
            // own edge, and the edge smears down and across the frame as streaks.
            let words = shown.insertingIntermediate(cache: true)
            guard let formed = particleKernel?.apply(extent: shown.extent, roiCallback: { _, _ in words.extent }, arguments: [words, size, moment[1], moment[0]]) else { fail("GPU particles failed") }
            shown = formed
        }
    }
    if let surface = item.titleSurface { return drawTitle(shown, surface, k) }
    if let c = item.crop, c != [0, 0, 1, 1] {
        // As the export's crop_filters: whole pixels of the picture, from its top left.
        let e = shown.extent, w = e.width, h = e.height
        let box = CIVector(x: e.minX + (w * c[0] + 0.5).rounded(.down), y: e.minY + h - (h * c[3] + 0.5).rounded(.down),
                           z: e.minX + (w * c[2] + 0.5).rounded(.down), w: e.minY + h - (h * c[1] + 0.5).rounded(.down))
        shown = cropKernel.apply(extent: e, arguments: [shown, box])!
    }
    if let path = item.maskPath {
        if masks[index] == nil {
            do { masks[index] = try VideoSource(path: path, from: item.sourceIn) } catch { fail("Could not read mask: \(error)") }
        }
        guard var mask = masks[index]!.frame(at: sourceTime(item, k)) else { fail("Mask has no frames") }
        if let turn = item.turn { mask = turned(mask, turn) }  // The export cuts at the source's own size, before the turn.
        let alpha = mask.transformed(by: CGAffineTransform(scaleX: shown.extent.width / mask.extent.width, y: shown.extent.height / mask.extent.height))
        shown = shown.applyingFilter("CIBlendWithMask", parameters: [kCIInputBackgroundImageKey: CIImage.empty(), kCIInputMaskImageKey: alpha])
    }
    if let key = item.key {
        // As clip_chain: the key comes off before any colour work, after a cut-out mask if there is one.
        shown = chromaKernel.apply(extent: shown.extent, arguments: [shown, CIVector(x: key.u, y: key.v), key.similarity, key.softness, key.spill, Double(key.kind)])!
    }
    if let c = item.colour, c.tint != [1, 1, 1] || c.power != 1 || c.fade != 0 || c.contrast != 1 || c.saturation != 1 {
        shown = colourKernel.apply(extent: shown.extent, arguments: [shown, CIVector(x: c.tint[0], y: c.tint[1], z: c.tint[2]), c.power, c.fade, c.contrast, c.saturation])!
    }
    if let w = item.wheels {
        shown = wheelsKernel.apply(extent: shown.extent, arguments: [shown, CIVector(x: w.lift[0], y: w.lift[1], z: w.lift[2]), CIVector(x: w.gamma[0], y: w.gamma[1], z: w.gamma[2]), CIVector(x: w.gain[0], y: w.gain[1], z: w.gain[2])])!
    }
    if let fx = item.fx { shown = stylised(shown, fx, k) }
    if let f = item.film {
        shown = filmKernel.apply(extent: shown.extent, arguments: [shown, CIVector(x: f.mix[0], y: f.mix[1], z: f.mix[2]), CIVector(x: f.mix[3], y: f.mix[4]), f.grain, Double(item.start + k)])!
    }
    if let effect = item.zoomBlur {
        let rect = shown.extent
        let cx = rect.minX + rect.width * effect.x
        let cy = rect.minY + rect.height * (1 - effect.y)
        var mixed = CIImage.empty().cropped(to: rect)
        for scale in effect.scales {
            let copy = shown.transformed(by: CGAffineTransform(translationX: -cx, y: -cy))
                .transformed(by: CGAffineTransform(scaleX: scale, y: scale))
                .transformed(by: CGAffineTransform(translationX: cx, y: cy)).cropped(to: rect)
            mixed = weighted(copy, 1 / Double(effect.scales.count)).applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: mixed])
        }
        shown = mixed
    }
    if let g = item.glow {
        let blurred = shown.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: g.radius]).cropped(to: shown.extent)
        shown = glowKernel.apply(extent: shown.extent, arguments: [shown, blurred, g.amount, g.lift, g.saturation, g.red, g.blue])!
    }
    if let blur = item.blur, blur[k] > 0 {
        shown = shown.applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: blur[k] * Double(H)]).cropped(to: shown.extent)
    }
    if let st = item.stretch, st != 1 {
        // As the export: the picture made wider or narrower first, then fitted inside the frame.
        let r = shown.extent
        shown = shown.transformed(by: CGAffineTransform(translationX: -r.minX, y: 0)).transformed(by: CGAffineTransform(scaleX: st, y: 1)).transformed(by: CGAffineTransform(translationX: r.minX, y: 0))
    }
    let e = shown.extent
    let seen = weighted(shown, item.opacity[k])
    /// The picture posed at frame `f` (a fraction between frames for motion blur): sized, turned and placed, cropped
    /// to the frame, then that frame animated about its centre, as pose() does.
    func place(_ f: Double) -> CIImage {
        let at = { (values: [Double]?, rest: Double) in poseValue(values, f, rest) }
        let size = min(Double(W) / e.width, Double(H) / e.height) * at(item.scale, 1)
        let zoom = at(item.zoom, 1)
        return seen.transformed(by: CGAffineTransform(translationX: -e.midX, y: -e.midY))
            .transformed(by: CGAffineTransform(rotationAngle: -at(item.rotation, 0) * .pi / 180))
            .transformed(by: CGAffineTransform(scaleX: size, y: size))
            .transformed(by: CGAffineTransform(translationX: at(item.x, 0.5) * Double(W), y: (1 - at(item.y, 0.5)) * Double(H)))
            .cropped(to: frameRect)
            .transformed(by: CGAffineTransform(translationX: -Double(W) / 2, y: -Double(H) / 2))
            .transformed(by: CGAffineTransform(scaleX: zoom, y: zoom))
            .transformed(by: CGAffineTransform(translationX: Double(W) * (0.5 + at(item.dx, 0)), y: Double(H) * (0.5 - at(item.dy, 0))))
    }
    let taps = (item.shutter?[min(k, item.shutter!.count - 1)] ?? 0) == 1 ? shutterTaps(item, k) : [0.0]
    if taps.count == 1 {
        shown = place(Double(k))
    } else {
        // Motion blur: the posed picture averaged over the open shutter, half a frame centred on this one.
        var mixed = CIImage.empty().cropped(to: frameRect)
        for offset in taps {
            mixed = weighted(place(Double(k) + offset), 1 / Double(taps.count)).applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: mixed])
        }
        shown = mixed
    }
    if let cut = item.shape { shown = shapeCut(index, cut, shown) }  // As Builder.shape: after the pose.
    if let left = item.splitLeft {  // As timeline_service.compare: the posed clip kept right of the divider.
        let x = left[min(k, left.count - 1)]
        shown = shown.cropped(to: CGRect(x: x, y: -1e7, width: Double(W) - x + 1e7, height: 2e7))
    }
    return shown.cropped(to: frameRect)
}

/// Whether item `index` is the clip before a transition that is under way at frame `f` (then the next item draws both).
func givesWay(_ index: Int, _ f: Int) -> Bool {
    guard index + 1 < plan.items.count, let mix = plan.items[index + 1].transition else { return false }
    let into = f - plan.items[index + 1].start
    return into >= 0 && into < mix.frames
}

// Same diagonal white-gold band as cinematic_transition.py and TRANSITION_FRAGMENT.
let lightWipeKernel = CIColorKernel(source: """
kernel vec4 lightWipe(__sample a, __sample b, float width, float height, float q) {
    vec2 xy = destCoord();
    float d=(xy.x-.5)/width+.2*(height-xy.y-.5)/height-(-.25+1.5*q);
    float m=clamp(.5-d/.1,0.0,1.0);
    float glow=.9*exp(-pow(d/.08,2.0))*sin(3.14159265359*q);
    return mix(mix(a,b,m),vec4(1.0,242.0/255.0,205.0/255.0,1.0),glow);
}
""")
// Addition is evaluated on straight RGB, clamped, then mixed by the overlay's alpha,
// matching Builder.blended and the preview (including partially transparent bright lights).
let opaqueBlendKernel = CIColorKernel(source: "kernel vec4 opaqueBlend(__sample s) { return vec4(unpremultiply(s).rgb, 1.0); }")
let additionClampKernel = CIColorKernel(source: "kernel vec4 additionClamp(__sample s) { return vec4(clamp(s.rgb, 0.0, 1.0), 1.0); }")
func compositeLayer(_ image: CIImage, over base: CIImage, mode: String?) -> CIImage {
    if let mode, let number = ["multiply": 0.0, "overlay": 1.0, "darken": 2.0, "lighten": 3.0][mode] { return blendModeLayer(image, over: base, number) }
    if mode == "screen" { return image.applyingFilter("CIScreenBlendMode", parameters: [kCIInputBackgroundImageKey: base]) }
    if mode == "add" {
        guard let opaque = opaqueBlendKernel?.apply(extent: frameRect, arguments: [image]) else { fatalError("Could not draw Add blend; use FFmpeg") }
        let sum = opaque.applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: base])
        // Addition also adds alpha (to 2); preserve its summed RGB while restoring an opaque alpha.
        guard let added = additionClampKernel?.apply(extent: frameRect, arguments: [sum]) else { fatalError("Could not clamp Add blend") }
        return added.applyingFilter("CIBlendWithAlphaMask", parameters: [kCIInputBackgroundImageKey: base, kCIInputMaskImageKey: image])
    }
    return image.composited(over: base)
}
let splitShadowKernel = CIColorKernel(source: """
kernel vec4 panelShadow(__sample image, vec4 rect, float height, float radius, float strength) {
    vec2 at = vec2(floor(destCoord().x), height - 1.0 - floor(destCoord().y)) - rect.xy;
    float distance = max(max(-at.x, at.x-(rect.z-1.0)), max(-at.y, at.y-(rect.w-1.0)));
    float alpha = strength * pow(max(0.0, 1.0-max(0.0,distance)/radius), 2.0);
    return vec4(0.0,0.0,0.0,alpha) + image*(1.0-alpha);
}
""")!

// ---- Blend modes, blur boxes, colour match, edge tightening and light wrap (Builder.blended, add_blur_layer,
// Builder.composited, Builder.light_wrap), in ffmpeg's 8-bit steps where it has them.

// ffmpeg's blend (all_mode) with the picture under as A and the layer's colour as B, on whole 8-bit levels, then the
// layer's own alpha deciding how much of that shows (alphamerge, overlay).
let blendModeKernel = CIColorKernel(source: """
kernel vec4 blendMode(__sample s, __sample under, float mode) {
    float a = s.a;
    vec3 B = floor((a > 0.0 ? s.rgb / a : vec3(0.0)) * 255.0 + 0.5);
    vec3 A = floor(under.rgb * 255.0 + 0.5);
    vec3 r;
    if (mode < 0.5) { r = floor((A * B + 0.5) / 255.0); }
    else if (mode < 1.5) {
        vec3 low = 2.0 * floor((A * B + 0.5) / 255.0);
        vec3 high = 255.0 - 2.0 * floor(((255.0 - A) * (255.0 - B) + 0.5) / 255.0);
        r = vec3(A.r < 128.0 ? low.r : high.r, A.g < 128.0 ? low.g : high.g, A.b < 128.0 ? low.b : high.b);
    }
    else if (mode < 2.5) { r = min(A, B); }
    else { r = max(A, B); }
    return vec4(mix(under.rgb, r / 255.0, a), 1.0);
}
""")!
func blendModeLayer(_ image: CIImage, over base: CIImage, _ mode: Double) -> CIImage {
    let layer = image.composited(over: CIImage(color: .clear).cropped(to: frameRect))
    return blendModeKernel.apply(extent: frameRect, arguments: [layer, base, mode])!
}

// write_blur_mask: clear but for a soft oval or box in the middle, sized for a scale of 1, alpha in whole levels.
struct BlurBoxPlan: Decodable { let oval: Bool; let size: [Double]; let feather: Double; let pixelate: Bool; let sigma: Double; let grid: [Double] }
let blurBoxMaskKernel = CIColorKernel(source: """
kernel vec4 blurBoxMask(vec4 box, float oval, float feather) {
    vec2 d = destCoord();
    float x = (d.x - (box.x - box.z) * 0.5) / box.z * 2.0 - 1.0;
    float y = ((box.y - d.y) - (box.y - box.w) * 0.5) / box.w * 2.0 - 1.0;
    float distance = oval > 0.5 ? sqrt(x * x + y * y) : max(abs(x), abs(y));
    float a = floor(clamp((1.0 - distance) / feather, 0.0, 1.0) * 255.0 + 0.5) / 255.0;
    return vec4(a, a, a, a);
}
""")!
func blurBoxMask(_ box: BlurBoxPlan) -> CIImage {
    blurBoxMaskKernel.apply(extent: frameRect, arguments: [CIVector(x: CGFloat(W), y: CGFloat(H), z: box.size[0], w: box.size[1]), box.oval ? 1.0 : 0.0, box.feather])!
}
// scale=columns:rows:flags=area: each block the average of the pixels it covers (parts of pixels by their share),
// counted from the top left as ffmpeg counts.
let areaDownKernel = CIKernel(source: """
kernel vec4 areaDown(sampler s, vec4 g) {
    vec2 d = destCoord();
    float bw = g.x / g.z, bh = g.y / g.w;
    float x0 = (d.x - 0.5) * bw, x1 = x0 + bw;
    float y0 = (g.w - d.y - 0.5) * bh, y1 = y0 + bh;
    vec4 sum = vec4(0.0); float total = 0.0;
    for (float y = floor(y0); y < y1; y += 1.0) {
        float wy = min(y + 1.0, y1) - max(y, y0);
        for (float x = floor(x0); x < x1; x += 1.0) {
            float w = (min(x + 1.0, x1) - max(x, x0)) * wy;
            sum += sample(s, samplerTransform(s, vec2(x + 0.5, g.y - y - 0.5))) * w; total += w;
        }
    }
    return sum / total;
}
""")!
// Then scale back with flags=neighbor: each pixel takes the block its centre falls in.
let nearestUpKernel = CIKernel(source: """
kernel vec4 nearestUp(sampler s, vec4 g) {
    vec2 d = destCoord();
    float c = min(g.z - 1.0, floor(d.x * g.z / g.x));
    float r = min(g.w - 1.0, floor((g.y - d.y) * g.w / g.y));
    return sample(s, samplerTransform(s, vec2(c + 0.5, g.w - r - 0.5)));
}
""")!
func hiddenUnder(_ frame: CIImage, _ box: BlurBoxPlan) -> CIImage {
    if box.pixelate {
        let g = CIVector(x: CGFloat(W), y: CGFloat(H), z: box.grid[0], w: box.grid[1])
        let small = CGRect(x: 0, y: 0, width: box.grid[0], height: box.grid[1])
        let blocks = areaDownKernel.apply(extent: small, roiCallback: { _, _ in frameRect }, arguments: [frame, g])!
        return nearestUpKernel.apply(extent: frameRect, roiCallback: { _, _ in small }, arguments: [blocks, g])!
    }
    return frame.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: box.sigma]).cropped(to: frameRect)
}

// Builder.composited and Builder.light_wrap on the posed clip: its colour gains, its alpha pulled in (blurred, kept from
// low to high, times itself), and the blurred picture under it laid over its edge band.
struct CompositePlan: Decodable { let gain: [Double]; let choke: Double; let low: Double; let high: Double; let wrap: Double; let wrapBlur: Double; let wrapEdge: Double }
let alphaGreyKernel = CIColorKernel(source: "kernel vec4 alphaGrey(__sample s) { return vec4(s.a, s.a, s.a, 1.0); }")!
let compositedKernel = CIColorKernel(source: """
kernel vec4 composited(__sample s, __sample pulled, __sample soft, __sample edge, vec3 gain, vec4 c) {
    float a = s.a;
    vec3 rgb = clamp((a > 0.0 ? s.rgb / a : vec3(0.0)) * gain, 0.0, 1.0);
    float A = floor(a * 255.0 + 0.5);
    if (c.x > 0.0) {
        float P = clamp(floor((floor(pulled.r * 255.0 + 0.5) - c.y) * 255.0 / (c.z - c.y)), 0.0, 255.0);
        A = floor((A * P + 0.5) / 255.0);
    }
    if (c.w > 0.0) {
        float band = floor((floor(a * 255.0 + 0.5) * (255.0 - floor(edge.r * 255.0 + 0.5)) + 0.5) / 255.0);
        band = min(255.0, floor(band * c.w)) / 255.0;
        rgb = mix(rgb, soft.rgb, band);
    }
    a = A / 255.0;
    return vec4(rgb * a, a);
}
""")!
func compositedClip(_ image: CIImage, over base: CIImage, _ c: CompositePlan) -> CIImage {
    let layer = image.composited(over: CIImage(color: .clear).cropped(to: frameRect))
    let alpha = alphaGreyKernel.apply(extent: frameRect, arguments: [layer])!
    func blurred(_ picture: CIImage, _ sigma: Double) -> CIImage {
        picture.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: sigma]).cropped(to: frameRect)
    }
    let pulled = c.choke > 0 ? blurred(alpha, c.choke) : alpha
    let soft = c.wrap > 0 ? blurred(base, c.wrapBlur) : base
    let edge = c.wrap > 0 ? blurred(alpha, c.wrapEdge) : alpha
    return compositedKernel.apply(extent: frameRect, arguments: [layer, pulled, soft, edge, CIVector(x: c.gain[0], y: c.gain[1], z: c.gain[2]),
                                                                 CIVector(x: c.choke, y: c.low, z: c.high, w: c.wrap)])!
}

// What one item puts on the frame: a blur box hides what is under it; anything else is laid by its blend.
func laid(_ shown: CIImage, over frame: CIImage, _ item: Item) -> CIImage {
    if let box = item.blurBox {
        return hiddenUnder(frame, box).applyingFilter("CIBlendWithAlphaMask", parameters: [kCIInputBackgroundImageKey: frame, kCIInputMaskImageKey: shown]).cropped(to: frameRect)
    }
    if let c = item.composite { return compositeLayer(compositedClip(shown, over: frame, c), over: frame, mode: item.blend) }
    return compositeLayer(shown, over: frame, mode: item.blend)
}

// Moving transitions (gpu_transitions.py), as the ffmpeg export draws them: xfade's zoomin, circleopen and circleclose
// and moving_transitions' ripple per pixel; everything else (wipes, slides, spins, doors, puzzle, mosaic, cube, swap,
// page turns) laid from pieces of the two clips. Pixels are counted from the top left as ffmpeg counts them.
let movedKinds: Set<String> = ["wipe", "slide", "zoom", "circle-open", "circle-close", "spin-in", "spin-out", "doorway", "puzzle-left",
                               "puzzle-right", "mosaic", "ripple", "cube", "swap", "page-curl-left", "page-curl-right", "shatter", "portal", "dream"]
let xfadeZoomKernel = CIKernel(source: """
kernel vec4 xfadeZoom(sampler a, sampler b, float W, float H, float p) {
    vec2 d = destCoord();
    float x = floor(d.x), y = H - 1.0 - floor(d.y);
    float zf = smoothstep(0.5, 1.0, p), s = smoothstep(0.0, 0.5, p);
    float u = zf * (x / W - 0.5) + 0.5, v = zf * (y / H - 0.5) + 0.5;
    float iu = clamp(ceil(u * (W - 1.0)), 0.0, W - 1.0), iv = clamp(ceil(v * (H - 1.0)), 0.0, H - 1.0);
    vec4 za = sample(a, samplerTransform(a, vec2(iu + 0.5, H - 1.0 - iv + 0.5)));
    return za * s + sample(b, samplerCoord(b)) * (1.0 - s);
}
""")!
let xfadeCircleKernel = CIColorKernel(source: """
kernel vec4 xfadeCircle(__sample a, __sample b, float W, float H, float P, float closing) {
    vec2 d = destCoord();
    float x = floor(d.x), y = H - 1.0 - floor(d.y);
    vec2 middle = floor(vec2(W, H) * 0.5);
    float r = length(vec2(x, y) - middle) / length(middle);
    float t = clamp(closing > 0.5 ? 1.0 - r + P : r + P, 0.0, 1.0);
    float wa = t * t * (3.0 - 2.0 * t);
    return a * wa + b * (1.0 - wa);
}
""")!
// moving_transitions.ripple: both clips read through rings travelling out from the middle (displace moves whole pixels,
// blank past the frame), then faded across.
let rippleKernel = CIKernel(source: """
vec4 shifted(sampler s, float x, float y, float W, float H) {
    if (x < 0.0 || y < 0.0 || x > W - 1.0 || y > H - 1.0) return vec4(0.0);
    return sample(s, samplerTransform(s, vec2(x + 0.5, H - 1.0 - y + 0.5)));
}
kernel vec4 ripple(sampler a, sampler b, vec4 frame, vec4 wave, float wa) {
    vec2 d = destCoord();
    float W = frame.x, H = frame.y, q = frame.z;
    float x = floor(d.x), y = H - 1.0 - floor(d.y);
    vec2 from = vec2(x, y) - vec2(W, H) * 0.5;
    float reach = length(from);
    float shift = wave.x * sin(3.14159265359 * q) * sin(wave.y * 6.28318530718 * reach / wave.w - q * wave.z);
    vec2 by = floor(from / max(reach, 1.0) * shift + 0.5);
    return shifted(a, x + by.x, y + by.y, W, H) * wa + shifted(b, x + by.x, y + by.y, W, H) * (1.0 - wa);
}
""")!

/// One frame of a moving transition from the clip before (`a`) and this clip (`b`), or nil when `mix` is not one.
func movedTransition(_ mix: Transition, _ k: Int, _ a: CIImage, _ b: CIImage) -> CIImage? {
    let p = 1 - Double(k) / Double(mix.frames), q = Double(k) / Double(mix.frames)
    let w = Double(W), h = Double(H)
    let whole: (CGRect) -> CGRect = { $0.insetBy(dx: -4 * w, dy: -4 * h) }
    switch mix.kind {
    case "zoom":
        return xfadeZoomKernel.apply(extent: frameRect, roiCallback: { _, rect in whole(rect) }, arguments: [a.cropped(to: frameRect), b.cropped(to: frameRect), w, h, p])
    case "circle-open", "circle-close":
        return xfadeCircleKernel.apply(extent: frameRect, arguments: [a, b, w, h, (p - 0.5) * 3, mix.kind == "circle-close" ? 1.0 : 0.0])
    case "ripple":
        guard let wave = mix.shape else { return nil }
        return rippleKernel.apply(extent: frameRect, roiCallback: { _, rect in whole(rect) }, arguments: [
            a.cropped(to: frameRect), b.cropped(to: frameRect), CIVector(x: w, y: h, z: q, w: 0),
            CIVector(x: wave[0], y: wave[1], z: wave[2], w: wave[3]), mix.weights[k][0]])
    case "portal", "dream":
        guard let portal = mix.portal else { return nil }
        return portalPicture(a, b, portal, q).cropped(to: frameRect)
    case "shatter":
        guard let glass = mix.shatter, k < glass.frames.count else { return nil }
        let frame = glass.frames[k], size = frame[3], light = frame[4]
        let back = b.cropped(to: frameRect).transformed(by: CGAffineTransform(a: size, b: 0, c: 0, d: size, tx: w / 2 * (1 - size), ty: h / 2 * (1 - size)))
            .applyingFilter("CIColorMatrix", parameters: ["inputRVector": CIVector(x: light, y: 0, z: 0, w: 0), "inputGVector": CIVector(x: 0, y: light, z: 0, w: 0),
                                                          "inputBVector": CIVector(x: 0, y: 0, z: light, w: 0)]).cropped(to: frameRect)
        return shattered(a, glass, frame).composited(over: back).cropped(to: frameRect)
    default:
        guard let ops = mix.ops, k < ops.count else { return nil }
        var layer = CIImage(color: .clear).cropped(to: frameRect)
        for op in ops[k] {
            let crop = CGRect(x: op[1], y: h - op[2] - op[4], width: op[3], height: op[4])
            var piece = (op[0] < 0.5 ? a : b).cropped(to: crop)
            let at = (0..<4).map { CGPoint(x: op[5 + 2 * $0], y: h - op[6 + 2 * $0]) }  // top left, top right, bottom left, bottom right
            if at[0].y == at[1].y, at[2].y == at[3].y, at[0].x == at[2].x, at[1].x == at[3].x {
                // A rectangle (mirrored when its right side lands left): moved and scaled, no perspective.
                let sx = (at[1].x - at[0].x) / crop.width, sy = (at[0].y - at[2].y) / crop.height
                piece = piece.transformed(by: CGAffineTransform(a: sx, b: 0, c: 0, d: sy, tx: at[0].x - crop.minX * sx, ty: at[0].y - crop.maxY * sy))
            } else {
                piece = piece.applyingFilter("CIPerspectiveTransform", parameters: [
                    "inputTopLeft": CIVector(cgPoint: at[0]), "inputTopRight": CIVector(cgPoint: at[1]),
                    "inputBottomLeft": CIVector(cgPoint: at[2]), "inputBottomRight": CIVector(cgPoint: at[3])])
            }
            if op[17] != 1 || op[18] != 0 {
                // The page's back: value · show + add (lutrgb), alpha kept.
                piece = piece.applyingFilter("CIColorMatrix", parameters: [
                    "inputRVector": CIVector(x: op[17], y: 0, z: 0, w: 0), "inputGVector": CIVector(x: 0, y: op[17], z: 0, w: 0),
                    "inputBVector": CIVector(x: 0, y: 0, z: op[17], w: 0), "inputBiasVector": CIVector(x: op[18], y: op[18], z: op[18], w: 0)])
                    .applyingFilter("CIColorClamp")
            }
            let shown = CGRect(x: op[13], y: h - op[16], width: op[14] - op[13], height: op[16] - op[15]).intersection(frameRect)
            if shown.isEmpty { continue }
            layer = piece.cropped(to: shown).composited(over: layer)
        }
        return layer.cropped(to: frameRect)
    }
}

func drawFrame(_ f: Int) {
    var frame = black
    for (index, item) in plan.items.enumerated() {
        if index == (plan.finishAt ?? plan.items.count) { frame = projectFinish(frame, f) }
        let k = f - item.start
        if k >= item.frames {
            videos[index] = nil; masks[index] = nil; echoes[index] = nil
            if let path = changingPictures.removeValue(forKey: index) { pictures.removeValue(forKey: path) }
        }  // Finished: let its decoder and changing title textures go.
        if item.kind == "grade" {
            // An adjustment span (adjust_layer.py): everything drawn so far, graded, laid back over itself as strongly as it shows now.
            if k >= 0, k < item.frames, item.opacity[k] > 0.0005 { frame = weighted(graded(frame, item), item.opacity[k]).composited(over: frame) }
            // Its cinema bars (adjust_layer.bar_height): black strips this many pixels tall at the top and bottom.
            if k >= 0, k < item.frames, let bars = item.cinemaBars, bars[k] > 0 {
                let bar = CGFloat(bars[k]), black = CIImage(color: CIColor(red: 0, green: 0, blue: 0))
                frame = black.cropped(to: CGRect(x: 0, y: CGFloat(H) - bar, width: CGFloat(W), height: bar))
                    .composited(over: black.cropped(to: CGRect(x: 0, y: 0, width: CGFloat(W), height: bar))).composited(over: frame)
            }
            continue
        }
        guard k >= 0, k < item.frames, !givesWay(index, f) else { continue }
        if let mix = item.transition, k < mix.frames {
            // The two clips mixed as one layer (xfade), with the fill colour for a dip or flash, then blurred.
            let w = mix.weights[k]
            var layer = CIImage.empty().cropped(to: frameRect)
            let before = plan.items[index - 1]
            let parts: [(CIImage?, Double)] = [
                (posed(index - 1, f - before.start), w[0]), (posed(index, k), w[1]),
                (CIImage(color: CIColor(red: CGFloat(mix.fill[0]), green: CGFloat(mix.fill[1]), blue: CGFloat(mix.fill[2]))).cropped(to: frameRect), w[2]),
            ]
            if mix.kind == "split-screen", let states = mix.screen, let a = posed(index - 1, f - before.start), let b = posed(index, k) {
                // The new clip moved onto black, then the old one through its window over it (split_screen.build).
                let state = states[k]
                func shown(_ picture: CIImage, _ part: [Double]) -> CIImage {
                    let window = CGRect(x: part[0], y: Double(plan.height) - part[1] - part[3], width: part[2], height: part[3])
                    return picture.transformed(by: CGAffineTransform(translationX: part[4], y: -part[5])).cropped(to: window)
                }
                layer = shown(a, state.a).composited(over: shown(b, state.b).composited(over: CIImage(color: .black).cropped(to: frameRect)))
            } else if mix.kind == "split", let states = mix.split, let a = posed(index - 1, f - before.start), let b = posed(index, k) {
                layer = b
                let p = Double(k)/Double(mix.frames), eased = p*p*(3-2*p)
                for panel in states[k] {
                    let r = panel.rect, m = panel.move, gap = m[3]
                    if m[2] <= 0 { continue }
                    if let radius = mix.split_shadow, radius > 0 {
                        layer = splitShadowKernel.apply(extent: frameRect, arguments: [layer, CIVector(x: r[0]+m[0], y: r[1]+m[1], z: r[2], w: r[3]), Double(plan.height), radius, 0.22*eased*m[2]])!
                    }
                    let left = r[0] > 0 ? gap : 0, right = r[0]+r[2] < Double(plan.width) ? gap : 0
                    let top = r[1] > 0 ? gap : 0, bottom = r[1]+r[3] < Double(plan.height) ? gap : 0
                    let rect = CGRect(x: r[0]+left, y: Double(plan.height)-r[1]-r[3]+bottom, width: max(0,r[2]-left-right), height: max(0,r[3]-top-bottom))
                    let piece = a.cropped(to: rect).transformed(by: CGAffineTransform(translationX: m[0], y: -m[1]))
                    layer = weighted(piece, m[2]).composited(over: layer)
                }
            } else if mix.kind == "whip", let shift = mix.slide, let a = posed(index - 1, f - before.start), let b = posed(index, k) {
                // xfade slideleft: the old clip pushed out to the left as the new one comes in from the right.
                let p = shift[k], w = Double(plan.width)
                layer = a.transformed(by: CGAffineTransform(translationX: -(1 - p) * w, y: 0)).cropped(to: frameRect)
                    .composited(over: b.transformed(by: CGAffineTransform(translationX: p * w, y: 0)).cropped(to: frameRect))
            } else if mix.kind == "cross-zoom", let sizes = mix.zoom, let a = posed(index - 1, f - before.start), let b = posed(index, k) {
                // Into the old clip and out of the new, each streaked, faded across (moving_transitions.cross_zoom).
                let z = sizes[k]
                layer = weighted(streaked(a, z[0], z[2]), w[0]).applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: weighted(streaked(b, z[1], z[2]), w[1])])
            } else if movedKinds.contains(mix.kind ?? ""), let a = posed(index - 1, f - before.start), let b = posed(index, k), let moved = movedTransition(mix, k, a, b) {
                layer = moved
            } else if mix.kind == "light-wipe", let a = posed(index - 1, f - before.start), let b = posed(index, k) {
                guard let kernel = lightWipeKernel, let wiped = kernel.apply(extent: frameRect, arguments: [a, b, Double(plan.width), Double(plan.height), Double(k)/Double(mix.frames)]) else {
                    fatalError("Could not draw the light wipe; use the FFmpeg fallback")
                }
                layer = wiped
            } else {
                for (picture, amount) in parts where amount > 0.0005 {
                    if let picture { layer = weighted(picture, amount).applyingFilter("CIAdditionCompositing", parameters: [kCIInputBackgroundImageKey: layer]) }
                }
            }
            layer = layer.cropped(to: frameRect)
            if mix.blur[k] > 0.01, mix.kind == "whip" {
                layer = sidewaysKernel.apply(extent: frameRect, roiCallback: { _, rect in rect.insetBy(dx: -CGFloat(3 * mix.blur[k] + 2), dy: 0) }, arguments: [layer.clampedToExtent(), mix.blur[k]])!.cropped(to: frameRect)
            } else if mix.blur[k] > 0.01 {
                layer = layer.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: mix.blur[k]]).cropped(to: frameRect)
            }
            frame = laid(layer, over: frame, item)
        } else if let shown = posed(index, k) {
            frame = laid(shown, over: frame, item)
        }
    }
    if (plan.finishAt ?? plan.items.count) >= plan.items.count { frame = projectFinish(frame, f) }
    while !input.isReadyForMoreMediaData {
        if writer.status == .failed || writer.status == .cancelled { fail("Encoder stopped: \(String(describing: writer.error))") }
        usleep(200)
    }
    var buffer: CVPixelBuffer?
    guard CVPixelBufferPoolCreatePixelBuffer(nil, framePool, &buffer) == kCVReturnSuccess, let pixels = buffer else {
        fail("Ran out of frame memory.")
    }
    context.render(frame.cropped(to: frameRect), to: pixels, bounds: frameRect, colorSpace: nil)
    guard adaptor.append(pixels, withPresentationTime: CMTime(value: CMTimeValue(f - (plan.first ?? 0)), timescale: CMTimeScale(plan.fps))) else {
        fail("The encoder stopped: \(String(describing: writer.error))")
    }
    if f % 30 == 0 { print("frame \(f)"); fflush(stdout) }
}
if plan.measure == true { measureAndExit() }
for f in (plan.first ?? 0)..<max(plan.first ?? 0, plan.frames) {
    autoreleasepool { drawFrame(f) }
}
input.markAsFinished()
let finished = DispatchSemaphore(value: 0)
writer.finishWriting { finished.signal() }
finished.wait()
guard writer.status == .completed else { fail("Could not finish the file: \(String(describing: writer.error))") }
print("done")

