import SwiftUI

/// A perforated 320 × 208 postage stamp. Decoration only: no face value, nothing that looks official.
struct LioPostcardStampFrame: View {
    let art: CGImage
    let title: String
    let subtitle: String

    static let size = CGSize(width: 320, height: 208)
    private static let ink = Color(red: 0.05, green: 0.255, blue: 0.28)
    private static let coral = Color(red: 0.79, green: 0.23, blue: 0.105)

    var body: some View {
        VStack(spacing: 0) {
            Image(decorative: art, scale: 1)
                .resizable()
                .scaledToFill()
                .frame(width: 288, height: 144)
                .clipped()
                .overlay(Rectangle().stroke(Self.ink, lineWidth: 2))
            HStack {
                Text(verbatim: title.uppercased()).font(.system(size: 22, weight: .bold))
                    .foregroundStyle(Self.ink).lineLimit(1).minimumScaleFactor(0.6)
                Spacer(minLength: 8)
                Text(verbatim: subtitle).font(.system(size: 22, weight: .bold))
                    .foregroundStyle(Self.coral).lineLimit(1).minimumScaleFactor(0.6)
            }
            .frame(width: 288, height: 40)
        }
        .frame(width: Self.size.width, height: Self.size.height)
        .background(LioStampPaper(step: 16))
    }

}

struct LioStampPaper: View {
    let step: CGFloat

    var body: some View {
        Canvas { context, size in
            context.fill(Path(CGRect(origin: .zero, size: size)), with: .color(.white))
            context.blendMode = .clear
            let r = step * 4.5 / 16
            var x = step / 2
            while x < size.width {
                for y in [CGFloat(0), size.height] {
                    context.fill(Path(ellipseIn: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r)), with: .color(.black))
                }
                x += step
            }
            var y = step / 2
            while y < size.height {
                for x in [CGFloat(0), size.width] {
                    context.fill(Path(ellipseIn: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r)), with: .color(.black))
                }
                y += step
            }
        }
    }
}

#if os(iOS)
import UIKit

/// Makes each stamp once, on first use. Lio is its mascot picture; a city is its Metro picture in the frame.
@MainActor final class PostcardStampArt {
    private var cache = [PostcardStamp: CGImage]()

    func image(for stamp: PostcardStamp) -> CGImage? {
        let key = stamp
        if let hit = cache[key] { return hit }
        let made: CGImage?
        if stamp == .lio {
            made = UIImage(named: "Postcard-lio", in: .module, compatibleWith: nil)?.cgImage
        } else if let tile = LioMetroTile.image(for: stamp.id) {
            made = LioShareRenderer.render(
                LioPostcardStampFrame(art: tile, title: stamp.name(.english), subtitle: stamp.label(.english)),
                pixels: LioPostcardStampFrame.size, colorScheme: .light)
        } else {
            made = nil
        }
        if let made { cache[key] = made }
        return made
    }
}
#endif
