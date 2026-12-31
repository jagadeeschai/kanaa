// Where people's heads, arms, hips and legs are in a picture, with Apple's Vision: what says whether somebody was cut out with
// their arms and legs, and what moves when a picture's people move by themselves (people_moves.py). Prints one line of JSON, a list for
// each person: [[name, x, y, confidence]...], shares of the picture, origin top-left. With `all`, every joint by its own name
// and also the faces: {"people": [...], "faces": [{"box": [left, top, right, bottom], "eyes": [[[x, y]...], [[x, y]...]]}]}.
import Foundation
import Vision

let handler = VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1]), options: [:])
let request = VNDetectHumanBodyPoseRequest(), faces = VNDetectFaceLandmarksRequest(), all = CommandLine.arguments.count > 2 && CommandLine.arguments[2] == "all"
do { try handler.perform(all ? [request, faces] : [request]) } catch {
    FileHandle.standardError.write("\(error)\n".data(using: .utf8)!); exit(1)
}
if all {
    let wanted: [(VNHumanBodyPoseObservation.JointName, String)] = [(.nose, "nose"), (.leftEye, "eye"), (.rightEye, "eye"), (.leftEar, "ear"), (.rightEar, "ear"), (.neck, "neck"), (.root, "root"),
        (.leftShoulder, "leftShoulder"), (.rightShoulder, "rightShoulder"), (.leftElbow, "leftElbow"), (.rightElbow, "rightElbow"), (.leftWrist, "leftWrist"), (.rightWrist, "rightWrist"),
        (.leftHip, "leftHip"), (.rightHip, "rightHip"), (.leftKnee, "leftKnee"), (.rightKnee, "rightKnee"), (.leftAnkle, "leftAnkle"), (.rightAnkle, "rightAnkle")]
    let people: [[[Any]]] = (request.results ?? []).map { person in
        wanted.compactMap { joint, name in
            guard let point = try? person.recognizedPoint(joint), point.confidence > 0.15 else { return nil }
            return [name, Double(point.location.x), Double(1 - point.location.y), Double(point.confidence)]
        }
    }
    let seen: [[String: Any]] = (faces.results ?? []).map { face in
        let box = face.boundingBox
        let place = { (region: VNFaceLandmarkRegion2D?) -> [[Double]] in
            (region?.normalizedPoints ?? []).map { [Double(box.minX + $0.x * box.width), Double(1 - (box.minY + $0.y * box.height))] }
        }
        return ["box": [Double(box.minX), Double(1 - box.maxY), Double(box.maxX), Double(1 - box.minY)], "eyes": [place(face.landmarks?.leftEye), place(face.landmarks?.rightEye)].filter { !$0.isEmpty }]
    }
    print(String(data: try! JSONSerialization.data(withJSONObject: ["people": people, "faces": seen] as [String: Any]), encoding: .utf8)!)
    exit(0)
}
let names: [(VNHumanBodyPoseObservation.JointName, String)] = [(.neck, "body"), (.root, "body"), (.leftShoulder, "body"), (.rightShoulder, "body"),
    (.leftElbow, "left"), (.leftWrist, "left"), (.rightElbow, "right"), (.rightWrist, "right"),
    (.leftKnee, "knee"), (.rightKnee, "knee"), (.leftAnkle, "ankle"), (.rightAnkle, "ankle")]
let found: [[[Any]]] = (request.results ?? []).map { person in
    names.compactMap { joint, name in
        guard let point = try? person.recognizedPoint(joint), point.confidence > 0.3 else { return nil }
        return [name, Double(point.location.x), Double(1 - point.location.y), Double(point.confidence)]
    }
}
print(String(data: try! JSONSerialization.data(withJSONObject: found), encoding: .utf8)!)
