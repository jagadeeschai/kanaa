// Draws SVG icons as square transparent PNGs with AppKit (it reads SVG gradients and masks as the vendors made them).
// Each line on stdin is "<svg path>\t<png path>\t<pixels>"; each answer on stdout is "ok" or "fail".
import AppKit

while let line = readLine() {
    let parts = line.components(separatedBy: "\t")
    guard parts.count == 3, let side = Double(parts[2]), side >= 8, side <= 2048,
          let image = NSImage(contentsOf: URL(fileURLWithPath: parts[0])), image.size.width > 0, image.size.height > 0,
          let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(side), pixelsHigh: Int(side), bitsPerSample: 8,
                                     samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                                     bytesPerRow: 0, bitsPerPixel: 0) else {
        print("fail"); fflush(stdout); continue
    }
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSGraphicsContext.current?.imageInterpolation = .high
    let size = CGFloat(side), fit = min(size / image.size.width, size / image.size.height)
    let w = image.size.width * fit, h = image.size.height * fit
    image.draw(in: NSRect(x: (size - w) / 2, y: (size - h) / 2, width: w, height: h))
    NSGraphicsContext.restoreGraphicsState()
    if let data = rep.representation(using: .png, properties: [:]), (try? data.write(to: URL(fileURLWithPath: parts[1]))) != nil {
        print("ok")
    } else {
        print("fail")
    }
    fflush(stdout)
}
