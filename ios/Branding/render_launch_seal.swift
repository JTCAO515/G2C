// Run from the repository root: swift ios/Branding/render_launch_seal.swift
import AppKit
import CoreGraphics
import CoreText
import ImageIO
import UniformTypeIdentifiers

let directory = URL(fileURLWithPath: "ios/Branding/LaunchAssets.xcassets/LaunchSeal.imageset", isDirectory: true)
let size = 76
let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!

func color(_ rgb: UInt32) -> CGColor {
    let channels = [16, 8, 0].map { CGFloat((rgb >> $0) & 255) / 255 }
    return CGColor(colorSpace: colorSpace, components: channels + [1])!
}

for (appearance, ink, paper, highlight) in [
    ("light", UInt32(0xC8281C), UInt32(0xFFFFFF), UInt32(0xC0352B)),
    ("dark", UInt32(0xF06A55), UInt32(0x16130F), UInt32(0xE86655))
] {
    for scale in [2, 3] {
        let pixels = size * scale
        let context = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8,
                                bytesPerRow: 0, space: colorSpace,
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.scaleBy(x: CGFloat(scale), y: CGFloat(scale))
        let middle = CGFloat(size) / 2
        context.translateBy(x: middle, y: middle)
        context.rotate(by: 5 * .pi / 180) // Core Graphics draws with the origin at the bottom.
        context.translateBy(x: -middle, y: -middle)
        let stamp = CGRect(x: 3, y: 3, width: 70, height: 70)
        context.addPath(CGPath(roundedRect: stamp, cornerWidth: 12, cornerHeight: 12, transform: nil))
        context.clip()
        context.setFillColor(color(ink))
        context.fill(stamp)
        // Fixed seed, matching the 64×64 stipple used for the in-app stamp.
        var seed: UInt64 = 1321
        for y in 0..<64 {
            for x in 0..<64 {
                seed = seed &* 6364136223846793005 &+ 1
                context.setFillColor(color(paper).copy(alpha: CGFloat((seed >> 58) & 63) / 350)!)
                context.fill(CGRect(x: 3 + Double(x) * 70 / 64, y: 3 + Double(y) * 70 / 64,
                                    width: 70.0 / 64, height: 70.0 / 64))
            }
        }
        for x in [22.0, 54.0] {
            context.setFillColor(color(paper))
            context.fillEllipse(in: CGRect(x: x - 11, y: 33, width: 22, height: 22))
            context.setFillColor(color(highlight))
            context.fillEllipse(in: CGRect(x: x - 7, y: 45, width: 6, height: 6))
        }
        let label = NSAttributedString(string: "GO2CHINA", attributes: [
            .font: NSFont.systemFont(ofSize: 7, weight: .semibold),
            .kern: 1.2,
            .foregroundColor: NSColor(cgColor: color(paper))!
        ])
        let line = CTLineCreateWithAttributedString(label)
        context.textPosition = CGPoint(x: middle - CTLineGetTypographicBounds(line, nil, nil, nil) / 2, y: 18)
        CTLineDraw(line, context)
        let url = directory.appendingPathComponent("launch-seal-\(appearance)@\(scale)x.png")
        guard let image = context.makeImage(),
              let output = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil) else {
            fatalError("Could not render the launch asset at \(scale)x")
        }
        CGImageDestinationAddImage(output, image, nil)
        precondition(CGImageDestinationFinalize(output))
    }
}
