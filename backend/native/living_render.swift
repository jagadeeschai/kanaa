// Living pictures on the GPU (living_picture_service.py): a camera moves through a still picture split into three layers:
// the scene, what stands in it (trees, pillars) and people, each filled in behind the one before. Each has its own nearness for every pixel, so near things move more than far ones and what they uncover
// is real picture, not a stretched edge, and people can blow away as dust and leave the scene whole. Mist, dust and weather lie in the depth between: behind near things, over far ones.
// Usage: living_render WIDTH HEIGHT FOLDER
// FOLDER holds back, middle and front, each as .rgba (8-bit; alpha is the layer's edge, or in back,
// which has none, how far each thing counts as in front of words laid in the scene) and .f32 (nearness 0..1).
// `act.f32` and `held0.rgba`... are there when its people move by themselves (people_moves.py's record).
// `night.rgba` (its sky and the clouds in it) and `night.f32` (Night and its Lamps) are there when day turns to night in it.
// Each frame is 32 float32s on stdin (see Frame).
// With a second picture (its size and folder) the camera can fly on into it: each record is then this picture's Frame, the
// next one's, a Flight and four more numbers: how much of the frame this moment is, whether it is the frame's first and
// whether it is its last. Writes one RGBA frame each on stdout: alpha is what covers such words, moved.
// Or: living_render WIDTH HEIGHT video RECORDS MASK_WIDTH MASK_HEIGHT MASKS NEAR_WIDTH NEAR_HEIGHT NEARS [PLATE_WIDTH PLATE_HEIGHT PLATE SHEET_WIDTH SHEET_HEIGHT SHEETS]
// A real video instead of a picture (video_magic_service.py): its frames (BGRA) on stdin, and beside each one, from two pipes,
// what is cut out of it (three grey pictures one under another: the people, the ones the light and the dust are for, and where
// they are to be painted out) and how near everything is (grey). The camera is the video's own, so each layer lies where it was
// filmed. RECORDS holds a Frame and a Film for every frame; PLATE is the scene without them, seen from one of its
// moments, and SHEETS a small picture a frame (half floats): above, how far the plate gives there to fit, in shares of the width;
// below, how much lighter or darker the frame is.
import Foundation
import Metal
import MetalPerformanceShaders

func fail(_ words: String) -> Never { FileHandle.standardError.write((words + "\n").data(using: .utf8)!); exit(2) }
let arguments = CommandLine.arguments, filming = arguments.count > 4 && arguments[3] == "video"
guard arguments.count == 4 || arguments.count == 7 || (filming && [11, 17, 20, 21].contains(arguments.count)), let width = Int(arguments[1]), let height = Int(arguments[2]) else { fail("usage: living_render WIDTH HEIGHT FOLDER [WIDTH HEIGHT FOLDER]") }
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
    float weather;        // 0 none, 1 rain, 2 snow, 3 petals, 4 leaves, 5 fireflies, 6 glitter.
    float amount;         // 0..1
    float who;            // How near the people are: weather falls both behind and in front of them.
    float level;          // How bright the scene is, 0..1: petals at dusk are not lit like petals at noon.
    float dusted;         // The people turned to dust: 0 whole, 1 gone.
    float gold;           // 1: they go as gold dust, not in their own colours.
    float2 from, to;      // The box the people fill, in the picture's own pixels.
    float energy;         // 0 none, 1 ribbons of light round the people, 2 energy along their outline.
    float hue;            // Its colour: 0 gold, 1 blue, 2 rose, 3 fire.
    float night;          // How far night has fallen: 0 day, 1 night.
    float lamps;          // How many of the lights are on, 0..1. In a video, which has none: how still time stands (Still), for rain that hangs in the air is drops, not streaks.
    float2 pan;           // How far a video's own camera has turned the scene since its first frame, in pixels: what falls stays in the place, not on the lens.
};
// What only a video has: a picture's is all zero.
struct Film {
    float2 anchor;        // The middle of whom the dust is made of, so its grains sit on them as they move.
    float catching;       // 1: a grain keeps the place and colour it came loose with (blowing away); 0: it heads for where they are now.
    float painted;        // How much of the plate is seen where they were, 0..1.
    float4 a, b, c;       // This frame's pixel to the plate's (a homography's rows).
};
// Freeze time (time_stop.py): the world of another moment round somebody who goes on moving. `on` 0: it is the video's own.
struct Still {
    float on;
    float calm;           // How still the world stands, 0..1: its colours cool.
    float2 at;            // Where the ripple goes out from.
    float reach;          // How far it has come, in pixels.
    float wave;           // How strong it is, 0..1.
    float runs;           // 0: the world stands inside the ripple; 1: outside it, and inside it time runs again.
    float moment;         // Which of the video's frames the world is.
    float4 a, b, c;       // The world's pixel to the plate's.
};
// Teleport (teleport.py): a ring of sparks standing in space beside somebody, passing over them. `on` 0: there is none.
struct Ring {
    float2 at;            // Its middle, in pixels.
    float high;           // Half its height.
    float slim;           // Half its width, in half its height: it is turned to the camera.
    float on;             // 0: no ring now; else 1 and how much is left of the light round them, 0..1.
    float open;           // How much of it is open onto the other place, 0..1.
    float drawn;          // How much of the circle the first spark has drawn, 0..1.
    float side;           // 1: its near half is the right one; -1: the left one.
    float past;           // 0: they are here, whole; 1: only on its far side; 2: only through it.
    float power;          // How bright, 0..1.
    float floor;          // Where the ground they stand on is; far below the frame when it is not seen.
    float born;           // Seconds since its first spark.
    packed_float3 air;    // The other place's light.
    float seen;           // 1: there is a picture of the other place.
};
// Flying on into the next picture (fly_through.py). `on` 0: an ordinary frame.
struct Flight {
    float on;
    float back, middle, front;  // How much larger each layer is as the camera nears it, about `at`.
    float2 at;            // Where the camera heads, in this picture's pixels.
    float opened;         // 0..1: how far the distance has opened onto the next picture.
    float here;           // How near the next picture is: 1 is in place.
    packed_float3 place;  // This picture's pixel p is the next one's p · x + yz.
    float things, people; // How much of what stands and of the people is still to be seen.
    float reach;          // How wide the part of this picture that shows is, in its pixels.
    float2 soft;          // How far out of focus they are as they pass the lens, in the frame's pixels.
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
    float2 q = (p - c.pan - c.centre - c.shift * w) / (1.0 + c.zoom * w) + c.centre;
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

static float3 hash3(float2 p) { return float3(hash(p + 0.13), hash(p * 1.37 + 5.7), hash(p * 1.91 + 11.3)); }
// Where a point `near` the camera would be in a frame whose camera had not moved.
static float2 still(float2 p, float near, constant Frame &c) {
    float w = weight(near, c), swing = w - (c.pivot > 0.0 ? weight(c.pivot, c) : 0.0);
    return (p - c.pan - c.centre - c.shift * swing) / (1.0 + c.zoom * w) + c.centre;
}

// Rain at one distance: each column of a slanted grid has drops falling one after another at its own speed, each a
// streak as long as it falls while a film camera's shutter is open.
static float rain(float2 p, float near, float cell, float wide, float streak, float speed, constant Frame &c) {
    float2 q = still(p, near, c);
    q.x += q.y * 0.10;
    float total = 0.0, column = floor(q.x / cell), hangs = c.night > 0.0 ? 0.0 : c.lamps, length_ = mix(1.0, max(0.05, 2.6 * wide / streak), hangs);
    for (int x = -1; x <= 1; x++) {
        float col = column + float(x);
        float3 own = hash3(float2(col, c.seed + near * 31.0));
        float gap = streak * (2.2 + 2.4 * own.y), y = q.y - c.seconds * speed * (0.85 + 0.3 * own.x) + own.z * gap * 7.0, row = floor(y / gap);
        float3 drop = hash3(float2(col * 1.3 + near * 17.0, row));
        if (drop.x > 0.25 + 0.7 * c.amount) continue;
        float at = (col + 0.5 + 0.7 * (drop.y - 0.5)) * cell, along = (y / gap - row) * gap / (streak * (0.6 + 0.5 * drop.z));
        if (along > 1.0) continue;
        along = 1.0 - (1.0 - along) / length_;
        if (along < 0.0) continue;
        float across = abs(q.x - at) / (wide * (1.0 + 0.5 * hangs));
        total += (1.0 - smoothstep(0.35, 1.0, across)) * smoothstep(0.0, 0.75, along) * (1.0 - smoothstep(0.92, 1.0, along)) * (0.45 + 0.55 * drop.z);
    }
    return min(total, 1.0);
}

// Snow, petals or leaves at one distance, each swaying, turning and tumbling on its own way down. rgb is laid over by a.
static float4 falling(float2 p, float near, float cell, float size, float soft, float speed, int kind, constant Frame &c) {
    float2 q = still(p, near, c);
    q.x -= c.seconds * speed * (kind == 2 ? 0.12 : 0.28);  // A light wind.
    float4 out = 0.0;
    float column = floor(q.x / cell);
    for (int x = -1; x <= 1; x++) {
        float col = column + float(x);
        float3 own = hash3(float2(col * 1.7 + near * 23.0, c.seed));
        float y = q.y / cell - c.seconds * speed * (0.75 + 0.5 * own.x) / cell + own.y * 19.0, row = floor(y);
        for (int k = -1; k <= 1; k++) {
            float2 id = float2(col, row + float(k));
            float3 a = hash3(id + near * 41.0 + c.seed), b = hash3(id * 1.31 + near * 7.0 + 3.7);
            if (a.x > 0.12 + 0.6 * c.amount) continue;
            float swing = c.seconds * (0.7 + 0.9 * a.y) + a.z * 6.28;
            float2 at = float2((col + 0.5 + 0.3 * (b.x - 0.5) + 0.22 * sin(swing)) * cell, (float(k) + 0.5 + 0.3 * (b.y - 0.5) - (y - row)) * cell);
            float2 d = float2(q.x - at.x, -at.y);
            float r = size * (0.65 + 0.7 * b.z);
            if (dot(d, d) > r * r * 1.7) continue;
            float4 one;
            if (kind == 2) {
                one = float4(float3(0.95, 0.97, 1.0), (1.0 - smoothstep(1.0 - soft, 1.0, length(d) / r)) * (0.55 + 0.45 * a.y));
            } else {
                float turn = a.y * 6.28 + 0.8 * sin(swing * 0.9) + c.seconds * (a.z - 0.5) * 1.6;
                float tumble = cos(c.seconds * (0.9 + 1.3 * b.x) + b.y * 6.28), facing = mix(0.2, 1.0, abs(tumble));
                float2 u = float2(cos(turn) * d.x + sin(turn) * d.y, (cos(turn) * d.y - sin(turn) * d.x) / facing) / r;
                float along = clamp(0.5 * (u.x + 1.0), 0.0, 1.0), half_ = 0.0;
                float3 tint;
                if (kind == 3) {  // A rose petal: narrow where it grew, broad and a little notched at its lip, cupped.
                    half_ = 0.74 * pow(sin(3.1416 * pow(along, 1.45)), 0.72) + 0.02;
                    tint = mix(float3(0.93, 0.36, 0.50), float3(1.0, 0.80, 0.85), smoothstep(0.0, 1.0, along * 0.75 + 0.35 * b.z));
                    tint = mix(tint, float3(1.0, 0.94, 0.92), step(0.78, b.x) * 0.75);
                    tint *= 0.86 + 0.2 * smoothstep(0.0, 0.5, abs(u.y));
                } else {  // A leaf: pointed at both ends, its rib a shade darker.
                    half_ = 0.56 * pow(sin(3.1416 * pow(along, 0.8)), 1.15);
                    tint = b.x < 0.42 ? float3(0.80, 0.42, 0.11) : b.x < 0.72 ? float3(0.86, 0.62, 0.17) : float3(0.45, 0.46, 0.14);
                    tint *= 0.78 + 0.22 * smoothstep(0.0, 0.07, abs(u.y)) + 0.12 * u.y;
                }
                tint *= tumble > 0.0 ? 1.0 : 0.82;  // Its back is in its own shade.
                float edge = abs(u.x) < 1.0 ? abs(u.y) - half_ : 1.0;  // Soft inwards only: outside, a tip would drag a line.
                one = float4(tint, 1.0 - smoothstep(-soft * 1.5, 0.0, edge));
            }
            out = float4(mix(out.rgb, one.rgb, one.a / max(1e-4, one.a + out.a * (1.0 - one.a))), one.a + out.a * (1.0 - one.a));
        }
    }
    return out;
}

// Fireflies at one distance: each wanders within its own patch of air, glows for a moment and goes dark.
static float fireflies(float2 p, float near, float cell, float radius, constant Frame &c) {
    float2 q = still(p, near, c), home = floor(q / cell);
    float total = 0.0;
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
        float2 id = home + float2(x, y);
        float3 a = hash3(id + c.seed + near * 13.0), b = hash3(id * 1.23 + 8.1 + near);
        if (a.x > 0.18 + 0.6 * c.amount) continue;
        float t = c.seconds * (0.35 + 0.4 * a.y);
        float2 at = (id + 0.5 + 0.28 * float2(sin(t + a.z * 6.28) + 0.4 * sin(2.3 * t + b.x * 6.28), cos(0.8 * t + b.y * 6.28) + 0.4 * sin(1.9 * t + b.z * 6.28))) * cell;
        float d = distance(q, at) / radius;
        if (d > 9.0) continue;
        float glow = smoothstep(0.1, 0.9, 0.5 + 0.5 * sin(c.seconds * (0.9 + 1.1 * b.x) + b.y * 6.28));
        total += glow * (exp(-d * d * 1.6) + 0.22 * exp(-d * 0.75) * (1.0 - smoothstep(6.0, 9.0, d)));
    }
    return total;
}
// Glitter at one distance: points that sink slowly and flash as they turn, the brightest with four thin rays. Light in rgb; a: how much it covers.
static float4 glitter(float2 p, float near, float cell, float radius, constant Frame &c) {
    float2 q = still(p, near, c) - float2(6.0 * sin(c.seconds * 0.4 + near * 7.0), c.seconds * (9.0 + 16.0 * near)) * radius / 3.0, home = floor(q / cell);
    float4 total = 0.0;
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
        float2 id = home + float2(x, y);
        float3 a = hash3(id + c.seed * 1.7 + near * 11.0), b = hash3(id * 1.31 + 4.7 + near);
        if (a.x > 0.25 + 0.75 * c.amount) continue;
        float2 d = (q - (id + 0.2 + 0.6 * float2(a.y, a.z)) * cell) / (radius * (0.55 + 0.9 * b.x * b.x));
        float away = length(d);
        if (away > 9.0) continue;
        float turning = 0.5 + 0.5 * sin(c.seconds * (1.5 + 2.1 * b.y) + b.z * 6.28), flash = pow(turning, 4.0);  // Under one flash a second each.
        float rays = (exp(-abs(d.x) * 5.0 - abs(d.y) * 0.55) + exp(-abs(d.y) * 5.0 - abs(d.x) * 0.55)) * (1.0 - smoothstep(5.0, 9.0, away));
        float core = exp(-away * away * 1.5), light = flash * (core * 1.5 + rays * 0.95) + 0.16 * core, glow = flash * 0.20 * exp(-away * 0.8) * (1.0 - smoothstep(5.0, 9.0, away));
        float3 tint = a.z < 0.6 ? float3(1.0, 0.80, 0.34) : a.z < 0.85 ? float3(1.0, 0.95, 0.82) : float3(1.0, 0.72, 0.70);
        total += float4(mix(tint, float3(1.0), min(0.85, flash * core * core * 1.1)) * light + tint * glow, 0.55 * light + 0.8 * glow);
    }
    return total;
}
// People turned to dust. They are cut into grains a few pixels wide. A grain is part of the person until the wind, coming
// across them from one side, works it loose; then it is a point of its own (grainPoint), with its own speed and eddies.
static float grainSize(float2 size) { return max(2.0, 2.3 * max(size.x, size.y) / 1920.0); }
static float loose(float2 cell, float grain, float2 anchor, constant Frame &c) {  // How long since this grain came loose, 0..1; 0 or less: it has not.
    float2 at = (cell + 0.5) * grain, share = clamp((at + anchor - c.from) / max(float2(1.0), c.to - c.from), 0.0, 1.0);
    float order = 0.58 * (1.0 - share.x) + 0.10 * share.y + 0.16 * smoothstep(0.25, 0.75, cloud(at / (45.0 * grain) + c.seed)) + 0.13 * hash(cell + 0.71);
    return (c.dusted - order * 0.57) / 0.44;
}
static float2 eddy(float2 p) {  // The way round a hill of noise, never into it.
    float e = 0.3, a = noise(p);
    return float2(noise(p + float2(0, e)) - a, a - noise(p + float2(e, 0))) / e;
}
// How far the light round them has gone with them, here: 0 as it was, 1 only the scene is left. As loose(), without its grain.
static float faded(float2 at, float grain, float2 anchor, constant Frame &c) {
    float2 share = clamp((at - c.from) / max(float2(1.0), c.to - c.from), 0.0, 1.0);
    float order = 0.58 * (1.0 - share.x) + 0.10 * share.y + 0.16 * smoothstep(0.25, 0.75, cloud((at - anchor) / (45.0 * grain) + c.seed)) + 0.065;
    return smoothstep(-0.05, 0.30, (c.dusted - order * 0.57) / 0.44);
}
struct Grain { float4 place [[position]]; float size [[point_size]]; float4 colour; float glow; float wide; /* The size again: a fragment cannot read point_size. */ };
static Grain nowhere() { Grain out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.size = 1.0; out.colour = 0.0; out.glow = 0.0; out.wide = 1.0; return out; }
// A grain of the colour `one` that came loose from `at`, `age` of the way to nothing.
static Grain blown(float2 cell, float2 at, float4 one, float near, float age, float grain, float2 size, constant Frame &c) {
    Grain out = nowhere(); float unit = max(size.x, size.y) / 1920.0;
    float3 own = hash3(cell * 1.17 + 3.3), also = hash3(cell * 2.31 + 9.1);
    // Off with a tug, then away on the wind, up a little; the eddies carry neighbours together, so it streams.
    float reach = (0.35 + 0.9 * own.x * own.x + 0.25 * own.y) * 780.0 * pow(age, 1.55);
    float2 went = reach * normalize(float2(1.0, -0.30 - 0.40 * own.z));
    float2 on = (at + went * unit * 0.6) / unit;
    went += eddy(on / 210.0 + float2(-c.seconds * 0.35, c.seed)) * 135.0 * age + eddy(on / 62.0 + float2(-c.seconds * 0.7, c.seed * 2.0)) * 34.0 * age;
    went += (also.xy - 0.5) * 46.0 * age;
    float2 q = at + went * unit;
    float w = weight(near, c), swing = w - (c.pivot > 0.0 ? weight(c.pivot, c) : 0.0);
    float2 p = ((q - c.centre) * (1.0 + c.zoom * w) + c.shift * swing) * c.base + c.centre;  // As found() goes back.
    float big = 1.0 + 1.1 * pow(also.z, 6.0);  // A few larger flakes among them.
    float across_ = grain * c.base * mix(1.35, (0.55 + 0.55 * own.y) * big, smoothstep(0.0, 0.45, age));
    float3 dim = one.rgb, lit = mix(dim, float3(c.light) * (0.30 + 0.75 * dot(dim, float3(0.30, 0.59, 0.11))) + 0.10, 0.4 * smoothstep(0.1, 0.8, age));
    float glint = pow(0.5 + 0.5 * sin(c.seconds * (5.0 + 8.0 * own.z) + also.x * 40.0), 8.0);
    float turned = c.gold * smoothstep(0.0, 0.22, age);
    lit = mix(lit, mix(float3(0.80, 0.47, 0.15), float3(1.0, 0.88, 0.60), 0.25 * own.x + 0.75 * glint), turned);
    out.glow = turned * (0.10 + 0.55 * glint);
    out.size = across_ * (out.glow > 0.02 ? 4.0 : 1.0) + 1.0; out.wide = out.size;
    out.colour = float4(lit, one.a * (1.0 - smoothstep(0.50 + 0.42 * also.y, 1.0, age)));
    out.place = float4(p.x / size.x * 2.0 - 1.0, 1.0 - p.y / size.y * 2.0, 0.0, 1.0);
    return out;
}
vertex Grain grainPoint(uint id [[vertex_id]], texture2d<float> front [[texture(0)]], texture2d<float> near [[texture(1)]], constant Frame &c [[buffer(0)]]) {
    float2 size = float2(front.get_width(), front.get_height());
    float grain = grainSize(size);
    uint across = uint(ceil(size.x / grain));
    float2 cell = float2(id % across, id / across), at = (cell + 0.5) * grain;
    float age = loose(cell, grain, float2(0.0), c);
    if (age <= 0.0 || age >= 1.0 || any(at < c.from - grain) || any(at > c.to + grain)) return nowhere();
    float4 one = front.sample(smooth, at);
    return one.a < 0.05 ? nowhere() : blown(cell, at, one, near.sample(nearness, at).r, age, grain, size, c);
}
// In a video whoever turns to dust goes on moving, and so does the camera. The grid of grains sits on them; each grain keeps
// the colour and the place in the scene it had when it came loose.
struct Kept { float2 at; float2 spare; float4 colour; };
static float2 cellOf(uint id, float2 size, float grain) { uint2 many = uint2(ceil(size / grain)); return float2(int2(id % many.x, id / many.x) - int2(many / 2)); }
kernel void keepGrains(texture2d<float> front [[texture(0)]], device Kept *kept [[buffer(1)]], constant Frame &c [[buffer(0)]], constant Film &film [[buffer(4)]], uint id [[thread_position_in_grid]]) {
    float2 size = float2(front.get_width(), front.get_height()); float grain = grainSize(size);
    float2 cell = cellOf(id, size, grain), at = (cell + 0.5) * grain + film.anchor;
    if (film.catching > 0.5 && loose(cell, grain, film.anchor, c) > 0.0) return;
    bool inside_ = all(at >= 0.0) && all(at <= size) && all(at >= c.from - grain) && all(at <= c.to + grain);
    kept[id].at = at - c.pan; kept[id].colour = inside_ ? front.sample(smooth, at) : float4(0.0);
}
vertex Grain keptPoint(uint id [[vertex_id]], constant Kept *kept [[buffer(1)]], constant Frame &c [[buffer(0)]], constant Film &film [[buffer(4)]], constant float2 &size [[buffer(2)]]) {
    float grain = grainSize(size); float2 cell = cellOf(id, size, grain);
    float age = loose(cell, grain, film.anchor, c); float4 one = kept[id].colour;
    return age <= 0.0 || age >= 1.0 || one.a < 0.05 ? nowhere() : blown(cell, kept[id].at + c.pan, one, c.who, age, grain, size, c);
}
fragment float4 grainDrawn(Grain in [[stage_in]], float2 where [[point_coord]]) {
    float d = length(where - 0.5) * in.wide, r = (in.wide - 1.0) * (in.glow > 0.02 ? 0.125 : 0.5);
    float cover = (1.0 - smoothstep(r - 0.6, r + 0.5, d)) * in.colour.a;
    float halo = in.glow > 0.02 ? in.glow * pow(max(0.0, 1.0 - d / (in.wide * 0.5)), 2.5) * in.colour.a : 0.0;
    return float4(in.colour.rgb * cover + float3(1.0, 0.66, 0.28) * halo * 0.6, cover);  // The halo is light, so it covers nothing.
}
// The people as they are now: what has not come loose, under the grains that have.
static float4 dust(texture2d<float> front, texture2d<float> grains, float2 q, uint2 id, constant Frame &c, float2 anchor, float2 size) {
    float grain = grainSize(size);
    float4 whole = c.dusted >= 1.0 || loose(floor((q - anchor) / grain), grain, anchor, c) > 0.0 ? float4(0.0) : sharp(front, q), over = grains.read(id);
    float a = over.a + whole.a * (1.0 - over.a);
    return a > 0.001 || over.r > 0.0 ? float4((over.rgb + whole.rgb * whole.a * (1.0 - over.a)) / max(a, 0.02), max(a, min(0.02, over.r))) : float4(0.0);
}
// Ribbons of light circling the people: each a long exposure of a light that flies round them, behind and in front.
constant uint STRANDS = 5, STEPS = 160, SPARKS = 260;
struct Path { float2 at; float z; };  // In the picture's pixels; z is 1 nearest the camera, -1 farthest behind.
static Path flown(float u, uint strand, constant Frame &c, float2 size) {
    float3 own = hash3(float2(float(strand) * 3.7 + 1.0, c.seed));
    float2 box = c.to - c.from;
    float turn = u * (strand % 2 == 0 ? 1.0 : -1.0) + own.x * 6.28, z = sin(turn);
    float wide = min(0.5 * box.x * (1.12 + 0.22 * own.y) + 0.07 * box.y, 0.44 * size.x) * (1.0 + 0.12 * sin(u * 0.61 + own.z * 6.28));
    // Up and down them as it goes round, tipped a little this way and that. In front it stays below their faces.
    float height = c.from.y + box.y * (0.69 + 0.24 * sin(u * 0.33 + own.y * 6.28 + float(strand) * 1.26));
    float2 at = float2(0.5 * (c.from.x + c.to.x) + wide * cos(turn), height + wide * (0.30 * z + 0.16 * sin(own.z * 40.0) * cos(turn) + 0.035 * sin(u * 2.7 + own.x * 9.0)));
    float highest = c.from.y + 0.40 * box.y + 0.10 * wide * z, over = highest - at.y;
    if (z > -0.3 && over > 0.0) at.y += over * smoothstep(-0.3, 0.2, z) * 0.85;
    return { at, z };
}
static float2 shown(float2 q, float near, constant Frame &c) {  // Where the camera sees it: as found() goes back.
    float w = weight(near, c), swing = w - (c.pivot > 0.0 ? weight(c.pivot, c) : 0.0);
    return ((q - c.centre) * (1.0 + c.zoom * w) + c.shift * swing) * c.base + c.centre;
}
static float headed(float seconds, uint strand, constant Frame &c) { return seconds * (2.5 + 1.1 * hash(float2(float(strand) * 5.1, c.seed + 2.0))); }
struct Light { float4 place [[position]]; float across; float along; float z; float power; float seed; };
vertex Light ribbonPoint(uint id [[vertex_id]], uint strand [[instance_id]], constant Frame &c [[buffer(0)]], constant float2 &size [[buffer(1)]]) {
    float unit = max(size.x, size.y) / 1920.0, along = float(id / 2) / float(STEPS - 1), side = id % 2 == 0 ? -1.0 : 1.0;
    float length_ = min(3.9, headed(max(0.0, c.seconds - 0.25), strand, c));
    float u = headed(c.seconds, strand, c) - length_ * (1.0 - along);
    Path here = flown(u, strand, c, size), next = flown(u + 0.02, strand, c, size);
    float near = clamp(c.who + 0.16 * here.z, 0.0, 1.2), nextNear = clamp(c.who + 0.16 * next.z, 0.0, 1.2);
    float2 p = shown(here.at, near, c), q = shown(next.at, nextNear, c), way = normalize(q - p + float2(1e-4, 0.0));
    float tall = clamp((c.to.y - c.from.y) / (900.0 * unit), 0.45, 1.3);
    float wide = (strand < 3 ? 78.0 : 40.0) * unit * tall * (1.0 + 0.35 * here.z) * (0.30 + 0.70 * pow(along, 0.7)) * (1.0 - 0.62 * smoothstep(0.80, 1.0, along));
    p += float2(-way.y, way.x) * wide * side;
    Light out; out.place = float4(p.x / size.x * 2.0 - 1.0, 1.0 - p.y / size.y * 2.0, 0.0, 1.0);
    out.across = side; out.along = along; out.z = here.z; out.seed = u;
    out.power = (strand < 3 ? 1.0 : 0.6) * pow(along, 1.7) * (0.72 + 0.28 * here.z) * smoothstep(0.2, 1.1, c.seconds);
    return out;
}
static float4 placed(float core, float halo, float z) { float front = smoothstep(-0.10, 0.10, z); return float4(core * front, halo * front, core * (1.0 - front), halo * (1.0 - front)); }
fragment float4 ribbonDrawn(Light in [[stage_in]]) {
    // Fine threads that weave about each other, bound at the head, loosening along the tail.
    float loose_ = 0.06 + 0.34 * pow(1.0 - in.along, 0.8), core = 0.0;
    for (int k = 0; k < 4; k++) {
        float at = loose_ * sin(in.seed * (1.7 + 0.6 * float(k)) + float(k) * 1.9), thin = 0.018 + 0.012 * float(k == 0);
        float d = (in.across - at) / thin;
        core += exp(-d * d) * (k == 0 ? 1.0 : 0.45);
    }
    // The silk between them, lined like brushed light.
    float inside_ = 1.0 - smoothstep(loose_ * 0.75, loose_ * 1.15 + 0.02, abs(in.across));
    core += inside_ * (0.05 + 0.20 * pow(noise(float2(in.across * 34.0 + 0.6 * sin(in.seed * 1.7), in.seed * 1.2)), 2.0)) * (0.4 + 0.6 * in.along);
    float v = in.across, edge = 1.0 - v * v, halo = edge * edge * exp(-v * v * 5.0);
    float tip = (1.0 - smoothstep(0.93, 1.0, in.along + 0.05 * abs(in.across))) * (1.0 + 0.9 * smoothstep(0.75, 0.95, in.along));
    return placed(core * in.power * tip, halo * in.power * tip * 0.55, in.z);
}
struct Spark { float4 place [[position]]; float size [[point_size]]; float z; float power; float wide; };
vertex Spark sparkPoint(uint id [[vertex_id]], uint strand [[instance_id]], constant Frame &c [[buffer(0)]], constant float2 &size [[buffer(1)]]) {
    float unit = max(size.x, size.y) / 1920.0;
    float3 own = hash3(float2(float(id), float(strand) * 7.3 + c.seed));
    float life = 0.7 + 1.5 * own.x, turn = c.seconds / life + own.y, age = fract(turn), born = c.seconds - age * life;
    float3 again = hash3(float2(float(id) * 1.3 + floor(turn) * 17.0, float(strand) + 4.0));
    Spark out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.size = 1.0; out.z = 0.0; out.power = 0.0; out.wide = 1.0;
    if (born < 0.3 || again.x > 0.7) return out;
    Path from = flown(headed(born, strand, c), strand, c, size), ahead = flown(headed(born, strand, c) + 0.05, strand, c, size);
    float2 went = (ahead.at - from.at) * 3.2 * (1.0 - exp(-2.2 * age)) * again.y + (hash3(float2(id, strand) + 1.7).xy - 0.5) * 95.0 * unit * age + float2(0.0, 55.0 * unit * age * age * life);
    float2 p = shown(from.at + went, clamp(c.who + 0.16 * from.z, 0.0, 1.2), c);
    out.z = from.z; out.power = pow(1.0 - age, 1.6) * (0.5 + 0.5 * sin(c.seconds * (9.0 + 14.0 * again.z) + own.z * 6.28)) * (0.75 + 0.25 * from.z);
    out.size = (5.0 + 9.0 * pow(own.z, 3.0)) * unit * (1.0 + 0.3 * from.z) + 1.0; out.wide = out.size;
    out.place = float4(p.x / size.x * 2.0 - 1.0, 1.0 - p.y / size.y * 2.0, 0.0, 1.0);
    return out;
}
fragment float4 sparkDrawn(Spark in [[stage_in]], float2 where [[point_coord]]) {
    float d = length(where - 0.5) * 2.0;
    return placed(exp(-d * d * 14.0) * in.power * 1.3, pow(max(0.0, 1.0 - d), 2.0) * in.power * 0.5, in.z);
}
static float3 hued(float hue) { return hue < 0.5 ? float3(1.0, 0.54, 0.13) : hue < 1.5 ? float3(0.22, 0.58, 1.0) : hue < 2.5 ? float3(1.0, 0.30, 0.58) : float3(1.0, 0.27, 0.03); }
static float3 lights(float core, float halo, float3 tint) {  // Bright light loses its colour at its heart.
    return 1.0 - exp(-(tint * halo * 1.5 + mix(tint, float3(1.0), 0.55) * core * 1.9));
}
static float3 over_(float3 colour, float3 light) { return 1.0 - (1.0 - colour) * (1.0 - clamp(light, 0.0, 1.0)); }
// Energy along the outline, `away` pixels (of a 1920 frame) from the people: tongues of light streaming up, and fine arcs.
static float2 burning(float2 q, float away, constant Frame &c) {
    float2 on = q / 74.0;
    float2 bent = on + 0.55 * eddy(on * 0.8 + float2(0.0, c.seconds * 0.8));
    float tongue = cloud(bent * float2(1.35, 0.62) + float2(c.seed, c.seconds * 1.25)), reach = 7.0 + 62.0 * smoothstep(0.36, 0.78, tongue);
    float halo = 0.75 * exp(-away / reach) + 0.22 * exp(-away / 60.0);
    float line = 1.0 - abs(2.0 * noise(bent * 1.9 + float2(c.seed * 3.0, c.seconds * 1.7)) - 1.0);
    float core = exp(-away / 3.2) * (0.35 + 0.9 * tongue) + pow(line, 22.0) * exp(-away / 26.0) * 0.9;
    return float2(core, halo);
}
// ---- The ring of a teleport. A place on it is told as (u, v): 1 from its middle is the circle; u > 0 is its near half.
constant float DEEP = 0.30;  // How strongly the near half is larger than the far one.
static float2 onRing(float2 p, constant Ring &r) {
    float2 d = (p - r.at) * float2(r.side, 1.0) / r.high;
    float bends = d.x * DEEP * sqrt(1.0 - r.slim * r.slim) / r.slim;  // Far out on its far side there is no such place; it only has to go on smoothly.
    float u = d.x / r.slim / (bends > -0.4 ? 1.0 + bends : 0.6 * exp((bends + 0.4) / 0.6)), k = DEEP * sqrt(1.0 - r.slim * r.slim);
    return float2(u, d.y * (1.0 - u * k));
}
/** Where a place on the ring, and `out` from it, is seen; z > 0 is nearer than its middle. All in half heights of it. */
static float3 offRing(float2 uv, float away, float slim, float side) {
    float turned = sqrt(1.0 - slim * slim), x = uv.x * slim + away * turned, z = uv.x * turned - away * slim, s = 1.0 / max(0.25, 1.0 - DEEP * z);
    return float3(x * side * s, uv.y * s, z);
}
static float2 spun(float2 v, float by) { float c = cos(by), s = sin(by); return float2(v.x * c - v.y * s, v.x * s + v.y * c); }
constant float3 FIRE = float3(1.0, 0.54, 0.14);
/** The light at a strength of 0 to about 2: a deep ember, its own colour, then nearly white at its heart. As portal.glsl. */
static float3 ember(float e) {
    float3 c = FIRE * FIRE * sqrt(FIRE) * smoothstep(0.0, 0.45, e);
    c = mix(c, FIRE * sqrt(FIRE) * 1.7, smoothstep(0.30, 0.95, e));
    return mix(c, mix(FIRE, float3(1.0), 0.45) * 2.5, smoothstep(0.95, 1.9, e));
}
struct Flung { float4 place [[position]]; float2 p; float4 line [[flat]]; float wide [[flat]]; float bright [[flat]]; float z [[flat]]; };
/** One spark's streak: shed where the ring was when it was born, then on its own way through the air, down to the ground and up again. */
vertex Flung flungPoint(uint id [[vertex_id]], uint one [[instance_id]], constant float *records [[buffer(0)]], constant float4 &now [[buffer(1)]], constant float2 &size [[buffer(2)]]) {
    Flung out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.p = 0.0; out.line = 0.0; out.wide = 1.0; out.bright = 0.0; out.z = 0.0;
    uint index = uint(now.x); float fps = now.y, unit = max(size.x, size.y) / 1920.0;
    constant Ring &is = *(constant Ring *)(records + index * 64 + 48);
    float3 own = hash3(float2(float(one), 3.7)), time = 0.0;
    float life = 0.30 + 0.62 * own.x * own.x, turn = floor(is.born / life - own.y), born = (turn + own.y) * life, age = is.born - born;
    if (born < 0.0 || age * fps > now.x) return out;
    uint then = uint(clamp(now.x - age * fps + 0.5, 0.0, now.x));
    constant Ring &r = *(constant Ring *)(records + then * 64 + 48);
    float large = clamp(r.high / (450.0 * unit), 0.35, 1.0);  // A small ring sheds fewer, and finer ones.
    if (r.on < 0.5 || r.power < 0.05 || float(one) > 3000.0 * large) return out;
    float2 carried = float2(records[index * 64 + 30], records[index * 64 + 31]) - float2(records[then * 64 + 30], records[then * 64 + 31]);
    float3 luck = hash3(float2(float(one) * 1.7 + 5.0, turn * 13.0 + 1.0)), more = hash3(float2(float(one) * 0.9 + 77.0, turn * 7.0 + 3.0));
    float at = 6.2831853 * (r.drawn < 0.995 ? r.drawn - 0.10 * luck.x * luck.x : luck.x) - 1.5707963;
    float2 away = float2(cos(at), sin(at)), along = float2(-away.y, away.x);
    // Off along the circle, a little outward and to either side; slowed by the air, drawn down.
    float quick = 1.1 + 2.9 * luck.y * luck.y, aside = -0.10 + 1.0 * more.x * more.x, off = (more.y - 0.5) * 1.1;
    float ground = (r.floor - r.at.y) / r.high;
    float3 seen[2];
    for (int k = 0; k < 2; k++) {
        float a = k == 0 ? max(0.0, age - 0.030) : age, e = (1.0 - exp(-2.6 * a)) / 2.6;
        float2 uv = away * (1.0 + aside * e) + along * quick * e + float2(0.0, 1.15 * a * a);
        if (uv.y > ground) uv.y = ground - 0.30 * min(uv.y - ground, 0.5);  // Up again from the ground.
        seen[k] = offRing(uv, off * e, r.slim, r.side);
    }
    float2 from = r.at + carried + seen[0].xy * r.high, to = r.at + carried + seen[1].xy * r.high, way = to - from;
    float left = 1.0 - age / life, reach = length(way);
    out.z = seen[1].z; out.wide = max(0.75, unit * mix(0.5, 1.0, large) * (0.9 + 1.7 * more.z * more.z * more.z) * (1.0 + 0.5 * out.z));
    out.bright = pow(left, 1.25) * (0.55 + 1.0 * luck.z) * (0.7 + 0.6 * hash(float2(float(one), floor(is.born * 24.0)))) * r.power;
    out.line = float4(from, to);
    way = reach > 1e-3 ? way / reach : float2(1.0, 0.0);
    float room = 5.0 * out.wide; float2 corner = float2(id & 1, id >> 1);
    out.p = mix(from - way * room, to + way * room, corner.x) + float2(-way.y, way.x) * room * (2.0 * corner.y - 1.0);
    out.place = float4(out.p.x / size.x * 2.0 - 1.0, 1.0 - out.p.y / size.y * 2.0, 0.0, 1.0);
    return out;
}
fragment float4 flungDrawn(Flung in [[stage_in]]) {
    float2 way = in.line.zw - in.line.xy;
    float share = clamp(dot(in.p - in.line.xy, way) / max(dot(way, way), 1e-4), 0.0, 1.0), off = length(in.p - in.line.xy - way * share) / in.wide;
    float e = 1.5 * in.bright * (0.30 + 0.70 * share) * (exp(-off * off) + 0.14 * exp(-off * 0.9)), front = smoothstep(-0.05, 0.05, in.z);
    return float4(e * front, 0.0, e * (1.0 - front), 0.0);
}
/** The fire of the ring itself: strands flung round it and outward, `off` pixels outside the circle. As portal.glsl's. */
static float fireOf(float2 uv, float off, constant Ring &r) {
    float far = max(length(uv), 1e-3), now = r.born; float2 away = uv / far;
    float thick = 0.034 * r.high * (1.0 + 0.30 * uv.x / far), y = clamp(off / thick, -40.0, 40.0);
    float2 one = spun(away, -5.2 * now - 0.05 * y), other = spun(away, -3.1 * now - 0.11 * y);
    float strands = smoothstep(0.36, 0.66, 0.6 * cloud(one * (5.6 + 2.1 * y) + float2(3.0, 0.7 * now)) + 0.4 * cloud(other * (9.0 + 3.7 * y) + 11.0));
    float wisps = smoothstep(0.42, 0.78, cloud(other * (3.3 + 0.55 * y) + 21.0));
    float fire = exp(-y * y * 0.8) * (0.20 + 1.6 * strands) + (0.25 + 0.75 * strands) * wisps * (y > 0.0 ? 1.4 * exp(-0.45 * y) : 0.8 * exp(1.1 * y));
    float halo = 0.30 * exp(-abs(y) / 4.0) + 0.10 * exp(-abs(y) / 13.0);
    // While it is being drawn: only as far as the point that draws it, which is the brightest.
    float share = fract((atan2(uv.y, uv.x) + 1.5707963) / 6.2831853), back = r.drawn - share, drawing = 1.0 - smoothstep(0.92, 1.0, r.drawn);
    float past = 6.2831853 * min(max(-back, 0.0), 1.0 - share), missing = (back > 0.0 ? 0.0 : past) * r.high / thick;
    fire *= mix(1.0, exp(-missing * missing * 0.8) * smoothstep(0.0, 0.05, r.drawn), drawing) * (1.0 + 1.5 * drawing * exp(-max(back, 0.0) / 0.04));
    halo *= mix(1.0, exp(-missing / 7.0) * smoothstep(0.0, 0.2, r.drawn), drawing);
    return (fire + halo) * r.power;
}
/** The way into a cut-out from its edge; nothing well inside it or outside. Its last pixels still have something of what was behind it. */
static float2 inward(texture2d<float> cut, float2 p, float by) {
    float2 way = float2(cut.sample(smooth, p + float2(by, 0.0)).a - cut.sample(smooth, p - float2(by, 0.0)).a, cut.sample(smooth, p + float2(0.0, by)).a - cut.sample(smooth, p - float2(0.0, by)).a);
    float much = length(way);
    return much > 0.05 ? way / much * min(1.0, 3.0 * much) : float2(0.0);
}
/** What is seen through it: the other place, a window that is always there while the ring passes before it; or only light. */
static float3 beyond(texture2d<float> place, float2 p, float2 size, float r1, constant Ring &r) {
    float3 colour; float rim = exp(-max(0.0, r.open - r1) / 0.10);
    if (r.seen > 0.5) {
        float2 there = float2(place.get_width(), place.get_height()); float fit = min(there.x / size.x, there.y / size.y) * 0.94;
        float2 q = ((p - 0.5 * size) - 0.10 * (r.at - 0.5 * size)) * fit * (1.0 - 0.10 * rim) + 0.5 * there;
        q = there - abs(there - fmod(abs(q), 2.0 * there));
        colour = place.sample(smooth, q).rgb;
    } else {
        float2 on = (p - r.at) / r.high; float drift = cloud(on * 1.1 + float2(0.35 * r.born, -0.7 * r.born));
        colour = mix(float3(0.93, 0.56, 0.22), float3(1.0, 0.95, 0.84), smoothstep(0.05, 1.0, 0.8 * drift + 0.75 * (1.0 - r1)));
    }
    return over_(colour, FIRE * 0.55 * rim);
}
// Day to night (day_night_service.py): evening falls over the picture, its sky goes to dusk and then to stars, and lights
// come on one after another: far off across the land, oil lamps on the ground, or bulbs out of focus behind somebody.
struct Night { packed_float3 tone; float horizon; packed_float3 moon; float lamps; float spare[8]; };
struct Lamp { float2 at; float near; float size; float when; float kind; float own; float power; };
static float3 straight(float3 c) { return pow(max(c, 0.0), float3(2.2)); }
static float3 coded(float3 c) { return pow(clamp(c, 0.0, 1.0), float3(1.0 / 2.2)); }
static float3 evening(float n) {  // What is left of the daylight: gold first, then blue, then the moon.
    float3 keys[4] = {float3(1.0), float3(0.96, 0.68, 0.46), float3(0.23, 0.27, 0.40), float3(0.066, 0.092, 0.170)};
    float at[4] = {0.0, 0.30, 0.64, 1.0};
    int k = n < at[1] ? 0 : n < at[2] ? 1 : 2; float f = clamp((n - at[k]) / (at[k + 1] - at[k]), 0.0, 1.0);
    return exp(mix(log(keys[k]), log(keys[k + 1]), f));
}
static float alight(constant Lamp &l, constant Frame &c) { return smoothstep(0.0, 0.07, c.lamps * 1.07 - l.when) * (l.kind > 0.5 && l.kind < 1.5 ? 0.86 + 0.14 * sin(c.seconds * (7.0 + 5.0 * l.own) + l.own * 40.0) * sin(c.seconds * 3.1 + l.own * 17.0) : 1.0); }
// A colour of the picture as it looks now, `glow` of lamplight on it; `lift`: how much better than the land it is lit.
static float3 relit(float3 colour, float lift, float glow, constant Frame &c, constant Night &night) {
    float n = c.night; float3 own = straight(colour) / mix(float3(1.0), float3(night.tone), 0.7 * smoothstep(0.25, 0.8, n));
    float grey = dot(own, float3(0.2126, 0.7152, 0.0722));
    own = mix(own, float3(grey), 0.30 * n) / (1.0 + 1.6 * n * max(0.0, grey - 0.22));  // No sunlit edges at night.
    return coded(own * (evening(n) * mix(1.0, lift, n) + glow * float3(1.0, 0.52, 0.20)));
}
static float lampglow(float2 q, bool upright, float2 size, constant Frame &c, constant Night &night, constant Lamp *lamps) {
    float glow = 0.0, longest = max(size.x, size.y); int count = int(night.lamps);
    for (int n = 0; n < count; n++) {
        if (lamps[n].kind < 0.5) continue;
        float on = alight(lamps[n], c); if (on <= 0.0) continue;
        if (lamps[n].kind > 1.5) { glow += upright ? 0.012 * on : 0.004 * on; continue; }
        float2 d = (q - lamps[n].at * size) / longest; float reach = lamps[n].size * (upright ? 26.0 : 13.0);
        if (upright) d.y = d.y < 0.0 ? d.y * 0.55 : d.y * 1.5; else d.y *= 2.3;
        glow += on * (upright ? 0.13 : 0.46) / (1.0 + dot(d, d) / (reach * reach) + pow(dot(d, d) / (reach * reach), 2.0) * 0.4);
    }
    return glow;
}
static float starry(float2 q, float cell, float least, constant Frame &c) {
    float2 id = floor(q / cell); float3 own = hash3(id + c.seed * 3.1), also = hash3(id * 1.7 + 4.4);
    if (own.z < least) return 0.0;
    float bright = 0.18 + 0.82 * pow(also.x, 5.0), r = (0.75 + 0.95 * bright) * (cell > 20.0 ? 1.0 : 0.8), d = distance(q / cell - id, 0.15 + 0.7 * own.xy) * cell / r;
    return bright * exp(-d * d) * (0.72 + 0.28 * sin(c.seconds * (1.5 + 3.5 * also.y) + also.z * 40.0));
}
static float3 heaven(float3 day, float clouds, float2 b, float2 size, constant Frame &c, constant Night &night) {
    float n = c.night, longest = max(size.x, size.y), unit = longest / 1920.0, h = clamp(b.y / size.y / max(0.2, night.horizon), 0.0, 1.0);
    float3 dusk = mix(float3(0.040, 0.075, 0.215), float3(0.25, 0.165, 0.20), pow(h, 1.8)) + float3(0.52, 0.20, 0.035) * pow(h, 5.0) + clouds * mix(float3(0.09, 0.05, 0.09), float3(0.36, 0.13, 0.05), h);
    float3 dark = mix(float3(0.0035, 0.0075, 0.026), float3(0.019, 0.032, 0.076), pow(h, 1.5)) + float3(0.030, 0.013, 0.006) * pow(h, 9.0);
    float2 way = b / (330.0 * unit); float band = exp(-pow((way.x * 0.62 + way.y - 2.3) * 0.95, 2.0));  // A breath of the Milky Way.
    dark += float3(0.010, 0.011, 0.017) * band * smoothstep(0.3, 0.75, cloud(way * 1.9 + c.seed));
    float shown = smoothstep(0.62, 0.98, n) * (1.0 - 0.92 * clouds) * (1.0 - 0.85 * pow(h, 4.0));
    dark += (starry(b / unit, 27.0, 0.42, c) * 0.95 + starry(b / unit + 7.0, 12.0, 0.55 - 0.25 * band, c) * 0.24) * shown * float3(0.90, 0.95, 1.0);
    dark += clouds * float3(0.012, 0.017, 0.030);
    float3 out = mix(straight(day) * evening(n) * mix(1.0, 1.5, n), mix(dusk, dark, smoothstep(0.55, 0.95, n)), smoothstep(0.20, 0.62, n));
    if (night.moon[2] > 0.0) {
        float up = smoothstep(0.50, 0.88, n), r = night.moon[2] * longest, d = distance(b, float2(night.moon[0], night.moon[1]) * size) / r;
        float2 face = (b - float2(night.moon[0], night.moon[1]) * size) / r;
        float disc = (1.0 - smoothstep(1.0 - 1.2 / r, 1.0 + 1.2 / r, d)) * up;
        out = mix(out, float3(1.0, 0.95, 0.82) * (0.80 - 0.34 * smoothstep(0.42, 0.70, cloud(face * 1.5 + 5.3))) * (1.0 - 0.18 * d * d), disc);
        out += up * (float3(0.070, 0.078, 0.095) * exp(-max(0.0, d - 1.0) / 0.9) + float3(0.022, 0.028, 0.044) * exp(-d / 6.0)) * (1.0 - disc) * (1.0 + 0.8 * clouds);
    }
    return coded(out);
}
// A picture at night already comes alive (night_alive_service.py; `night` below 0): stars twinkle in its own sky, its moon
// breathes and plays on the water, its warm light flickers, and its flames sway. Nothing else in it changes.
static float drifting(float2 at, float t) { float k = floor(t), f = t - k; f = f * f * (3.0 - 2.0 * f); return mix(noise(at + k * 17.3), noise(at + (k + 1.0) * 17.3), f); }
static float burnt(float own, float t) {  // A flame's strength, about 1: slow breaths, quick flutter, now and then a dip.
    return 1.0 + 0.16 * sin(t * (2.1 + 1.3 * own) + own * 40.0) + 0.13 * (noise(float2(t * 7.0, own * 90.0)) * 2.0 - 1.0) - 0.22 * smoothstep(0.70, 0.95, noise(float2(t * 1.7, own * 50.0 + 9.0)));
}
// Where a place in one layer is looked for, so that the flames in it sway: most at the tip, not at all at the wick.
static float2 swayed(float2 q, float layer, float2 size, constant Frame &c, constant Night &night, constant Lamp *lamps) {
    float longest = max(size.x, size.y); float2 moved = 0.0;
    for (int n = 0; n < int(night.lamps); n++) {
        constant Lamp &l = lamps[n]; if (abs(l.when - layer) > 0.5) continue;
        float2 half_ = float2(l.size, l.size * l.near) * longest, d = (q - l.at * size) / half_;
        if (abs(d.x) > 3.0 || abs(d.y) > 3.0) continue;
        if (l.kind > 4.5) {  // A fire: tongues that travel upwards, over the whole of it.
            float inside = smoothstep(1.25, 0.6, abs(d.x)) * smoothstep(1.15, 0.75, abs(d.y)) * smoothstep(0.95, 0.35, d.y), u = longest / 1920.0, t = c.seconds;
            float2 at = q / (44.0 * u) + float2(l.own * 31.0, t * 3.1), fine = q / (17.0 * u) + float2(l.own * 7.0, t * 6.5);
            moved += inside * u * (float2(noise(at) - 0.5, noise(at + 71.0) - 0.5) * float2(17.0, 26.0) + float2(noise(fine) - 0.5, noise(fine + 37.0) - 0.5) * float2(5.0, 9.0));
            continue;
        }
        float up = clamp((0.9 - d.y) / 2.1, 0.0, 1.0), t = c.seconds, near_ = smoothstep(2.4, 1.0, abs(d.x)) * smoothstep(2.6, 1.3, -d.y) * smoothstep(1.1, 0.7, d.y);
        float bend = 0.55 * sin(t * (2.3 + 1.7 * l.own) + l.own * 30.0) + 0.40 * (noise(float2(t * 4.0, l.own * 70.0)) * 2.0 - 1.0) + 0.16 * sin(t * 13.0 + l.own * 50.0 + 3.0 * up);
        float tall = burnt(l.own, t) - 1.0;
        moved += near_ * float2(bend * up * up * half_.x * 1.15, -tall * up * half_.y * 0.55);
    }
    return q - moved;
}
// How the warm light in a layer plays: each lamp by itself, and everything its light falls on with it.
static float3 playing(float3 colour, float2 q, float layer, float2 size, constant Frame &c, constant Night &night, constant Lamp *lamps) {
    if (night.spare[2] < 0.5) return colour;
    float unit = max(size.x, size.y) / 1920.0, light = dot(colour, float3(0.2126, 0.7152, 0.0722)), warm = smoothstep(0.10, 0.38, colour.r - colour.b);
    warm *= smoothstep(0.10, 0.55, light);
    float play = (drifting(q / (150.0 * unit) + c.seed, c.seconds * 5.5) - 0.5) * 0.30 + (drifting(q / (260.0 * unit) + 40.0, c.seconds * 1.6) - 0.5) * 0.34, gain = 1.0 + play * warm;
    float3 glow = 0.0;
    for (int n = 0; n < int(night.lamps); n++) {
        constant Lamp &l = lamps[n];
        float2 d = (q - l.at * size) / max(size.x, size.y); float wide = l.size * (l.kind > 4.5 ? 1.0 : 1.6), r2 = dot(d, d) / (wide * wide), way = burnt(l.own, c.seconds) - 1.0;
        gain += way * 0.75 * exp(-r2 / (l.kind > 4.5 ? 9.0 : 160.0)) * smoothstep(0.02, 0.25, colour.r - colour.b);
        if (l.kind < 4.5) glow += float3(1.0, 0.52, 0.18) * (0.11 * exp(-sqrt(r2) / 2.6) + 0.035 * exp(-sqrt(r2) / 9.0)) * (1.0 + 2.2 * way);
        else glow += float3(1.0, 0.42, 0.12) * 0.07 * exp(-r2 / 5.0) * (1.0 + 2.5 * way);
    }
    return coded(straight(colour) * max(0.3, gain) + glow * 0.55);
}
static float3 alive(float3 colour, float sky, float clouds, float2 b, float2 size, constant Frame &c, constant Night &night) {
    float unit = max(size.x, size.y) / 1920.0, h = b.y / size.y / max(0.2, night.horizon); float3 own = straight(colour);
    float2 middle_ = float2(night.moon[0], night.moon[1]) * size; float r = night.moon[2] * max(size.x, size.y), d = r > 0.0 ? distance(b, middle_) / r : 99.0;
    if (night.spare[0] > 0.5 && sky > 0.01) {
        float room = sky * (1.0 - smoothstep(0.035, 0.17, dot(own, float3(0.2126, 0.7152, 0.0722)))) * (1.0 - 0.75 * clouds) * (1.0 - smoothstep(0.45, 0.95, h)) * smoothstep(1.6, 4.5, d);
        for (int n = 0; n < 2; n++) {
            float cell = n == 0 ? 46.0 : 21.0; float2 q = b / unit + 9.0 * float(n), id = floor(q / cell); float3 one = hash3(id + c.seed * 3.1 + float(n) * 5.0), also = hash3(id * 1.7 + 4.4);
            if (one.z < (n == 0 ? 0.50 : 0.62)) continue;
            float bright = 0.25 + 0.75 * pow(also.x, 4.0), wide = (0.95 + 0.85 * bright) * (n == 0 ? 1.0 : 0.72); float2 e = q - (id + 0.2 + 0.6 * one.xy) * cell;
            float beat = 0.5 + 0.5 * sin(c.seconds * (1.3 + 3.2 * also.y) + also.z * 40.0), shine = bright * (0.16 + 0.84 * beat * beat);
            float point_ = exp(-dot(e, e) / (wide * wide));
            if (n == 0 && bright > 0.62) point_ += (exp(-abs(e.x) / 4.6 - e.y * e.y / 0.55) + exp(-abs(e.y) / 4.6 - e.x * e.x / 0.55)) * 0.42 * beat;  // The largest sparkle.
            own += point_ * shine * room * (n == 0 ? 1.25 : 0.50) * mix(float3(0.80, 0.90, 1.0), float3(1.0, 0.92, 0.78), step(0.72, also.y));
        }
    }
    if (r > 0.0) {
        float breath = 0.5 + 0.5 * sin(c.seconds * 1.15 - 0.6); float3 shine = float3(1.0, 0.93, 0.78);
        // On the water under it: each glint by itself, in the scene alone, where the picture has light already.
        float away = abs(b.x - middle_.x) / size.x, below = smoothstep(0.98, 1.08, h) * smoothstep(0.24, 0.08, away), glint = smoothstep(0.045, 0.30, dot(own, float3(0.2126, 0.7152, 0.0722)));
        if (below > 0.0 && night.spare[3] > 0.5) own *= 1.0 + below * glint * 1.5 * (drifting(b / unit / float2(26.0, 6.5) + 3.0, c.seconds * 2.6) - 0.46);
        own *= 1.0 + 0.13 * breath * smoothstep(1.05, 0.95, d);
    }
    return coded(own);
}
static float3 moonlit(float3 colour, float2 q, float2 size, constant Frame &c, constant Night &night) {  // What the moon sheds round itself.
    float r = night.moon[2] * max(size.x, size.y); if (r <= 0.0) return 0.0;
    float d = distance(q, float2(night.moon[0], night.moon[1]) * size) / r, breath = 0.5 + 0.5 * sin(c.seconds * 1.15 - 0.6);
    float3 own = straight(colour), air = own / max(0.004, max(own.r, max(own.g, own.b)));  // It takes the colour of the air it lights.
    return float3(1.0, 0.95, 0.84) * mix(float3(1.0), air, 0.65) * smoothstep(0.7, 1.05, d) * ((0.06 + 0.13 * breath) * exp(-max(0.0, d - 1.0) / 0.8) + (0.016 + 0.030 * breath) * exp(-d / 5.0));
}
struct Flame { float4 place [[position]]; float size [[point_size]]; float wide; float r; float on; float bowl; float kind [[flat]]; float own [[flat]]; float sway; };
vertex Flame lampPoint(uint id [[vertex_id]], constant Frame &c [[buffer(0)]], constant float2 &size [[buffer(1)]], constant Lamp *lamps [[buffer(2)]], constant Flight &fly [[buffer(3)]], constant float &near_ [[buffer(4)]]) {
    constant Lamp &l = lamps[id]; Flame out; out.place = float4(-9.0, -9.0, 0.0, 1.0); out.size = 1.0; out.wide = 1.0; out.kind = l.kind; out.own = l.own; out.on = alight(l, c) * l.power;
    bool oil = l.kind > 0.5 && l.kind < 1.5; out.bowl = oil ? smoothstep(0.0, 0.03, c.lamps * 1.07 - l.when) : 0.0; out.sway = 0.0; out.r = 1.0;
    if (oil != (near_ > 0.5) || max(out.on, out.bowl) <= 0.0) return out;
    float2 p = shown(l.at * size, l.near, c); float grown = 1.0;
    if (fly.on > 0.5) { grown = oil ? fly.middle : fly.back; p = (p - fly.at) * grown + fly.at; out.on *= oil ? fly.things : 1.0 - smoothstep(0.3, 0.8, fly.opened); out.bowl *= fly.things; }
    out.r = l.size * max(size.x, size.y) * c.base * grown * (1.0 + c.zoom * weight(l.near, c));
    out.size = min(500.0, out.r * (l.kind > 1.5 ? 7.0 : 15.0)) + 2.0; out.wide = out.size;
    out.sway = 0.16 * sin(c.seconds * (2.3 + 2.0 * l.own) + l.own * 30.0) + 0.07 * sin(c.seconds * 9.0 + l.own * 70.0);
    out.place = float4(p.x / size.x * 2.0 - 1.0, 1.0 - p.y / size.y * 2.0, 0.0, 1.0); return out;
}
fragment float4 lampDrawn(Flame in [[stage_in]], float2 where [[point_coord]]) {
    float2 q = (where - 0.5) * in.wide / in.r; float d = length(q), edge = smoothstep(0.5, 0.36, length(where - 0.5)), soft = 1.0 / in.r;
    if (in.kind > 1.5) {  // Out of focus: a disc of light, a little brighter at its rim.
        float disc = smoothstep(2.6 + 2.0 * soft, 2.6 - 2.0 * soft, d) * (0.60 + 0.32 * smoothstep(1.3, 2.5, d));
        return float4((float3(1.0, 0.64, 0.30) * disc * 0.66 + float3(1.0, 0.55, 0.20) * 0.10 * edge) * in.on, disc * in.on * 0.10);
    }
    if (in.kind < 0.5) {
        float3 tint = in.own > 0.80 ? float3(1.0, 0.86, 0.66) : float3(1.0, 0.62, 0.27);
        return float4((mix(tint, float3(1.0, 0.95, 0.85), 0.6) * exp(-d * d * 1.3) + tint * (0.42 * exp(-d * 0.95) + 0.05) * edge) * in.on, 0.0);
    }
    // A clay lamp: its bowl, and a flame on the lip of it.
    float2 b = q - float2(0.0, 0.55); float bowl = smoothstep(soft, -soft, max(length(b * float2(0.62, 1.25)) - 1.0, -b.y)), lip = smoothstep(soft, -soft, length(b * float2(0.62, 2.6)) - 1.0);
    float3 clay = mix(float3(0.20, 0.080, 0.045), float3(0.50, 0.24, 0.12), smoothstep(0.75, 0.0, b.y)) * (0.22 + 0.78 * in.on); clay = mix(clay, float3(0.95, 0.55, 0.20) * (0.12 + 0.70 * in.on), lip * 0.75);
    float cover = max(bowl, lip) * in.bowl, tall = clamp((0.62 - q.y) / 2.5, 0.0, 1.0), x = q.x - in.sway * tall * tall * 1.6, half_ = 0.50 * pow(sin(3.1416 * pow(tall, 0.62)), 0.85);
    float flame = smoothstep(0.12 + soft, -0.12 - soft, abs(x) - half_) * step(0.001, tall) * step(tall, 0.999) * in.on;
    float3 fire = mix(float3(1.0, 0.56, 0.13), float3(1.0, 0.94, 0.72), smoothstep(0.9, 0.1, abs(x) / max(half_, 0.05)) * smoothstep(1.0, 0.35, tall));
    float3 light = float3(1.0, 0.52, 0.17) * (0.55 * exp(-length(q + float2(0.0, 0.6)) * 0.75) + 0.05) * edge * in.on;
    return float4(mix(clay * cover, fire, flame) + light * (1.0 - flame), max(cover, flame));
}
// A layer that is passing the lens: out of focus by `radius` of the frame's pixels, from 24 places on a sunflower's spiral.
static float4 passing(texture2d<float> t, float2 q, float radius, float turn) {
    float4 sum = 0.0;
    for (int k = 0; k < 24; k++) {
        float a = (float(k) + turn) * 2.39996, r = radius * sqrt((float(k) + 0.5) / 24.0);
        float4 one = t.sample(smooth, q + r * float2(cos(a), sin(a)));
        sum += float4(one.rgb * one.a, one.a);
    }
    return sum.a > 0.001 ? float4(sum.rgb / sum.a, sum.a / 24.0) : float4(0.0);
}
// How much of something `near` is seen past what is at `depth`.
static float seen(float near, float depth) { return 1.0 - smoothstep(near - 0.02, near + 0.08, depth); }

// The people move by themselves (people_moves.py): the picture's layers are bent before anything else is drawn.
// Every place asks where it came from; near the feet it stays, at the head it goes the most.
struct Act {
    float seconds, people, held, layer;   // layer: 0 the scene, 1 what stands in it, 2 the people cut out.
    float2 size; float lit, pulls;        // lit: light goes out from where a thing held strikes. pulls: the scene goes with their hands too.
    float2 source; float strength, ages[3];
};
constant int PERSON = 44, DRIVE = 10, HELD = 8;
static float2 turned(float2 p, float2 about, float angle) {  // How far it goes; clockwise as seen.
    float2 d = p - about; float c = cos(angle) - 1, s = sin(angle);
    return float2(c * d.x - s * d.y, s * d.x + c * d.y);
}
static float along(float2 p, float2 a, float2 b) { float2 d = b - a; return length(p - a - d * saturate(dot(p - a, d) / max(dot(d, d), 1.0))); }
static float2 at2(constant float *w, int k) { return float2(w[k], w[k + 1]); }
/// How far person `w` moves what is at `p`. `free`: this arm (0, 1) is left out, for what it holds is turned by itself.
static float2 carried(float2 p, constant float *w, constant float *d, float seconds, float own, int free) {
    float2 foot = at2(w, 0), root = at2(w, 2), neck = at2(w, 4), head = at2(w, 6);
    float far = w[8], tall = w[9], u = (foot.y - p.y) / tall, wind = d[7];
    float2 go = float2(0, d[0] * smoothstep(0.0, 1.22, u) - d[5] * smoothstep(0.35, 0.95, u));
    go.x += (p.x - mix(foot.x, neck.x, saturate(u))) * d[0] / tall * smoothstep(0.1, 0.35, u) * (1 - smoothstep(0.7, 1.05, u));
    go += turned(p, foot, d[1]) * smoothstep(0.0, 0.5, u);
    float q = length(p - head) / far;
    go += turned(p, neck, d[2]) * (1 - smoothstep(0.85, 1.55, q));
    float hair = smoothstep(0.62, 1.05, q) * (1 - smoothstep(1.3, 2.3, q)) * (1 - smoothstep(0.2, 1.3, (p.y - neck.y) / far));
    go.x += 0.012 * far * wind * hair * sin(6.2832 * 0.45 * seconds + p.y / (0.55 * far) + own);
    for (int k = 0; k < 2; k++) {
        if (w[20 + k] < 0.5 || k == free) continue;
        float2 elbow = at2(w, 12 + 4 * k), wrist = at2(w, 14 + 4 * k); float reach = length(wrist - elbow);
        go += turned(p, elbow, d[3 + k]) * (1 - smoothstep(0.30 * reach, 0.72 * reach, along(p, elbow, wrist + (wrist - elbow) * 0.30)));
    }
    if (w[10] > 0.5) {
        float c = smoothstep(0.05, 0.75, (p.y - root.y) / (foot.y - root.y));
        for (int k = 0; k < 2; k++) c *= smoothstep(0.13 * tall, 0.27 * tall, length(p - float2(w[34 + k], foot.y - 0.03 * tall)));
        go.x += wind * c * tall * 0.0045 * sin(2.2 * seconds - p.y / (0.25 * tall) + p.x / (0.35 * tall) + own);
        go.y += wind * c * tall * 0.0015 * sin(2.2 * seconds + p.x / (0.3 * tall) + own);
    }
    return go;
}
static float body(float2 p, constant float *w) {  // How far from somebody, in their own size.
    float far = min(along(p, at2(w, 0), at2(w, 2)), min(along(p, at2(w, 2), at2(w, 4)), along(p, at2(w, 4), at2(w, 6))));
    for (int k = 0; k < 2; k++) if (w[20 + k] > 0.5) far = min(far, along(p, at2(w, 12 + 4 * k), at2(w, 14 + 4 * k)) + 0.06 * w[9]);
    return far / (0.30 * w[9]);
}
static float2 moved(float2 p, constant Act &act, constant float *who, constant float *drives, int only, int free) {
    float2 total = 0; float weight = 1e-6, most = 0;
    for (int n = 0; n < int(act.people); n++) {
        constant float *w = who + n * PERSON, *d = drives + n * DRIVE;
        if (only >= 0 && n != only) continue;
        float2 go = carried(p, w, d, act.seconds, n * 1.7, only >= 0 ? free : -1);
        if (only >= 0) return go;
        float q = body(p, w), here = exp(-q * q);
        if (act.layer > 1.5) { if (w[11] < 0.5) continue; here += 1e-5 / (1 + q * q); most = 1; }
        else if (w[11] > 0.5) {  // Cut out: what they hold beside them goes with their hands, and nothing else does.
            float hands = 0;
            if (act.layer > 0.5 || act.pulls > 0.5) for (int k = 0; k < 2; k++) if (w[20 + k] > 0.5) {
                float reach = length(at2(w, 14 + 4 * k) - at2(w, 12 + 4 * k));
                hands = max(hands, 1 - smoothstep(0.5 * reach, 1.8 * reach, length(p - at2(w, 14 + 4 * k))));
            }
            here = hands; most = max(most, hands);
        } else most += 4 * here;
        total += go * here; weight += here;
    }
    return total / weight * saturate(most);
}
static float2 origin(float2 p, constant Act &act, constant float *who, constant float *drives, int only = -1, int free = -1) {
    float2 from = p;
    for (int k = 0; k < 4; k++) from = p - moved(from, act, who, drives, only, free);
    return from;
}
kernel void posed(texture2d<float, access::write> far [[texture(0)]], constant Act &act [[buffer(0)]], constant float *who [[buffer(1)]], constant float *drives [[buffer(2)]], uint2 id [[thread_position_in_grid]]) {
    float2 p = float2(id) * 4 + 0.5;
    far.write(float4(origin(p, act, who, drives) - p, 0, 0), id);
}
/// An eye's lid comes down over it: skin as it is under the eye, a little in shadow, and the lashes that stood up over
/// the eye hang from its edge. Nothing is drawn out, so long lashes stay lashes.
static float4 lidded(float4 colour, texture2d<float> layer, float2 p, constant float *e, float shut) {
    constexpr sampler even(filter::linear, address::clamp_to_edge, coord::pixel);
    float2 d = p - float2(e[0], e[1]); float c = cos(e[4]), s = sin(e[4]), u = d.x * c + d.y * s, v = -d.x * s + d.y * c, high = e[3];
    float r = 1 - pow(abs(u) / (e[2] * 1.22), 2.5);
    if (r <= 0 || v < -3 * high || v > 3 * high) return colour;
    auto at = [&](float x, float y) { return float2(e[0] + x * c - y * s, e[1] + x * s + y * c); };
    float arc = high * 1.08 * sqrt(r), top = -arc, lid = top + shut * 1.97 * arc;
    float3 skin = 0, cheek = 0, luma = float3(0.3, 0.59, 0.11);
    for (int k = 0; k < 9; k++) cheek += layer.sample(even, at((k % 3 - 1) * 0.35 * e[2], (2.0 + 0.4 * (k / 3)) * high)).rgb / 9;
    // Its colour is that of the skin right over and beside the eye, which lies in the same shadow; lashes and brow don't count.
    float all = 0.5; skin = cheek * 0.90 * all;
    for (int k = 0; k < 20; k++) {
        float3 there = layer.sample(even, at((k % 5 - 2) * 0.42 * e[2], -(1.25 + 0.28 * (k / 5)) * high)).rgb;
        float share = dot(there, luma) / max(dot(cheek, luma), 0.03), like = smoothstep(0.58, 0.82, share) * (1 - smoothstep(1.15, 1.4, share));
        skin += there * like; all += like;
    }
    skin /= all;
    float ends = smoothstep(0.0, 0.2, r), soft = max(0.10 * high, 0.7), come = smoothstep(0.0, 0.22, shut);
    // The lid, from where the lashes began down to its edge.
    float over = smoothstep(top - 0.75 * high, top - 0.30 * high, v) * (1 - smoothstep(lid - 0.5 * soft, lid + 0.5 * soft, v)) * come * ends;
    // Round like the eye under it: lightest in the middle, a fold where it is drawn up, darker at the corners and to its edge.
    float way = saturate((v - top) / max(lid - top, 1.0)), mid = exp(-pow(u / (0.55 * e[2]), 2) - pow((way - 0.45) / 0.33, 2));
    float3 cloth = skin * (0.97 + 0.12 * mid) * (1 - 0.20 * exp(-pow((v - top) / (0.13 * high), 2))) * (1 - 0.16 * smoothstep(0.62, 1.0, way)) * (1 - 0.14 * smoothstep(0.55, 1.0, abs(u) / e[2]));
    colour.rgb = mix(colour.rgb, cloth, over);
    // The edge, and the lashes turned down.
    float below = (v - lid) / high;
    if (below > -0.25 && below < 1.1) {
        float3 lash = layer.sample(even, at(u, top - max(0.0, v - lid) * 1.15)).rgb;
        float dark = saturate(1.15 - dot(lash, luma) / max(dot(skin, luma), 0.05));
        float hang = smoothstep(-0.10, 0.0, below) * (1 - smoothstep(0.45, 0.95, below)) * dark;
        float edge = 0.85 * exp(-pow(below / 0.11, 2));
        colour.rgb = mix(colour.rgb, skin * float3(0.16, 0.11, 0.10), max(hang * 0.9, edge) * come * ends);
    }
    return colour;
}
/// The iris turns under lids that stay: `go` in pixels along the eye and across it. The white beside it gives way.
static float2 glanced(float2 p, constant float *e, constant float *iris, float2 go) {
    if (iris[2] < 0.5) return p;
    float c = cos(e[4]), s = sin(e[4]); float2 d = p - at2(iris, 0), m = p - at2(e, 0);
    float u = d.x * c + d.y * s, v = -m.x * s + m.y * c, x = m.x * c + m.y * s;
    float r = 1 - pow(x / (e[2] * 1.02), 2);
    if (r <= 0) return p;
    float open = 1 - smoothstep(0.72, 1.0, abs(v) / (e[3] * sqrt(r)));
    float there = (1 - smoothstep(0.95, 2.1, abs(u - go.x) / iris[2])) * open * smoothstep(0.0, 0.22, r);
    return p - float2(go.x * c - go.y * s, go.x * s + go.y * c) * there;
}
kernel void dressed(texture2d<float> layer [[texture(0)]], texture2d<float> near [[texture(1)]], texture2d<float> far [[texture(2)]], texture2d<float, access::write> out [[texture(3)]], texture2d<float, access::write> outNear [[texture(4)]],
                    array<texture2d<float>, 4> held [[texture(5)]],
                    constant Act &act [[buffer(0)]], constant float *who [[buffer(1)]], constant float *drives [[buffer(2)]], constant float *things [[buffer(3)]], uint2 id [[thread_position_in_grid]]) {
    constexpr sampler even(filter::linear, address::clamp_to_edge, coord::pixel);
    float2 p = float2(id) + 0.5, from = p + far.sample(even, (p - 0.5) / 4 + 0.5).xy, seen = from;
    for (int n = 0; n < int(act.people); n++) {
        constant float *w = who + n * PERSON; float shut = drives[n * DRIVE + 6];
        float2 look = float2(drives[n * DRIVE + 8], drives[n * DRIVE + 9]) * w[42];
        if (w[22] < 0.5 || (shut < 0.02 && length(look) < 0.005) || (w[11] > 0.5) != (act.layer > 1.5)) continue;
        for (int k = 0; k < 2; k++) if (length(from - at2(w, 24 + 5 * k)) < 3 * w[26 + 5 * k]) seen = glanced(from, w + 24 + 5 * k, w + 36 + 3 * k, look * w[38 + 3 * k]);
    }
    float4 colour = saturate(sharp(layer, seen));
    for (int n = 0; n < int(act.people); n++) {
        constant float *w = who + n * PERSON; float shut = drives[n * DRIVE + 6];
        if (w[22] < 0.5 || shut < 0.02 || (w[11] > 0.5) != (act.layer > 1.5)) continue;
        for (int k = 0; k < 2; k++) if (length(from - at2(w, 24 + 5 * k)) < 3 * w[26 + 5 * k]) colour = lidded(colour, layer, from, w + 24 + 5 * k, shut);
    }
    float unit = max(act.size.x, act.size.y) / 2560, away = length((p - act.source) / float2(0.92, 1)) / unit;
    float3 fire = float3(1.0, 0.59, 0.235);
    for (int m = 0; m < int(act.held); m++) {
        constant float *t = things + m * HELD;
        if (int(t[2]) != int(act.layer)) continue;
        int n = int(t[0]), k = int(t[1]); constant float *w = who + n * PERSON;
        float turn = drives[n * DRIVE + 3 + k]; float2 elbow = at2(w, 12 + 4 * k), wrist = at2(w, 14 + 4 * k);
        float2 still = origin(p, act, who, drives, n, k), there = still + turned(still, elbow, -turn);
        if (t[3] > 0.5) {  // It throws a shadow on what it strikes, softer the higher it is.
            float up = saturate(abs(turn) / 0.11), soft = (5 + 8 * up) * unit, dark = 0;
            for (int a = -2; a <= 2; a++) for (int b = -2; b <= 2; b++) dark += held[m].sample(even, there - float2(26, 34) * up * unit - 8 * unit + float2(a, b) * soft).a / 25;
            float reach = length(wrist - elbow);
            colour.rgb *= 1 - dark * 0.30 * smoothstep(0.55, 0.85, length(still - wrist) / reach) * float3(0.45, 1.0, 1.5);
        }
        float4 piece = saturate(sharp(held[m], there));
        colour.rgb = mix(colour.rgb, piece.rgb, piece.a); colour.a = max(colour.a, piece.a);
    }
    if (act.lit > 0.5) {
        if (act.layer > 1.5) colour.rgb += fire * 0.55 * act.strength * exp(-pow(away / 150, 2));
        else {
            float light = 0.22 * act.strength * exp(-pow(away / 820, 2));
            for (int k = 0; k < 3; k++) { float age = act.ages[k]; if (age < 1.6) {
                float ring = 160 + 1200 * pow(age, 0.8);
                light += exp(-pow((away - ring) / (7 + 13 * age), 2)) * exp(-age * 2.6) * 0.9 + 0.32 * exp(-pow((away - ring) / (53 + 80 * age), 2)) * exp(-age * 3);
            } }
            colour.rgb += fire * light;
        }
    }
    out.write(saturate(colour), id);
    outNear.write(float4(near.sample(even, seen).r), id);
}
kernel void drawnAlong(texture2d<float> from [[texture(0)]], texture2d<float> far [[texture(1)]], texture2d<float, access::write> out [[texture(2)]], uint2 id [[thread_position_in_grid]]) {
    constexpr sampler even(filter::linear, address::clamp_to_edge, coord::pixel);
    float2 p = float2(id) + 0.5; out.write(from.sample(even, p + far.sample(even, (p - 0.5) / 4 + 0.5).xy), id);
}
kernel void draw(texture2d<float> back [[texture(0)]], texture2d<float> middle [[texture(1)]], texture2d<float> front [[texture(2)]],
                 texture2d<float> backNear [[texture(3)]], texture2d<float> middleNear [[texture(4)]], texture2d<float> frontNear [[texture(5)]],
                 texture2d<float, access::write> out [[texture(6)]], texture2d<float> grains [[texture(7)]],
                 texture2d<float> next [[texture(8)]], texture2d<float> trails [[texture(9)]],
                 texture2d<float> outside [[texture(10)]], texture2d<float> inside [[texture(11)]],
                 texture2d<float> evenings [[texture(12)]], texture2d<float> farLamps [[texture(13)]], texture2d<float> nearLamps [[texture(14)]], texture2d<float> flung [[texture(15)]], texture2d<float> place [[texture(16)]], constant Ring &ring [[buffer(5)]], constant Night &night [[buffer(2)]], constant Lamp *lamps [[buffer(3)]], constant Frame &c [[buffer(0)]], constant Flight &fly [[buffer(1)]], constant Film &film [[buffer(4)]], uint2 id [[thread_position_in_grid]]) {
    float2 p = float2(id) + 0.5, size = float2(out.get_width(), out.get_height());
    float backDepth, middleDepth, frontDepth;
    bool flying = fly.on > 0.5;
    float3 grown = flying ? float3(fly.back, fly.middle, fly.front) : float3(1.0);
    float2 b = found(backNear, flying ? (p - fly.at) / grown.x + fly.at : p, c, backDepth);
    float2 m = found(middleNear, flying ? (p - fly.at) / grown.y + fly.at : p, c, middleDepth);
    float2 f = found(frontNear, flying ? (p - fly.at) / grown.z + fly.at : p, c, frontDepth);
    bool living = c.night < 0.0;
    if (living) { b = swayed(b, 0.0, size, c, night, lamps); m = swayed(m, 1.0, size, c, night, lamps); f = swayed(f, 2.0, size, c, night, lamps); }
    float3 colour = sharp(back, b).rgb; float let_go = 0.0;
    if (c.dusted > 0.0 && ring.on < 0.5 && ring.past < 0.5 && place.get_width() > 1) {
        float gone = faded(b, grainSize(size), film.anchor, c);
        colour = mix(colour, sharp(place, b).rgb, gone); let_go = gone * place.sample(smooth, m).a;
    }
    float unit = max(size.x, size.y) / 1920.0;
    float4 things = sharp(middle, m), people = c.dusted <= 0.0 ? sharp(front, f) : dust(front, grains, f, id, c, film.anchor, size);
    things.a *= 1.0 - let_go;
    float scene = 1.0;  // How much of this scene still hides the next one: the farthest opens first, from where the camera heads.
    float2 coming = 0.0;  // Where in the next picture this is.
    if (flying) {
        float turn = hash(p + 3.1);
        if (fly.soft.x > 0.7) things = passing(middle, m, fly.soft.x / grown.y, turn);
        if (fly.soft.y > 0.7 && c.dusted <= 0.0) people = passing(front, f, fly.soft.y / grown.z, turn);
        things.a *= fly.things; people.a *= fly.people;
        float order = 0.34 * smoothstep(0.0, 0.85, backDepth) + 0.48 * min(1.0, distance(b, fly.at) / (0.62 * fly.reach)) + 0.18 * cloud(b / (260.0 * max(size.x, size.y) / 1920.0) + c.seed);
        scene = 1.0 - smoothstep(order * 0.72, order * 0.72 + 0.28, fly.opened);
        // Not past the next picture's edge while that is still far: this scene stays there until it has come near enough.
        float2 there = float2(next.get_width(), next.get_height());
        coming = ((p - fly.at) / fly.here + fly.at) * fly.place.x + float2(fly.place.y, fly.place.z);
        float2 past = max(max(-coming, coming - there), 0.0) / max(there.x, there.y);
        scene = max(scene, smoothstep(0.0, 0.045, max(past.x, past.y)));
    }
    float depth = mix(mix(backDepth, middleDepth, things.a), frontDepth, people.a);
    float3 airy = float3(c.light); float level = c.level; float4 lampsNear = 0.0;
    if (c.night > 0.0) {
        float2 sky = evenings.sample(smooth, b).rg; float3 land = relit(colour, 1.0, lampglow(b, false, size, c, night, lamps), c, night);
        land = coded(straight(land) + float3(0.010, 0.014, 0.026) * c.night * pow(1.0 - min(1.0, backDepth), 5.0));  // Far land lies in the night air.
        colour = mix(land, heaven(colour, sky.g, b, size, c, night), sky.r);
        float4 far = farLamps.read(id); colour = over_(colour * (1.0 - far.a), far.rgb);
        things.rgb = relit(things.rgb, mix(1.0, 1.7, smoothstep(0.35, 0.9, middleDepth / max(c.pivot, 0.05))), lampglow(m, true, size, c, night, lamps), c, night);
        float gilt = c.dusted > 0.0 ? c.gold * grains.read(id).a : 0.0;  // Gold dust shines by itself.
        people.rgb = mix(relit(people.rgb, 1.7, lampglow(f, true, size, c, night, lamps), c, night), people.rgb, gilt * 0.8);
        lampsNear = nearLamps.read(id);
        airy *= mix(float3(1.0), float3(0.30, 0.38, 0.56), c.night); level *= 1.0 - 0.72 * c.night;
    }
    if (living) {
        float3 sky = evenings.sample(smooth, b).rgb;
        colour = alive(playing(colour, b, 0.0, size, c, night, lamps), sky.r, sky.g, b, size, c, night);
        things.rgb = playing(things.rgb, m, 1.0, size, c, night, lamps); people.rgb = playing(people.rgb, f, 2.0, size, c, night, lamps);
        colour = coded(straight(colour) + moonlit(colour, b, size, c, night) * mix(0.06, 1.0, smoothstep(0.42, 0.96, sky.b)));  // The land stays as dark as it is.
        things.rgb = coded(straight(things.rgb) + moonlit(things.rgb, m, size, c, night) * (night.spare[1] > 0.5 ? 1.0 : evenings.sample(smooth, m).r * smoothstep(0.42, 0.96, evenings.sample(smooth, m).b)));  // The sky at a leaf's edge is lit as the sky behind it.
    }
    float3 ground = colour;  // The scene as it is now, for what is left of it in a flight.
    if (c.mist > 0.0) {  // Thicker the farther away, drifting slowly, and never over what stands in front.
        float2 at = (b - c.pan) / (520.0 * unit) + float2(c.seconds * 0.05, 0.0);
        float bank = smoothstep(0.32, 0.72, cloud(at * float2(1.0, 2.4) + c.seed));
        float low = smoothstep(0.15, 0.6, p.y / size.y) * (1.0 - smoothstep(0.75, 1.0, p.y / size.y) * 0.5);
        float thick = c.mist * bank * low * (1.0 - smoothstep(0.15, 0.75, backDepth)) * 0.6;
        colour = mix(colour, mix(airy, float3(dot(colour, float3(0.2126, 0.7152, 0.0722))), 0.25), thick);
    }
    float lit_ = c.energy > 0.5 ? (flying ? fly.people : ring.on > 0.5 ? ring.on - 1.0 : ring.past > 1.5 ? 0.0 : 1.0) : 0.0;
    float3 tint = hued(c.hue);
    float4 trail = c.energy > 0.5 && c.energy < 1.5 ? trails.read(id) * lit_ * (1.0 - smoothstep(0.35, 0.95, c.dusted)) : float4(0.0);  // Nobody left to fly round.
    if (c.energy > 1.5) {
        float there = lit_ * (1.0 - smoothstep(0.0, 0.6, c.dusted)) * smoothstep(0.0, 1.2, c.seconds);
        // Round them, never where they stood: nothing is left of it once they have blown away.
        float2 e = burning((f - film.anchor) / unit, outside.sample(smooth, f).r / unit, c) * there * exp(-inside.sample(smooth, f).r / unit / 3.0);
        trail = float4(0.0, 0.0, e);
        float deep = inside.sample(smooth, f).r / unit, rim = (0.55 * exp(-deep / 10.0) + 1.5 * exp(-deep / 2.2)) * there * (1.0 - smoothstep(1.0, 4.0, outside.sample(smooth, f).r / unit));  // Not on anyone further off.
        people.rgb = over_(people.rgb, tint * rim * (0.35 + 0.5 * dot(people.rgb, float3(0.3, 0.59, 0.11))) * (0.6 + 0.8 * cloud((f - film.anchor) / unit / 60.0 + float2(0.0, c.seconds))));
    }
    colour = mix(colour, things.rgb, things.a);
    colour = over_(colour * (1.0 - lampsNear.a), lampsNear.rgb);
    colour *= 1.0 - 0.5 * min(1.0, trail.w);  // The light keeps its own colour over a bright sky or green leaves.
    if (c.energy > 0.5) colour = over_(colour, lights(trail.z, trail.w, tint) * (1.0 - things.a * smoothstep(c.who - 0.05, c.who + 0.08, middleDepth)));
    float3 before = 0.0;  // What of the ring is nearer than they are.
    if (ring.on > 0.5) {
        float2 uv = onRing(f, ring), dx = onRing(f + float2(1.0, 0.0), ring), dy = onRing(f + float2(0.0, 1.0), ring);
        float r1 = length(uv), slope = max(1e-6, length(float2(length(dx) - r1, length(dy) - r1))), off = (r1 - 1.0) / slope;
        float edge = 2.2 * unit, nearer = back.sample(smooth, b).a, clear = 1.0 - smoothstep(0.40, 1.0, nearer);  // Somebody else who stands nearer hides it.
        if (nearer > 0.02 && nearer < 0.999) colour = mix(colour, back.sample(smooth, b + inward(back, b, edge) * 2.0 * edge).rgb, smoothstep(0.02, 0.4, nearer));
        if (people.a > 0.02) people.rgb = front.sample(smooth, f + inward(front, f, edge) * 2.0 * edge).rgb;
        float2 round_ = (f - ring.at) / ring.high / float2(ring.slim, 1.0); float outside_ = max(0.0, length(round_) - 1.0) * 0.75 * ring.high;  // About how far from it.
        float hole = (ring.open > 0.001 ? smoothstep(-1.5, 1.5, (ring.open - r1) / slope) : 0.0) * clear, front = smoothstep(-0.03, 0.03, uv.x);
        float flicker = 0.85 + 0.30 * noise(float2(9.0 * ring.born, 3.0)), warm = exp(-outside_ / (0.45 * ring.high)) * ring.power * smoothstep(0.0, 0.5, ring.drawn) * flicker;
        // The ground under it is lit most.
        float2 pool = (f - float2(ring.at.x, ring.floor)) / ring.high * float2(1.0, 3.6);
        float ground = exp(-dot(pool, pool) * 1.6) * ring.power * smoothstep(0.1, 0.9, ring.drawn) * flicker;
        float bright = dot(colour, float3(0.2126, 0.7152, 0.0722));
        colour = colour * (1.0 - 0.16 * ring.power + 1.15 * (1.0 - 0.6 * bright) * (warm + 0.7 * ground) * FIRE) + (0.06 * warm + 0.07 * ground) * FIRE;
        colour = mix(colour, beyond(place, f, size, r1, ring), hole);
        float fire = fireOf(uv, off, ring) * clear * (1.0 - smoothstep(0.45, 0.9, outside_ / ring.high)); float4 sparks = flung.read(id) * clear;
        float3 behind_ = ember(fire * (1.0 - front)) * min(1.0, 1.4 * fire * (1.0 - front)) + ember(sparks.z) * min(1.0, 2.0 * sparks.z);
        before = ember(fire * front) * min(1.0, 1.4 * fire * front) + ember(sparks.x) * min(1.0, 2.0 * sparks.x);
        colour = over_(colour, 1.0 - exp(-1.25 * behind_));
        // Them: whole, or only as much as it has not passed, and what is seen of the rest through it.
        float passed = smoothstep(-1.5, 1.5, (f.x - ring.at.x) * ring.side);
        people.a *= ring.past > 1.5 ? hole : ring.past > 0.5 ? max(hole, 1.0 - passed) : 1.0;
        people.a = mix(people.a, smoothstep(0.40, 1.0, people.a), hole);  // The edge of a cut-out still has something of what was behind them.
        float beyond_ = hole * smoothstep(-0.02, 0.16, uv.x) * step(0.5, ring.past);
        float3 there = people.rgb * (ring.seen > 0.5 ? 0.45 + 0.75 * float3(ring.air) : float3(0.52, 0.42, 0.32));
        float by = exp(-abs(length(round_) - 1.0) / 0.42) * ring.power * smoothstep(0.0, 0.5, ring.drawn) * flicker;  // They are lit by the fire, not by the hole in it.
        people.rgb = mix(people.rgb * (1.0 - 0.10 * ring.power + 1.1 * by * FIRE) + 0.025 * by * FIRE, there + 0.5 * people.rgb * by * FIRE, beyond_);
    }
    else if (ring.past > 1.5) people.a = 0.0;  // It has not brought them yet, or has taken them.
    colour = mix(colour, people.rgb, people.a);
    if (c.energy > 0.5) colour = over_(colour, lights(trail.x, trail.y, tint));
    if (ring.on > 0.5) colour = over_(colour, 1.0 - exp(-1.25 * before));
    float shown = 1.0 - (1.0 - scene) * (1.0 - things.a) * (1.0 - people.a);
    if (flying && shown > 0.0 && shown < 1.0) {  // What is left of this scene alone, so nothing it has let go of shows round its edges.
        float3 left = ground * scene;
        left = mix(mix(left, things.rgb, things.a), people.rgb, people.a);
        colour = clamp(left / shown, 0.0, 1.0);
    }
    if (c.dust > 0.0) {  // Three distances; a speck shows only where nothing nearer is in the way.
        float light = 0.0;
        light += specks(p, 0.35, 80.0 * unit, 4.0 * unit, c) * (1.0 - smoothstep(0.25, 0.45, depth)) * 0.9;
        light += specks(p + 311.0, 0.7, 150.0 * unit, 6.5 * unit, c) * (1.0 - smoothstep(0.6, 0.85, depth)) * 0.9;
        light += specks(p + 733.0, 1.25, 400.0 * unit, 20.0 * unit, c) * 0.35;
        float3 glow = clamp(airy * light * c.dust, 0.0, 1.0);
        colour = 1.0 - (1.0 - colour) * (1.0 - glow);
    }
    if (c.weather > 0.5 && c.amount > 0.0) {  // Far to near: two distances behind the people, one just before them, one by the lens.
        int kind = int(c.weather + 0.5);
        float who = clamp(c.who, 0.25, 0.85);
        float near[4] = {who * 0.35, who * 0.8, who + (1.0 - who) * 0.45, 1.3};
        float3 lit = mix(float3(1.0), airy, 0.45) * clamp(0.34 + 1.25 * level, 0.35, 1.05);
        if (kind == 1) {
            float grey = dot(colour, float3(0.2126, 0.7152, 0.0722));  // Under a rain cloud: duller, cooler, a little darker.
            colour = mix(colour, grey * float3(0.90, 0.98, 1.08), 0.26 * c.amount) * (1.0 - 0.12 * c.amount);
            float cells[4] = {9, 17, 38, 130}, wide[4] = {0.9, 1.3, 2.0, 5.5}, streak[4] = {42, 85, 170, 420}, speed[4] = {900, 1500, 2500, 5200}, thick[4] = {0.36, 0.42, 0.46, 0.20};
            for (int n = 0; n < 4; n++) {
                float a = rain(p, near[n], cells[n] * unit, wide[n] * unit, streak[n] * unit, speed[n] * unit, c) * seen(near[n], depth) * thick[n] * (0.45 + 0.75 * c.amount);
                colour = mix(colour, clamp(lit * 0.72 + colour * 0.55 + 0.10, 0.0, 1.0), a);
            }
        } else if (kind == 6) {
            float cells[4] = {66, 112, 230, 640}, radius[4] = {4.6, 7.8, 12.5, 24}, power[4] = {1.0, 1.1, 1.0, 0.40};
            float4 light = 0.0;
            for (int n = 0; n < 4; n++) light += glitter(p + 251.0 * float(n), near[n], cells[n] * unit, radius[n] * unit, c) * seen(near[n], depth) * power[n];
            light = saturate(light); colour = over_(colour * (1.0 - 0.75 * light.a), light.rgb);  // Gold needs a little shade to be seen on a bright sky.
        } else if (kind == 5) {
            float cells[4] = {85, 145, 270, 800}, radius[4] = {2.2, 3.8, 6.8, 22}, power[4] = {0.85, 1.0, 1.0, 0.4};
            float light = 0.0;
            for (int n = 0; n < 4; n++) light += fireflies(p + 397.0 * float(n), near[n], cells[n] * unit, radius[n] * unit, c) * seen(near[n], depth) * power[n];
            colour = 1.0 - (1.0 - colour) * (1.0 - clamp(float3(1.0, 0.90, 0.38) * light, 0.0, 1.0));
        } else {
            float cells[4] = {27, 52, 120, 420}, size[4] = {2.1, 3.9, 7.5, 26}, soft[4] = {0.6, 0.6, 0.6, 0.95}, speed[4] = {55, 95, 170, 420}, thick[4] = {0.75, 0.9, 0.95, 0.4};
            if (kind != 2) for (int n = 0; n < 4; n++) {
                cells[n] = float4(70, 135, 300, 1000)[n]; size[n] = float4(5.5, 10, 21, 78)[n] * (kind == 4 ? 1.25 : 1.0);
                soft[n] = float4(0.14, 0.09, 0.05, 0.34)[n]; speed[n] = float4(62, 110, 200, 470)[n]; thick[n] = float4(0.85, 0.95, 1.0, 0.6)[n];
            }
            for (int n = 0; n < 4; n++) {
                float4 one = falling(p + 173.0 * float(n), near[n], cells[n] * unit, size[n] * unit, soft[n], speed[n] * unit, kind, c);
                float3 looks = clamp(one.rgb * lit, 0.0, 1.0);
                colour = mix(colour, kind == 2 ? max(looks, colour) : looks, one.a * seen(near[n], depth) * thick[n]);  // Snow is never a dark speck on the moon.
            }
        }
    }
    float nextCovers = 0.0;
    if (flying) {
        float2 there = float2(next.get_width(), next.get_height()), q = there - abs(there - fmod(abs(coming), 2.0 * there));  // Just past its edge, its reflection.
        float4 one = next.sample(smooth, q);
        float edge = 4.0 * scene * (1.0 - scene) * (1.0 - things.a) * (1.0 - people.a);
        colour = mix(one.rgb, colour, shown);
        colour = 1.0 - (1.0 - colour) * (1.0 - clamp(float3(c.light) * edge * 0.30, 0.0, 1.0));  // Light spills round the opening.
        nextCovers = one.a * (1.0 - shown);
    }
    colour += (hash(p + 0.37) - 0.5) / 255.0;  // Smooth skies stay smooth in 8 bits.
    // What covers words laid in the scene: people, and the things marked for it in the back picture's alpha.
    float covers = c.peopleOnly > 0.5 ? people.a : max(people.a, things.a * back.sample(nearness, m).a);
    out.write(float4(clamp(colour, 0.0, 1.0), max(covers * (flying ? shown : 1.0), nextCovers)), id);
}
// The moments of one frame while the shutter is open, added up and shared out.
kernel void gather(texture2d<float> one [[texture(0)]], texture2d<float, access::read_write> sum [[texture(1)]], constant float2 &share [[buffer(0)]], uint2 id [[thread_position_in_grid]]) {
    float4 before = share.y > 0.5 ? float4(0.0) : sum.read(id);
    sum.write(before + one.read(id) * share.x, id);
}
// A video's frame laid out as a picture's layers: the scene (with them painted out as far as they have gone) and the people.
kernel void footage(texture2d<float> frame [[texture(0)]], texture2d<float> masks [[texture(1)]], texture2d<float> nears [[texture(2)]], texture2d<float> plate [[texture(3)]], texture2d<float> sheet [[texture(8)]],
                    texture2d<float, access::write> back [[texture(4)]], texture2d<float, access::write> front [[texture(5)]], texture2d<float, access::write> backNear [[texture(6)]], texture2d<float, access::write> frontNear [[texture(7)]],
                    constant Frame &c [[buffer(0)]], constant Film &film [[buffer(4)]], uint2 id [[thread_position_in_grid]]) {
    float2 p = float2(id) + 0.5, share = p / float2(frame.get_width(), frame.get_height()), size = float2(masks.get_width(), masks.get_height() / 3);
    float2 on = clamp(share * size, 0.5, size - 0.5);
    float everyone = masks.sample(smooth, on).r, them = masks.sample(smooth, on + float2(0.0, size.y)).r;
    float3 colour = frame.read(id).rgb, scene = colour;
    if (film.painted > 0.0) {
        float gone = masks.sample(smooth, on + float2(0.0, 2.0 * size.y)).r * film.painted;
        if (gone > 0.0) {
            float2 grid = float2(sheet.get_width(), sheet.get_height() / 2), cell = clamp(share * grid, 0.5, grid - 0.5);
            float2 at = p + sheet.sample(smooth, cell).rg * float(frame.get_width());
            float3 q = float3(dot(film.a.xyz, float3(at, 1.0)), dot(film.b.xyz, float3(at, 1.0)), dot(film.c.xyz, float3(at, 1.0)));
            scene = mix(scene, clamp(sharp(plate, q.xy / q.z).rgb + sheet.sample(smooth, cell + float2(0.0, grid.y)).rgb, 0.0, 1.0), gone);
        }
    }
    bool chosen = c.dusted > 0.0 || film.painted > 0.0 || c.energy > 0.5;
    back.write(float4(scene, chosen ? everyone * (1.0 - them) : 0.0), id);  // Alpha: who else is there.
    front.write(float4(colour, chosen ? them : everyone), id);
    backNear.write(float4(nears.sample(smooth, share * float2(nears.get_width(), nears.get_height())).r), id);
    frontNear.write(float4(c.who), id);
}
// The same while time stands still: the world as it was at another moment, without them, and them as they are now. The world is
// two layers, for they pass by at different rates as the camera walks: the place, and whoever else stood there. `then`: of the
// world's moment, one under another: where everybody is painted out, whoever else is there with the place beside them,
// and without it, and those who stand nearer than they do now; and of this moment, how much of the ground about them is seen
// as it is now, for their shadow and their reflection.
static float2 through(float4 a, float4 b, float4 c, float2 p) { float3 q = float3(p, 1.0); return float2(dot(a.xyz, q), dot(b.xyz, q)) / dot(c.xyz, q); }
static float cutAt(texture2d<float> masks, float2 p, float2 whole, float2 size, float which) { return masks.sample(smooth, clamp(p / whole * size, 0.5, size - 0.5) + float2(0.0, which * size.y)).r; }
// Somebody's own colours to the very edge (rgb), and their cut-out: what is behind them there is not what they are laid over.
static float4 cutFrom(texture2d<float> picture, texture2d<float> masks, float2 p, float2 whole, float2 size, float which, float edge) {
    float them = cutAt(masks, p, whole, size, which);
    float2 way = float2(cutAt(masks, p + float2(edge, 0.0), whole, size, which) - cutAt(masks, p - float2(edge, 0.0), whole, size, which), cutAt(masks, p + float2(0.0, edge), whole, size, which) - cutAt(masks, p - float2(0.0, edge), whole, size, which));
    float much = length(way);
    return float4(picture.sample(smooth, them > 0.0 && much > 0.05 ? p + way / much * min(1.0, 3.0 * much) * 2.0 * edge : p).rgb, them);
}
static float3 calmed(float3 colour, float much) {
    float grey = dot(colour, float3(0.2126, 0.7152, 0.0722));
    return mix(colour, mix(float3(grey), colour, 0.68) * float3(0.92, 0.98, 1.05), much);
}
kernel void stood(texture2d<float> frame [[texture(0)]], texture2d<float> masks [[texture(1)]], texture2d<float> nears [[texture(2)]], texture2d<float> plate [[texture(3)]],
                  texture2d<float, access::write> back [[texture(4)]], texture2d<float, access::write> front [[texture(5)]], texture2d<float, access::write> backNear [[texture(6)]], texture2d<float, access::write> frontNear [[texture(7)]],
                  texture2d<float> sheet [[texture(8)]], texture2d<float> world [[texture(9)]], texture2d<float> then [[texture(10)]], texture2d<float> worldSheet [[texture(11)]],
                  constant Frame &c [[buffer(0)]], constant Film &film [[buffer(4)]], constant Still &still [[buffer(6)]], uint2 id [[thread_position_in_grid]]) {
    float2 p = float2(id) + 0.5, whole = float2(frame.get_width(), frame.get_height()), size = float2(masks.get_width(), masks.get_height() / 3), grid = float2(sheet.get_width(), sheet.get_height() / 2), row = float2(0.0, grid.y);
    float unit = max(whole.x, whole.y) / 1920.0;
    // The ripple bends what is seen through it, as hot air does.
    float2 out = p - still.at; float far = length(out), past = (far - still.reach) / ((still.runs > 0.5 ? 130.0 : 90.0) * unit);
    float2 seen = p + out / max(far, 1.0) * (-(still.runs > 0.5 ? 44.0 : 26.0) * unit * still.wave * past * exp(-past * past));
    float2 share = clamp(seen / whole, 0.0, 1.0), cell = clamp(share * grid, 0.5, grid - 0.5), on = clamp(share * size, 0.5, size - 0.5);
    // Where this is in the world's frame, and that in the plate.
    float4 lies = worldSheet.sample(smooth, cell + 2.0 * row), light4 = worldSheet.sample(smooth, cell + 3.0 * row);  // How far, and how well it is still seen there; how much lighter that moment is than this one.
    float3 light = light4.rgb;
    float2 y = seen + lies.xy * whole.x, there = clamp(y / whole * grid, 0.5, grid - 0.5), at = clamp(y / whole * size, 0.5, size - 0.5);
    float inside = smoothstep(0.0, 24.0 * unit, min(min(y.x, whole.x - y.x), min(y.y, whole.y - y.y))) * lies.z;
    float hidden = then.sample(smooth, at).r, about = then.sample(smooth, on + float2(0.0, 4.0 * size.y)).r;
    float3 stands = sharp(world, y).rgb, now = sharp(frame, seen).rgb, alone = now;
    if (hidden > 0.0) stands = mix(stands, clamp(sharp(plate, through(still.a, still.b, still.c, y + worldSheet.sample(smooth, there).rg * whole.x)).rgb + worldSheet.sample(smooth, there + row).rgb, 0.0, 1.0), hidden);
    float gone = inside < 1.0 ? masks.sample(smooth, on + float2(0.0, 2.0 * size.y)).r : 0.0;
    if (gone > 0.0) alone = mix(now, clamp(sharp(plate, through(film.a, film.b, film.c, seen + sheet.sample(smooth, cell).rg * whole.x)).rgb + sheet.sample(smooth, cell + row).rgb, 0.0, 1.0), gone);
    float3 colour = mix(alone + light, stands, inside);  // Past the edge of that moment there is only this one.
    // Whoever else stood there, over it. Where they and the place have hardly parted, the place beside them comes with them as it was.
    float2 z = seen + float2(lies.a, light4.a) * whole.x;
    float theirs = smoothstep(0.0, 4.0 * unit, min(min(z.x, whole.x - z.x), min(z.y, whole.y - z.y))), parted = smoothstep(1.5 * unit, 7.0 * unit, length(z - y)), nearer = cutAt(then, z, whole, size, 3.0) * theirs;
    float4 other_ = cutFrom(world, then, z, whole, size, 2.0, 1.6 * unit);
    float beside = cutAt(then, z, whole, size, 1.0);
    colour = mix(colour, mix(sharp(world, z).rgb, other_.rgb, parted), max(other_.a, beside * (1.0 - parted)) * theirs);
    colour = clamp(mix(colour, now + light, about), 0.0, 1.0);
    float within = 1.0 - smoothstep(-0.6, 0.6, past), other = still.runs > 0.5 ? 1.0 - within : 1.0, calm = still.calm * (still.runs > 0.5 ? other : within);
    colour = mix(now, colour, other);  // Time runs again inside the ripple.
    colour = calmed(colour, calm) + float3(0.55, 0.75, 1.0) * 0.07 * still.wave * exp(-past * past * 2.5);
    // Their own colours to the very edge: what was behind them there is not what is behind them here.
    float2 h = still.runs > 0.5 ? seen : p;  // Then it bends them too, for they are in what is seen through it.
    float4 own = cutFrom(frame, masks, h, whole, size, 1.0, 1.6 * unit);
    back.write(float4(clamp(colour, 0.0, 1.0), 0.0), id);
    front.write(float4(clamp(own.rgb + light * other, 0.0, 1.0), own.a * (1.0 - nearer * other)), id);
    backNear.write(float4(nears.sample(smooth, share * float2(nears.get_width(), nears.get_height())).r), id);
    frontNear.write(float4(c.who), id);
}
kernel void marked(texture2d<float> front [[texture(0)]], texture2d<float, access::write> outside [[texture(1)]], texture2d<float, access::write> inside [[texture(2)]], uint2 id [[thread_position_in_grid]]) {
    bool on = front.read(id).a > 0.5; outside.write(float4(on ? 1.0 : 0.0), id); inside.write(float4(on ? 0.0 : 1.0), id);
}
kernel void given(texture2d<float> sum [[texture(0)]], texture2d<float, access::write> out [[texture(1)]], uint2 id [[thread_position_in_grid]]) { out.write(sum.read(id), id); }
"""

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { fail("No GPU found.") }
let pipeline: MTLComputePipelineState, gatherPipeline: MTLComputePipelineState, givenPipeline: MTLComputePipelineState, grainPipeline: MTLRenderPipelineState, ribbonPipeline: MTLRenderPipelineState, sparkPipeline: MTLRenderPipelineState, lampPipeline: MTLRenderPipelineState, flungPipeline: MTLRenderPipelineState
let footagePipeline: MTLComputePipelineState, markedPipeline: MTLComputePipelineState, stoodPipeline: MTLComputePipelineState, keepPipeline: MTLComputePipelineState, keptPipeline: MTLRenderPipelineState
let posedPipeline: MTLComputePipelineState, dressedPipeline: MTLComputePipelineState, drawnAlongPipeline: MTLComputePipelineState
do {
    let library = try device.makeLibrary(source: source, options: nil)
    pipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "draw")!)
    gatherPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "gather")!)
    givenPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "given")!)
    posedPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "posed")!)
    dressedPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "dressed")!)
    drawnAlongPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "drawnAlong")!)
    let points = MTLRenderPipelineDescriptor()
    points.vertexFunction = library.makeFunction(name: "grainPoint"); points.fragmentFunction = library.makeFunction(name: "grainDrawn")
    points.inputPrimitiveTopology = .point
    let into = points.colorAttachments[0]!
    into.pixelFormat = .rgba16Float; into.isBlendingEnabled = true  // One over another; a colour comes already times its cover.
    into.sourceRGBBlendFactor = .one; into.sourceAlphaBlendFactor = .one
    into.destinationRGBBlendFactor = .oneMinusSourceAlpha; into.destinationAlphaBlendFactor = .oneMinusSourceAlpha
    grainPipeline = try device.makeRenderPipelineState(descriptor: points)
    points.vertexFunction = library.makeFunction(name: "keptPoint")
    keptPipeline = try device.makeRenderPipelineState(descriptor: points)
    footagePipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "footage")!)
    stoodPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "stood")!)
    markedPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "marked")!)
    keepPipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "keepGrains")!)
    func added(_ vertex: String, _ fragment: String, _ kind: MTLPrimitiveTopologyClass) throws -> MTLRenderPipelineState {  // Light on light adds up.
        let d = MTLRenderPipelineDescriptor()
        d.vertexFunction = library.makeFunction(name: vertex); d.fragmentFunction = library.makeFunction(name: fragment); d.inputPrimitiveTopology = kind
        let into = d.colorAttachments[0]!
        into.pixelFormat = .rgba16Float; into.isBlendingEnabled = true
        into.sourceRGBBlendFactor = .one; into.sourceAlphaBlendFactor = .one; into.destinationRGBBlendFactor = .one; into.destinationAlphaBlendFactor = .one
        return try device.makeRenderPipelineState(descriptor: d)
    }
    ribbonPipeline = try added("ribbonPoint", "ribbonDrawn", .triangle)
    sparkPipeline = try added("sparkPoint", "sparkDrawn", .point)
    flungPipeline = try added("flungPoint", "flungDrawn", .triangle)
    points.vertexFunction = library.makeFunction(name: "lampPoint"); points.fragmentFunction = library.makeFunction(name: "lampDrawn")
    lampPipeline = try device.makeRenderPipelineState(descriptor: points)
}
catch { fail("Could not set up the GPU: \(error)") }

func texture(_ format: MTLPixelFormat, _ usage: MTLTextureUsage, _ storage: MTLStorageMode = .shared, _ width: Int = width, _ height: Int = height) -> MTLTexture {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: false)
    d.usage = usage; d.storageMode = storage
    guard let t = device.makeTexture(descriptor: d) else { fail("The picture is too big for the GPU.") }
    return t
}
/// One picture's layers, and the textures its frames are drawn into.
struct Picture { let width: Int, height: Int, grainCount: Int, layers: [MTLTexture], out: MTLTexture, grains: MTLTexture, trails: MTLTexture, edges: Edges, evening: Evening?, acting: Acting?, clean: MTLTexture? }
/// What night is for a picture: its sky, its numbers, its lamps, and what the lamps are drawn into.
struct Evening { let sky: MTLTexture, facts: MTLBuffer, lamps: MTLBuffer, count: Int, far: MTLTexture, near: MTLTexture }
/// How far each pixel is from the people, outside them and inside, found the first time their outline burns.
final class Edges { var outside: MTLTexture?, inside: MTLTexture? }
/// The people of a picture moving by themselves: who they are, how each moves at every frame, what they hold, and the bent layers.
final class Acting {
    let head: [Float], people: MTLBuffer, things: MTLBuffer, drives: [Float], held: [MTLTexture], layers: [MTLTexture], far: [MTLTexture]
    var outside: MTLTexture?, inside: MTLTexture?
    init(_ head: [Float], _ people: MTLBuffer, _ things: MTLBuffer, _ drives: [Float], _ held: [MTLTexture], _ layers: [MTLTexture], _ far: [MTLTexture]) {
        self.head = head; self.people = people; self.things = things; self.drives = drives; self.held = held; self.layers = layers; self.far = far
    }
}
func acting(_ data: Data, _ width: Int, _ height: Int, _ load: (String, MTLPixelFormat) -> MTLTexture) -> Acting {
    let all = data.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) }
    guard all.count >= 16 else { fail("How the people move is not whole.") }
    let people = Int(all[0]), frames = Int(all[1]), things = Int(all[3]), first = 16 + people * 44, second = first + things * 8
    guard people > 0, frames > 0, things <= 4, all.count == second + frames * (people * 10 + 4),
          let who = device.makeBuffer(bytes: Array(all[16..<first]), length: people * 176), let what = device.makeBuffer(bytes: Array(all[first..<second]) + [0], length: things * 32 + 4) else { fail("How the people move is not whole.") }
    return Acting(Array(all[0..<16]), who, what, Array(all[second...]), (0..<things).map { load("held\($0).rgba", .rgba8Unorm) },
                  (0..<6).map { texture($0 < 3 ? .rgba8Unorm : .r32Float, [.shaderRead, .shaderWrite], .private, width, height) },
                  (0..<3).map { _ in texture(.rg32Float, [.shaderRead, .shaderWrite], .private, width / 4 + 2, height / 4 + 2) })
}
/// The layers of `picture` as they are `seconds` into the shot, and how far it is to the people's outline then.
func bend(_ picture: Picture, _ now: Acting, _ seconds: Float, _ buffer: MTLCommandBuffer) {
    let head = now.head, width = picture.width, height = picture.height
    let people = Int(head[0]), each = people * 10 + 4, at = min(max(0, Int((seconds * head[2]).rounded())), Int(head[1]) - 1) * each
    let hits = Array(now.drives[(at + people * 10)..<(at + each)])
    for k in 0..<3 {
        let act: [Float] = [seconds, head[0], head[3], Float(k), Float(width), Float(height), head[4], head[8], head[5], head[6], hits[3], hits[0], hits[1], hits[2]]
        let numbers: (MTLComputeCommandEncoder) -> Void = {
            $0.setBytes(act, length: 56, index: 0); $0.setBuffer(now.people, offset: 0, index: 1)
            $0.setBytes(Array(now.drives[at..<(at + people * 10)]), length: people * 40, index: 2); $0.setBuffer(now.things, offset: 0, index: 3)
        }
        compute(posedPipeline, [now.far[k]], now.far[k].width, now.far[k].height, buffer, numbers)
        compute(dressedPipeline, [picture.layers[k], picture.layers[3 + k], now.far[k], now.layers[k], now.layers[3 + k]] + (0..<4).map { $0 < now.held.count ? now.held[$0] : nothing }, width, height, buffer, numbers)
    }
    if let out = picture.edges.outside, let within = picture.edges.inside {
        let outside = now.outside ?? texture(.r32Float, [.shaderRead, .shaderWrite], .private, width, height), inside = now.inside ?? texture(.r32Float, [.shaderRead, .shaderWrite], .private, width, height)
        now.outside = outside; now.inside = inside
        compute(drawnAlongPipeline, [out, now.far[2], outside], width, height, buffer); compute(drawnAlongPipeline, [within, now.far[2], inside], width, height, buffer)
    }
}
func opened(_ folder: URL, _ width: Int, _ height: Int, _ out: MTLTexture) -> Picture {
    func load(_ name: String, _ format: MTLPixelFormat) -> MTLTexture {
        guard let data = try? Data(contentsOf: folder.appendingPathComponent(name)), data.count == width * height * 4 else { fail("\(name) is missing or the wrong size.") }
        let t = texture(format, .shaderRead, .shared, width, height)
        data.withUnsafeBytes { t.replace(region: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0, withBytes: $0.baseAddress!, bytesPerRow: width * 4) }
        return t
    }
    var evening: Evening?
    if let data = try? Data(contentsOf: folder.appendingPathComponent("night.f32")) {
        let count = (data.count - 64) / 32
        guard count >= 0, let facts = data.withUnsafeBytes({ device.makeBuffer(bytes: $0.baseAddress!, length: 64) }),
              let lamps = data.withUnsafeBytes({ device.makeBuffer(bytes: $0.baseAddress! + (count > 0 ? 64 : 0), length: max(32, count * 32)) }) else { fail("The night is not whole.") }
        evening = Evening(sky: load("night.rgba", .rgba8Unorm), facts: facts, lamps: lamps, count: count, far: texture(.rgba16Float, [.shaderRead, .renderTarget], .private, width, height), near: texture(.rgba16Float, [.shaderRead, .renderTarget], .private, width, height))
    }
    let act = (try? Data(contentsOf: folder.appendingPathComponent("act.f32"))).map { acting($0, width, height, load) }
    let names = ["back", "middle", "front"], grain = max(2.0, 2.3 * Float(max(width, height)) / 1920.0)  // grainSize in the shader.
    return Picture(width: width, height: height, grainCount: Int((Float(width) / grain).rounded(.up)) * Int((Float(height) / grain).rounded(.up)),
                   layers: names.map { load($0 + ".rgba", .rgba8Unorm) } + names.map { load($0 + ".f32", .r32Float) }, out: out,
                   grains: texture(.rgba16Float, [.shaderRead, .renderTarget], .private, width, height),
                   trails: texture(.rgba16Float, [.shaderRead, .renderTarget], .private, width, height), edges: Edges(), evening: evening, acting: act,
                   clean: FileManager.default.fileExists(atPath: folder.appendingPathComponent("clean.rgba").path) ? load("clean.rgba", .rgba8Unorm) : nil)
}
func compute(_ pipeline: MTLComputePipelineState, _ textures: [MTLTexture], _ width: Int, _ height: Int, _ buffer: MTLCommandBuffer, _ numbers: (MTLComputeCommandEncoder) -> Void = { _ in }) {
    guard let encoder = buffer.makeComputeCommandEncoder() else { fail("The GPU stopped.") }
    encoder.setComputePipelineState(pipeline)
    for (k, t) in textures.enumerated() { encoder.setTexture(t, index: k) }
    numbers(encoder)
    encoder.dispatchThreads(MTLSize(width: width, height: height, depth: 1), threadsPerThreadgroup: MTLSize(width: 16, height: 16, depth: 1))
    encoder.endEncoding()
}
func measure(_ picture: Picture, _ box: [Float], _ buffer: MTLCommandBuffer) {
    let w = picture.width, h = picture.height, whole = MTLRegionMake2D(0, 0, w, h)
    var people = [UInt8](repeating: 0, count: w * h * 4), marks = [Float](repeating: 0, count: w * h)
    picture.layers[2].getBytes(&people, bytesPerRow: w * 4, from: whole, mipmapLevel: 0)
    func away(from kept: (UInt8) -> Bool) -> MTLTexture {
        for y in 0..<h { for x in 0..<w {  // Only those in the box count as people.
            let within = Float(x) >= box[0] && Float(y) >= box[1] && Float(x) < box[2] && Float(y) < box[3]
            marks[y * w + x] = kept(within ? people[(y * w + x) * 4 + 3] : 0) ? 1 : 0
        } }
        let from = texture(.r32Float, .shaderRead, .shared, w, h), to = texture(.r32Float, [.shaderRead, .shaderWrite], .private, w, h)
        from.replace(region: whole, mipmapLevel: 0, withBytes: marks, bytesPerRow: w * 4)
        MPSImageEuclideanDistanceTransform(device: device).encode(commandBuffer: buffer, sourceTexture: from, destinationTexture: to)
        return to
    }
    picture.edges.outside = away { $0 > 127 }
    picture.edges.inside = away { $0 <= 127 }
}
/// One frame of a picture, `v` its Frame and `flight` its Flight, over `next` when it is flying.
func draw(_ picture: Picture, _ v: [Float], _ flight: [Float], over next: MTLTexture, _ buffer: MTLCommandBuffer, film: [Float] = [Float](repeating: 0, count: 16), kept: MTLBuffer? = nil,
          ring: [Float] = [Float](repeating: 0, count: 16), flung: MTLTexture? = nil, place: MTLTexture? = nil) {
    if v[26] > 1.5 && picture.edges.outside == nil { measure(picture, Array(v[22..<26]), buffer) }
    if let act = picture.acting { bend(picture, act, v[8], buffer) }
    let layers = picture.acting?.layers ?? picture.layers
    let outside = picture.acting?.outside ?? picture.edges.outside, inside = picture.acting?.inside ?? picture.edges.inside
    if v[20] > 0 {  // Someone is turning to dust: the loose grains first, the picture under them after.
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = picture.grains
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
        pass.colorAttachments[0].storeAction = .store
        guard let drawing = buffer.makeRenderCommandEncoder(descriptor: pass) else { fail("The GPU stopped.") }
        if v[20] < 1, let kept = kept {
            drawing.setRenderPipelineState(keptPipeline)
            drawing.setVertexBytes(v, length: 128, index: 0); drawing.setVertexBuffer(kept, offset: 0, index: 1)
            drawing.setVertexBytes([Float(picture.width), Float(picture.height)], length: 8, index: 2); drawing.setVertexBytes(film, length: 64, index: 4)
            drawing.drawPrimitives(type: .point, vertexStart: 0, vertexCount: picture.grainCount)
        } else if v[20] < 1 {
            drawing.setRenderPipelineState(grainPipeline)
            drawing.setVertexTexture(layers[2], index: 0); drawing.setVertexTexture(layers[5], index: 1)
            drawing.setVertexBytes(v, length: 128, index: 0)
            drawing.drawPrimitives(type: .point, vertexStart: 0, vertexCount: picture.grainCount)
        }
        drawing.endEncoding()
    }
    if v[26] > 0.5 && v[26] < 1.5 {
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = picture.trails
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
        pass.colorAttachments[0].storeAction = .store
        guard let drawing = buffer.makeRenderCommandEncoder(descriptor: pass) else { fail("The GPU stopped.") }
        drawing.setVertexBytes(v, length: 128, index: 0)
        drawing.setVertexBytes([Float(picture.width), Float(picture.height)], length: 8, index: 1)
        drawing.setRenderPipelineState(ribbonPipeline)
        drawing.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 320, instanceCount: 5)  // STEPS x 2, STRANDS.
        drawing.setRenderPipelineState(sparkPipeline)
        drawing.drawPrimitives(type: .point, vertexStart: 0, vertexCount: 260, instanceCount: 5)  // SPARKS.
        drawing.endEncoding()
    }
    if v[28] > 0 {
        guard let evening = picture.evening else { fail("The night is missing.") }
        for (at, onto) in [evening.far, evening.near].enumerated() {
            let pass = MTLRenderPassDescriptor()
            pass.colorAttachments[0].texture = onto
            pass.colorAttachments[0].loadAction = .clear
            pass.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
            pass.colorAttachments[0].storeAction = .store
            guard let drawing = buffer.makeRenderCommandEncoder(descriptor: pass) else { fail("The GPU stopped.") }
            if evening.count > 0 {
                drawing.setRenderPipelineState(lampPipeline)
                drawing.setVertexBytes(v, length: 128, index: 0)
                drawing.setVertexBytes([Float(picture.width), Float(picture.height)], length: 8, index: 1)
                drawing.setVertexBuffer(evening.lamps, offset: 0, index: 2)
                drawing.setVertexBytes(flight, length: 64, index: 3); drawing.setVertexBytes([Float(at)], length: 4, index: 4)
                drawing.drawPrimitives(type: .point, vertexStart: 0, vertexCount: evening.count)
            }
            drawing.endEncoding()
        }
    }
    compute(pipeline, layers + [picture.out, picture.grains, next, picture.trails, outside ?? nothing, inside ?? nothing, picture.evening?.sky ?? nothing, picture.evening?.far ?? nothing, picture.evening?.near ?? nothing, flung ?? nothing, place ?? picture.clean ?? nothing], picture.width, picture.height, buffer) {
        $0.setBytes(v, length: 128, index: 0); $0.setBytes(flight, length: 64, index: 1); $0.setBytes(film, length: 64, index: 4); $0.setBytes(ring, length: 64, index: 5)
        if let evening = picture.evening { $0.setBuffer(evening.facts, offset: 0, index: 2); $0.setBuffer(evening.lamps, offset: 0, index: 3) } else { $0.setBytes(still, length: 64, index: 2); $0.setBytes(still, length: 64, index: 3) }
    }
}
let nothing = texture(.rgba8Unorm, .shaderRead, .shared, 1, 1), still = [Float](repeating: 0, count: 16)
/// A video, frame by frame: its own pixels, what is cut out of them and how near they are, laid out as a picture's layers.
func runVideo() {
    func number(_ at: Int) -> Int { guard let n = Int(arguments[at]) else { fail("A size is wrong.") }; return n }
    let maskWidth = number(5), maskHeight = number(6), nearWidth = number(8), nearHeight = number(9)
    guard let records = try? Data(contentsOf: URL(fileURLWithPath: arguments[4])), let maskPipe = FileHandle(forReadingAtPath: arguments[7]), let nearPipe = FileHandle(forReadingAtPath: arguments[10]) else { fail("A part of the video is missing.") }
    var plate = nothing
    var sheet = nothing, sheetPipe: FileHandle?
    if arguments.count >= 17 {
        guard let pipe = FileHandle(forReadingAtPath: arguments[16]) else { fail("A part of the video is missing.") }
        sheet = texture(.rgba16Float, .shaderRead, .shared, number(14), number(15)); sheetPipe = pipe
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: arguments[13])), data.count == number(11) * number(12) * 4 else { fail("The scene behind them is not whole.") }
        plate = texture(.rgba8Unorm, .shaderRead, .shared, number(11), number(12))
        data.withUnsafeBytes { plate.replace(region: MTLRegionMake2D(0, 0, plate.width, plate.height), mipmapLevel: 0, withBytes: $0.baseAddress!, bytesPerRow: plate.width * 4) }
    }
    var place: MTLTexture?, flung: MTLTexture?  // The other place of a teleport, and the sparks of its ring.
    if arguments.count == 20 {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: arguments[19])), data.count == number(17) * number(18) * 4 else { fail("The other place is not whole.") }
        place = texture(.rgba8Unorm, .shaderRead, .shared, number(17), number(18))
        data.withUnsafeBytes { place!.replace(region: MTLRegionMake2D(0, 0, place!.width, place!.height), mipmapLevel: 0, withBytes: $0.baseAddress!, bytesPerRow: place!.width * 4) }
    }
    var stills: [Float] = [], world = nothing, worldPipe: FileHandle?, then = nothing, thenPipe: FileHandle?, worldSheet = nothing, worldAt = -1  // Time standing still.
    if arguments.count == 21 {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: arguments[18])), let frames = FileHandle(forReadingAtPath: arguments[19]), let pipe = FileHandle(forReadingAtPath: arguments[20]) else { fail("The standing world is missing.") }
        stills = data.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) }; worldPipe = frames; thenPipe = pipe
        world = texture(.bgra8Unorm, .shaderRead); then = texture(.r8Unorm, .shaderRead, .shared, maskWidth, maskHeight * 5)
        worldSheet = texture(.rgba16Float, .shaderRead, .shared, sheet.width, sheet.height * 2)
    }
    guard let table = records.withUnsafeBytes({ device.makeBuffer(bytes: $0.baseAddress!, length: records.count) }) else { fail("The GPU has no room.") }
    let full: MTLTextureUsage = [.shaderRead, .shaderWrite]
    let frame = texture(.bgra8Unorm, .shaderRead), masks = texture(.r8Unorm, .shaderRead, .shared, maskWidth, maskHeight * 3), nears = texture(.r8Unorm, .shaderRead, .shared, nearWidth, nearHeight)
    let back = texture(.rgba8Unorm, full, .private), front = texture(.rgba8Unorm, full, .private), backNear = texture(.r16Float, full, .private), frontNear = texture(.r16Float, full, .private), far = texture(.r32Float, .shaderRead, .shared, 1, 1)
    let grain = max(2.0, 2.3 * Float(max(width, height)) / 1920.0), many = Int((Float(width) / grain).rounded(.up)) * Int((Float(height) / grain).rounded(.up))
    let picture = Picture(width: width, height: height, grainCount: many, layers: [back, nothing, front, backNear, far, frontNear], out: out,
                          grains: texture(.rgba16Float, [.shaderRead, .renderTarget], .private), trails: texture(.rgba16Float, [.shaderRead, .renderTarget], .private), edges: Edges(), evening: nil, acting: nil, clean: nil)
    let each = 256
    var pixels = Data(count: width * height * 4), kept: MTLBuffer?, marks: [MTLTexture] = []
    func filled(_ from: FileHandle, _ t: MTLTexture, _ row: Int) -> Bool {
        guard let data = try? from.read(upToCount: row * t.height), data.count == row * t.height else { return false }
        data.withUnsafeBytes { t.replace(region: MTLRegionMake2D(0, 0, t.width, t.height), mipmapLevel: 0, withBytes: $0.baseAddress!, bytesPerRow: row) }
        return true
    }
    let fps: Float = records.count > each ? records.withUnsafeBytes { 1.0 / max(1e-3, $0.loadUnaligned(fromByteOffset: each + 32, as: Float.self) - $0.loadUnaligned(fromByteOffset: 32, as: Float.self)) } : 30.0
    for index in 0..<(records.count / each) {
        let more: Bool = autoreleasepool {
            // The last cut-out stays when there is no newer one, so a frame more or less than were looked at is no trouble.
            guard filled(FileHandle.standardInput, frame, width * 4) else { return false }
            _ = filled(maskPipe, masks, maskWidth); _ = filled(nearPipe, nears, nearWidth)
            if let pipe = sheetPipe { _ = filled(pipe, sheet, sheet.width * 8) }
            var numbers = [Float](repeating: 0, count: each / 4)
            _ = numbers.withUnsafeMutableBytes { records.copyBytes(to: $0, from: (index * each)..<((index + 1) * each)) }
            let v = Array(numbers[0..<32]), film = Array(numbers[32..<48]), ring = Array(numbers[48..<64])
            guard let buffer = queue.makeCommandBuffer() else { fail("The GPU stopped.") }
            if let frames = worldPipe, let pipe = thenPipe, index < stills.count / 20, stills[index * 20] > 0.5 {  // The world of another moment.
                let one = Array(stills[(index * 20)..<((index + 1) * 20)])
                while worldAt < Int(one[7]) { guard filled(frames, world, width * 4) else { fail("The standing world is not whole.") }; worldAt += 1 }
                guard filled(pipe, then, maskWidth), filled(pipe, worldSheet, sheet.width * 8) else { fail("The standing world is not whole.") }
                compute(stoodPipeline, [frame, masks, nears, plate, back, front, backNear, frontNear, sheet, world, then, worldSheet], width, height, buffer) { $0.setBytes(v, length: 128, index: 0); $0.setBytes(film, length: 64, index: 4); $0.setBytes(one, length: 80, index: 6) }
            } else { compute(footagePipeline, [frame, masks, nears, plate, back, front, backNear, frontNear, sheet], width, height, buffer) { $0.setBytes(v, length: 128, index: 0); $0.setBytes(film, length: 64, index: 4) } }
            if v[20] > 0 {
                if kept == nil { kept = device.makeBuffer(length: many * 32, options: .storageModePrivate) }
                guard let kept = kept, let encoder = buffer.makeComputeCommandEncoder() else { fail("The GPU stopped.") }
                encoder.setComputePipelineState(keepPipeline); encoder.setTexture(front, index: 0); encoder.setBytes(v, length: 128, index: 0); encoder.setBuffer(kept, offset: 0, index: 1); encoder.setBytes(film, length: 64, index: 4)
                encoder.dispatchThreads(MTLSize(width: many, height: 1, depth: 1), threadsPerThreadgroup: MTLSize(width: 256, height: 1, depth: 1))
                encoder.endEncoding()
            }
            if v[26] > 1.5 {
                if marks.isEmpty {
                    marks = [texture(.r32Float, full, .private), texture(.r32Float, full, .private)]
                    picture.edges.outside = texture(.r32Float, full, .private); picture.edges.inside = texture(.r32Float, full, .private)
                }
                compute(markedPipeline, [front, marks[0], marks[1]], width, height, buffer)
                let distance = MPSImageEuclideanDistanceTransform(device: device)
                distance.searchLimitRadius = 400
                distance.encode(commandBuffer: buffer, sourceTexture: marks[0], destinationTexture: picture.edges.outside!)
                distance.encode(commandBuffer: buffer, sourceTexture: marks[1], destinationTexture: picture.edges.inside!)
            }
            if ring[4] > 0.5 {
                if flung == nil { flung = texture(.rgba16Float, [.shaderRead, .renderTarget], .private) }
                let pass = MTLRenderPassDescriptor()
                pass.colorAttachments[0].texture = flung!; pass.colorAttachments[0].loadAction = .clear; pass.colorAttachments[0].storeAction = .store
                pass.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
                guard let drawing = buffer.makeRenderCommandEncoder(descriptor: pass) else { fail("The GPU stopped.") }
                drawing.setRenderPipelineState(flungPipeline)
                drawing.setVertexBuffer(table, offset: 0, index: 0); drawing.setVertexBytes([Float(index), fps, 0, 0], length: 16, index: 1)
                drawing.setVertexBytes([Float(width), Float(height)], length: 8, index: 2)
                drawing.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: 3000)  // FLUNG.
                drawing.endEncoding()
            }
            draw(picture, v, still, over: nothing, buffer, film: film, kept: kept, ring: ring, flung: flung, place: place)
            buffer.commit(); buffer.waitUntilCompleted()
            if buffer.error != nil { fail("The GPU stopped: \(buffer.error!)") }
            pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
            FileHandle.standardOutput.write(pixels)
            return true
        }
        if !more { break }
    }
}
let out = texture(.rgba8Unorm, [.shaderRead, .shaderWrite])
if filming { runVideo(); exit(0) }
let first = opened(folder, width, height, out)
var second: Picture?, sum: MTLTexture?
if arguments.count == 7 {
    guard let w = Int(arguments[4]), let h = Int(arguments[5]) else { fail("The next picture's size is wrong.") }
    second = opened(URL(fileURLWithPath: arguments[6]), w, h, texture(.rgba16Float, [.shaderRead, .shaderWrite], .private, w, h))
    sum = texture(.rgba32Float, [.shaderRead, .shaderWrite], .private)
}
let input = FileHandle.standardInput, output = FileHandle.standardOutput
var pixels = Data(count: width * height * 4)
let record = second == nil ? 128 : 336

while let head = try? input.read(upToCount: record), head.count == record {
    autoreleasepool {
        var v = [Float](repeating: 0, count: record / 4)
        _ = v.withUnsafeMutableBytes { head.copyBytes(to: $0) }
        guard let buffer = queue.makeCommandBuffer() else { fail("The GPU stopped.") }
        var given = true
        if let second = second, let sum = sum, v[64] > 0.5 {
            draw(second, Array(v[32..<64]), still, over: nothing, buffer)
            draw(first, Array(v[0..<32]), Array(v[64..<80]), over: second.out, buffer)
            compute(gatherPipeline, [out, sum], width, height, buffer) { $0.setBytes([v[80], v[81]], length: 8, index: 0) }
            given = v[82] > 0.5
            if given { compute(givenPipeline, [sum, out], width, height, buffer) }
        } else {
            draw(first, Array(v[0..<32]), still, over: nothing, buffer)
        }
        buffer.commit(); buffer.waitUntilCompleted()
        if buffer.error != nil { fail("The GPU stopped: \(buffer.error!)") }
        if given {
            pixels.withUnsafeMutableBytes { out.getBytes($0.baseAddress!, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0) }
            output.write(pixels)
        }
    }
}
