// Looks through a filmed clip or a photo and listens to it, for Clips to movie (app/services/clip_eye.py): how good each
// moment looks, who is in it and how well, what it resembles, and what is heard. All with what is already in macOS (Vision
// and Sound Analysis), on this Mac.
//
//   clip_eye video FILE FRAMES   (small grey frames go to FRAMES, for the camera's movement)
//   clip_eye image FILE
//
// Prints one JSON object. Boxes are [x, y, w, h] as shares of the picture, origin top-left. Prints are 8-bit, base64.
import AVFoundation
import CoreImage
import Foundation
import SoundAnalysis
import Vision

let LOOKS = 2.5  // A second: how often the picture is judged.
let STEPS = 10.0  // A second: how often the camera's movement is followed.
let LONG = 1280.0  // The longer side of the picture that is judged: a small face still shows.
let SMALL = 160  // The width of the grey frames.
let LISTEN = 0.975  // Seconds: how much is listened to at a time.

func fail(_ words: String) -> Never { FileHandle.standardError.write((words + "\n").data(using: .utf8)!); exit(1) }
func short(_ value: Double) -> Double { value.isFinite ? (value * 10000).rounded() / 10000 : 0 }
func box(_ r: CGRect) -> [Double] { [short(r.minX), short(1 - r.maxY), short(r.width), short(r.height)] }

/// A picture's print in 8 bits a number, which is plenty to say how alike two are.
func pressed(_ print: VNFeaturePrintObservation) -> String {
    let values = print.data.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) }
    let length = max(1e-6, sqrt(values.reduce(0) { $0 + $1 * $1 }))
    // A number of a unit-length print this long is rarely over a fifth.
    return Data(values.map { UInt8(bitPattern: Int8(max(-127, min(127, ($0 / length) * 5 * 127)))) }).base64EncodedString()
}

/// What Vision says of one picture.
func judge(_ handler: VNImageRequestHandler, labels: Bool) -> [String: Any] {
    let faces = VNDetectFaceCaptureQualityRequest(), turned = VNDetectFaceRectanglesRequest(), people = VNDetectHumanRectanglesRequest(), likeness = VNGenerateImageFeaturePrintRequest(), what = VNClassifyImageRequest()
    people.upperBodyOnly = false
    var asked: [VNRequest] = [faces, turned, people, likeness]
    if labels { asked.append(what) }
    var beauty: VNRequest?
    if #available(macOS 15.0, *) { let request = VNCalculateImageAestheticsScoresRequest(); beauty = request; asked.append(request) }
    // One that fails must not take the others with it.
    if (try? handler.perform(asked)) == nil { for request in asked { try? handler.perform([request]) } }
    var said: [String: Any] = [:]
    if #available(macOS 15.0, *), let found = (beauty as? VNCalculateImageAestheticsScoresRequest)?.results?.first {
        said["beauty"] = short(Double(found.overallScore)); said["plain"] = found.isUtility
    }
    let yaws = (turned.results ?? []).map { ($0.boundingBox, $0.yaw?.doubleValue ?? 0) }
    let seen = (faces.results ?? []).prefix(12).map { face -> (CGRect, Double, Double) in
        let yaw = yaws.max { a, b in a.0.intersection(face.boundingBox).width < b.0.intersection(face.boundingBox).width }
        return (face.boundingBox, Double(face.faceCaptureQuality ?? 0), yaw.map { $0.0.intersects(face.boundingBox) ? $0.1 : 0 } ?? 0)
    }
    said["faces"] = seen.map { box($0.0) + [short($0.1), short($0.2)] }
    // Whose face it is: the head, and the shoulders with what they wear, each as a print of its own.
    said["who"] = seen.map { face, _, _ -> [String] in
        let whole = CGRect(x: 0, y: 0, width: 1, height: 1)
        let head = face.insetBy(dx: -face.width * 0.25, dy: -face.height * 0.25).intersection(whole)
        let chest = CGRect(x: face.minX - face.width * 0.6, y: face.minY - face.height * 1.6, width: face.width * 2.2, height: face.height * 1.5).intersection(whole)
        return [head, chest].map { part in
            guard part.width > 0.01, part.height > 0.01 else { return "" }
            let request = VNGenerateImageFeaturePrintRequest(); request.regionOfInterest = part
            try? handler.perform([request])
            return request.results?.first.map(pressed) ?? ""
        }
    }
    said["people"] = (people.results ?? []).filter { $0.confidence >= 0.4 }.prefix(20).map { box($0.boundingBox) + [short(Double($0.confidence))] }
    said["print"] = likeness.results?.first.map(pressed) ?? ""
    if labels { said["what"] = Dictionary((what.results ?? []).filter { $0.confidence > 0.3 }.prefix(12).map { ($0.identifier, short(Double($0.confidence))) }, uniquingKeysWith: max) }
    return said
}

final class Heard: NSObject, SNResultsObserving {
    var said: [[String: Any]] = []
    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let found = result as? SNClassificationResult else { return }
        said.append(["t": short(found.timeRange.start.seconds), "is": Dictionary(found.classifications.filter { $0.confidence >= 0.15 }.prefix(8).map { ($0.identifier, short($0.confidence)) }, uniquingKeysWith: max)])
    }
}

/// What is heard, window by window. A clip without sound, or with one that can't be read, is only silent.
func listen(_ url: URL) -> [[String: Any]] {
    let heard = Heard()
    guard let request = try? SNClassifySoundRequest(classifierIdentifier: .version1), let analyzer = try? SNAudioFileAnalyzer(url: url) else { return [] }
    request.windowDuration = CMTime(seconds: LISTEN, preferredTimescale: 48000)
    request.overlapFactor = 0.5
    guard (try? analyzer.add(request, withObserver: heard)) != nil else { return [] }
    analyzer.analyze()
    return heard.said
}

/// How loud each tenth of a second is, in dB below full.
func loudness(_ asset: AVAsset, _ track: AVAssetTrack) -> [Double] {
    guard let reader = try? AVAssetReader(asset: asset) else { return [] }
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: [AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 16000, AVNumberOfChannelsKey: 1, AVLinearPCMBitDepthKey: 32, AVLinearPCMIsFloatKey: true, AVLinearPCMIsNonInterleaved: false])
    guard reader.canAdd(output) else { return [] }
    reader.add(output); reader.startReading()
    var levels: [Double] = [], sum = 0.0, count = 0
    while let buffer = output.copyNextSampleBuffer(), let block = CMSampleBufferGetDataBuffer(buffer) {
        var samples = [Float](repeating: 0, count: CMBlockBufferGetDataLength(block) / 4)
        CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: samples.count * 4, destination: &samples)
        for sample in samples {
            sum += Double(sample * sample); count += 1
            if count == 1600 { levels.append((10 * log10(max(1e-9, sum / 1600)) * 10).rounded() / 10); sum = 0; count = 0 }
        }
    }
    return levels
}

guard CommandLine.arguments.count >= 3 else { fail("clip_eye video FILE FRAMES | clip_eye image FILE") }
let url = URL(fileURLWithPath: CommandLine.arguments[2])
var answer: [String: Any] = [:]

if CommandLine.arguments[1] == "image" {
    guard let picture = CIImage(contentsOf: url, options: [.applyOrientationProperty: true]) else { fail("This picture could not be read.") }
    let scale = min(1, LONG / max(picture.extent.width, picture.extent.height))
    let smaller = picture.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
    guard let ready = CIContext().createCGImage(smaller, from: smaller.extent.integral) else { fail("This picture could not be read.") }
    answer["looks"] = [judge(VNImageRequestHandler(cgImage: ready, options: [:]), labels: true).merging(["t": 0.0]) { a, _ in a }]
} else {
    guard CommandLine.arguments.count >= 4, FileManager.default.createFile(atPath: CommandLine.arguments[3], contents: nil), let frames = FileHandle(forWritingAtPath: CommandLine.arguments[3]) else { fail("Nowhere to put the frames.") }
    let asset = AVURLAsset(url: url, options: [AVURLAssetPreferPreciseDurationAndTimingKey: true])
    let done = DispatchSemaphore(value: 0)
    var pictures: AVAssetTrack?, sound: AVAssetTrack?, natural = CGSize.zero, turn = CGAffineTransform.identity
    Task {
        pictures = try? await asset.loadTracks(withMediaType: .video).first
        sound = try? await asset.loadTracks(withMediaType: .audio).first
        if let pictures { (natural, turn) = (try? await pictures.load(.naturalSize, .preferredTransform)) ?? (.zero, .identity) }
        done.signal()
    }
    done.wait()
    guard let pictures, natural.width > 0, let reader = try? AVAssetReader(asset: asset) else { fail("This video could not be read.") }
    // The sound is gone through beside the picture.
    var heard: [[String: Any]] = [], loud: [Double] = []
    let listening = DispatchGroup()
    if let sound {
        DispatchQueue.global().async(group: listening) { heard = listen(url) }
        DispatchQueue.global().async(group: listening) { loud = loudness(asset, sound) }
    }
    let scale = min(1, LONG / max(natural.width, natural.height)), wide = Int(natural.width * scale) / 2 * 2, tall = Int(natural.height * scale) / 2 * 2
    // Asked for in the colours of an ordinary screen: a phone's HDR would look washed out, and be judged so.
    let output = AVAssetReaderTrackOutput(track: pictures, outputSettings: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange, kCVPixelBufferWidthKey as String: wide, kCVPixelBufferHeightKey as String: tall,
        AVVideoColorPropertiesKey: [AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2, AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2, AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2]])
    output.alwaysCopiesSampleData = false
    reader.add(output)
    guard reader.startReading() else { fail("This video could not be read: \(reader.error?.localizedDescription ?? "")") }
    let degrees = (Int((atan2(turn.b, turn.a) * 180 / .pi).rounded()) + 360) % 360
    let orientation: CGImagePropertyOrientation = [90: .right, 180: .down, 270: .left][degrees] ?? .up
    let small = max(2, SMALL * tall / wide / 2 * 2)
    var looks: [[String: Any]] = [], steps: [Double] = [], nextLook = 0.0, nextStep = 0.0, last = 0.0
    let judging = DispatchQueue(label: "judge"), room = DispatchSemaphore(value: 3)
    while let sample = output.copyNextSampleBuffer() {
        autoreleasepool {
            let at = CMSampleBufferGetPresentationTimeStamp(sample).seconds
            guard at.isFinite, let picture = CMSampleBufferGetImageBuffer(sample) else { return }
            last = at
            if at + 1e-4 >= nextStep {
                nextStep = max(nextStep + 1 / STEPS, at)
                // The brightness alone, averaged down.
                CVPixelBufferLockBaseAddress(picture, .readOnly)
                let base = CVPixelBufferGetBaseAddressOfPlane(picture, 0)!.assumingMemoryBound(to: UInt8.self), row = CVPixelBufferGetBytesPerRowOfPlane(picture, 0)
                let w = CVPixelBufferGetWidthOfPlane(picture, 0), h = CVPixelBufferGetHeightOfPlane(picture, 0)
                var grey = [UInt8](repeating: 0, count: SMALL * small)
                for y in 0..<small {
                    let y0 = y * h / small, y1 = max(y0 + 1, (y + 1) * h / small)
                    for x in 0..<SMALL {
                        let x0 = x * w / SMALL, x1 = max(x0 + 1, (x + 1) * w / SMALL)
                        var total = 0, n = 0
                        for yy in stride(from: y0, to: y1, by: 2) { for xx in stride(from: x0, to: x1, by: 2) { total += Int(base[yy * row + xx]); n += 1 } }
                        grey[y * SMALL + x] = UInt8(total / n)
                    }
                }
                CVPixelBufferUnlockBaseAddress(picture, .readOnly)
                frames.write(Data(grey)); steps.append(short(at))
            }
            if at + 1e-4 >= nextLook {
                nextLook = max(nextLook + 1 / LOOKS, at)
                let labels = looks.count % 5 == 0
                room.wait()
                judging.async {
                    autoreleasepool { looks.append(judge(VNImageRequestHandler(cvPixelBuffer: picture, orientation: orientation, options: [:]), labels: labels).merging(["t": short(at)]) { a, _ in a }) }
                    room.signal()
                }
            }
        }
    }
    if reader.status == .failed { fail("This video could not be read to its end: \(reader.error?.localizedDescription ?? "")") }
    judging.sync {}
    listening.wait()
    try? frames.close()
    answer = ["looks": looks, "steps": steps, "small": [SMALL, small], "turn": degrees, "seconds": short(last), "heard": heard, "loud": loud]
}
FileHandle.standardOutput.write(try! JSONSerialization.data(withJSONObject: answer))
