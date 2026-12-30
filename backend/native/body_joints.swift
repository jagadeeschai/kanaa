// Where people's heads, arms and hips are in a picture, with Apple's Vision: what says whether somebody was cut out with
// their arms. Prints one line of JSON, a list for each person: [[name, x, y, confidence]...], shares of the picture, origin top-left.
import Foundation
import Vision

let handler = VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1]), options: [:])
let request = VNDetectHumanBodyPoseRequest()
do { try handler.perform([request]) } catch {
    FileHandle.standardError.write("\(error)\n".data(using: .utf8)!); exit(1)
}
let names: [(VNHumanBodyPoseObservation.JointName, String)] = [(.neck, "body"), (.root, "body"), (.leftShoulder, "body"), (.rightShoulder, "body"),
    (.leftElbow, "left"), (.leftWrist, "left"), (.rightElbow, "right"), (.rightWrist, "right")]
let found: [[[Any]]] = (request.results ?? []).map { person in
    names.compactMap { joint, name in
        guard let point = try? person.recognizedPoint(joint), point.confidence > 0.3 else { return nil }
        return [name, Double(point.location.x), Double(1 - point.location.y), Double(point.confidence)]
    }
}
print(String(data: try! JSONSerialization.data(withJSONObject: found), encoding: .utf8)!)
