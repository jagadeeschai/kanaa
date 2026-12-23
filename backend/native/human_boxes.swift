// Whole people in a picture, with Apple's Vision: it finds a figure too small, or turned too far away, for a face or
// for the person mask. Prints one line of JSON, boxes as shares of the picture, origin top-left: [[x, y, w, h, confidence]...]
import Foundation
import Vision

let handler = VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1]), options: [:])
let people = VNDetectHumanRectanglesRequest()
people.upperBodyOnly = false
do { try handler.perform([people]) } catch {
    FileHandle.standardError.write("\(error)\n".data(using: .utf8)!); exit(1)
}
let found = (people.results ?? []).map { [Double($0.boundingBox.minX), Double(1 - $0.boundingBox.maxY), Double($0.boundingBox.width), Double($0.boundingBox.height), Double($0.confidence)] }
print(String(data: try! JSONSerialization.data(withJSONObject: found), encoding: .utf8)!)
