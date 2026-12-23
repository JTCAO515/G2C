import CoreGraphics
import Foundation
import ImageIO

enum LioAsyncImageDecode {
    /// Reads display-oriented pixel dimensions from image metadata without decoding bitmap pixels.
    static func pixelSize(of data: Data) -> CGSize? {
        guard !data.isEmpty,
              let source = CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary),
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let width = properties[kCGImagePropertyPixelWidth] as? CGFloat,
              let height = properties[kCGImagePropertyPixelHeight] as? CGFloat,
              width > 0, height > 0 else {
            return nil
        }
        let orientation = properties[kCGImagePropertyOrientation] as? Int ?? 1
        return (5...8).contains(orientation)
            ? CGSize(width: height, height: width)
            : CGSize(width: width, height: height)
    }
}

#if os(iOS)
import SwiftUI
import UIKit

extension LioAsyncImageDecode {
    /// Decodes and downsamples image bytes off the main actor to avoid blocking SwiftUI `body`.
    static func decode(_ data: Data, maxPixelSize: Int = 2048) async -> UIImage? {
        guard !data.isEmpty else { return nil }
        return await Task.detached(priority: .userInitiated) {
            decodeSync(data, maxPixelSize: maxPixelSize)
        }.value
    }

    static func decodeSync(_ data: Data, maxPixelSize: Int = 2048) -> UIImage? {
        guard !data.isEmpty,
              let source = CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary) else {
            return nil
        }
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: max(1, maxPixelSize),
        ]
        guard let cgImage = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else {
            return nil
        }
        return UIImage(cgImage: cgImage)
    }
}

struct LioTranslatedPhotoView: View {
    private enum Display: Hashable {
        case translated, original, lines
    }

    let language: LioLanguage
    let photo: LioTranslatedPhoto
    let lines: [LioImageTranslationLine]
    @State private var display = Display.translated
    @State private var translatedImage: UIImage?
    @State private var originalImage: UIImage?
    @State private var translatedFailed = false
    @State private var originalFailed = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack(spacing: 6) {
                    selector(.translated, language.text("Translated", "译图"))
                    selector(.original, language.text("Original", "照片"))
                    selector(.lines, language.text("Line by line", "逐行对照"))
                }
                .accessibilityIdentifier("lio.translation.photo-layout.display")

                switch display {
                case .translated:
                    picture(translatedImage, failed: translatedFailed, label: language.text("Translated photo", "带译文的照片"))
                case .original:
                    picture(originalImage, failed: originalFailed, label: language.text("Original photo", "未翻译的照片"))
                case .lines:
                    ForEach(lines) { line in
                        VStack(alignment: .leading, spacing: 5) {
                            Text(line.original)
                            Text(line.translated).font(.body.weight(.semibold))
                        }
                        .padding(12)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        .accessibilityElement(children: .combine)
                    }
                }
            }
            .padding(18)
        }
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
        .navigationTitle(language.text("Photo Translation", "图片翻译"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: photo.translated) {
            translatedFailed = false
            translatedImage = nil
            let decoded = await LioAsyncImageDecode.decode(photo.translated)
            guard !Task.isCancelled else { return }
            translatedImage = decoded
            translatedFailed = (decoded == nil)
        }
        .task(id: photo.original) {
            originalFailed = false
            originalImage = nil
            let decoded = await LioAsyncImageDecode.decode(photo.original)
            guard !Task.isCancelled else { return }
            originalImage = decoded
            originalFailed = (decoded == nil)
        }
    }

    private func selector(_ choice: Display, _ title: String) -> some View {
        Button { display = choice } label: {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(display == choice ? LioTheme.surfaceSunken : LioTheme.surface,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(display == choice ? .isSelected : [])
    }

    private func picture(_ image: UIImage?, failed: Bool, label: String) -> some View {
        Group {
            if let image {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFit()
                    .accessibilityLabel(label)
                    .accessibilityIdentifier("lio.translation.photo-layout.image")
            } else if failed {
                Text(language.text("This image couldn’t be displayed.", "无法显示这张图片。"))
            } else {
                ProgressView()
                    .frame(maxWidth: .infinity, minHeight: 120)
            }
        }
    }
}

struct LioPositionedTranslationView: View {
    let language: LioLanguage
    let translation: LioPositionedTranslation
    let showsTranslation: Bool
    @State private var decodedImage: UIImage?

    var body: some View {
        Group {
            if let image = decodedImage {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFit()
                    .accessibilityHidden(showsTranslation)
                    .overlay {
                        if showsTranslation {
                            annotationLayer
                        }
                    }
                    .accessibilityElement(children: .contain)
                    .accessibilityLabel(showsTranslation ? language.text("Translated photo", "带译文的照片")
                                        : language.text("Original photo", "未翻译的照片"))
                    .accessibilityIdentifier(showsTranslation ? "lio.translation.photo-layout.positioned"
                                             : "lio.translation.photo-layout.original")
            }
        }
        .task(id: translation.image) {
            decodedImage = nil
            let decoded = await LioAsyncImageDecode.decode(translation.image)
            guard !Task.isCancelled else { return }
            decodedImage = decoded
        }
    }

    private var annotationLayer: some View {
        GeometryReader { proxy in
            let xScale = proxy.size.width / translation.size.width
            let yScale = proxy.size.height / translation.size.height
            ForEach(translation.items.indices, id: \.self) { index in
                let item = translation.items[index]
                let width = item.bounds.width * xScale
                let height = item.bounds.height * yScale
                Text(item.text)
                    .font(.caption.weight(.semibold))
                    .multilineTextAlignment(.center)
                    .minimumScaleFactor(0.15)
                    .lineLimit(1)
                    .frame(width: width, height: height)
                    .foregroundStyle(LioTheme.ink)
                    .background(LioTheme.surface)
                    .mask {
                        Path { path in
                            path.addLines(item.points.map {
                                CGPoint(x: ($0.x - item.bounds.minX) * xScale,
                                        y: ($0.y - item.bounds.minY) * yScale)
                            })
                            path.closeSubpath()
                        }
                        .fill(.white)
                    }
                    .position(x: item.bounds.midX * xScale, y: item.bounds.midY * yScale)
            }
        }
    }
}

#if DEBUG
extension LioTranslatedPhoto {
    @MainActor static func fixture() -> LioTranslatedPhoto? {
        func sample(_ first: String, _ second: String) -> Data? {
            let format = UIGraphicsImageRendererFormat()
            format.scale = 1
            let renderer = UIGraphicsImageRenderer(size: CGSize(width: 680, height: 360), format: format)
            return renderer.image { context in
                UIColor(red: 0.94, green: 0.89, blue: 0.8, alpha: 1).setFill()
                context.fill(CGRect(x: 0, y: 0, width: 680, height: 360))
                let style: [NSAttributedString.Key: Any] = [
                    .font: UIFont.systemFont(ofSize: 60, weight: .semibold),
                    .foregroundColor: UIColor(red: 0.22, green: 0.1, blue: 0.08, alpha: 1),
                ]
                (first as NSString).draw(at: CGPoint(x: 50, y: 70), withAttributes: style)
                (second as NSString).draw(at: CGPoint(x: 50, y: 198), withAttributes: style)
            }.jpegData(compressionQuality: 0.8)
        }

        guard let original = sample("茶", "咖啡"), let translated = sample("Tea", "Coffee") else { return nil }
        return LioTranslatedPhoto(original: original, translated: translated)
    }
}
#endif
#if DEBUG
#Preview {
    NavigationStack {
        if let photo = LioTranslatedPhoto.fixture(),
           let lines = try? LioImageTranslationLine.pair(["茶", "咖啡"], with: ["Tea", "Coffee"]) {
            LioTranslatedPhotoView(language: .english, photo: photo, lines: lines)
        }
    }
}
#endif
#endif
