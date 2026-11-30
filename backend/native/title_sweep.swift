// Apply the moving highlight to a premultiplied material face, before its glass/halo treatment.
import Foundation
import Metal

let source = """
#include <metal_stdlib>
using namespace metal;
kernel void sweep(device float4 *face [[buffer(0)]], constant float *p [[buffer(1)]],
                  uint i [[thread_position_in_grid]]) {
    uint width = uint(p[0]);
    float x = (float(i % width) + 0.5 + p[1]) / p[3];
    float y = (float(i / width) + 0.5 + p[2]) / p[4];
    float d = (x + (y - 0.5) * 0.35 - p[5]) / 0.045;
    float4 c = face[i];
    face[i] = float4(min(float3(c.a), c.rgb + c.a * 0.8 * exp(-d*d)), c.a);
}
"""
guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue(),
      let function = try device.makeLibrary(source: source, options: nil).makeFunction(name: "sweep")
else { exit(1) }
let pipeline = try device.makeComputePipelineState(function: function)
let input = FileHandle.standardInput
func readExactly(_ length: Int) -> Data? {
    var data = Data()
    while data.count < length {
        let part = input.readData(ofLength: length - data.count)
        if part.isEmpty { return nil }
        data.append(part)
    }
    return data
}
while let header = readExactly(28) {
    let geometry = header.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) }
    let count = Int(geometry[0]) * Int(geometry[6])
    guard count > 0, let data = readExactly(count * 16),
          let buffer = data.withUnsafeBytes({ device.makeBuffer(bytes: $0.baseAddress!, length: data.count, options: .storageModeShared) }),
          let command = queue.makeCommandBuffer(), let encoder = command.makeComputeCommandEncoder() else { exit(2) }
    encoder.setComputePipelineState(pipeline)
    encoder.setBuffer(buffer, offset: 0, index: 0)
    geometry.withUnsafeBytes { encoder.setBytes($0.baseAddress!, length: $0.count, index: 1) }
    encoder.dispatchThreads(MTLSize(width: count, height: 1, depth: 1),
                            threadsPerThreadgroup: MTLSize(width: pipeline.threadExecutionWidth, height: 1, depth: 1))
    encoder.endEncoding()
    command.commit()
    command.waitUntilCompleted()
    guard command.status == .completed else { exit(3) }
    FileHandle.standardOutput.write(Data(bytesNoCopy: buffer.contents(), count: data.count, deallocator: .none))
    withExtendedLifetime(buffer) {}
}
