import CJStrictJSON
import CryptoKit
import Foundation
import ImageIO

/// Only the signed, environment-bound internal g2c.content.1 vocabulary is understood by this build.
struct LioContentManifest: Sendable {
    static let limit = 65_536
    let revision, issuedAt, expiresAt, rollout: Int
    let payloadDigest: String
    let target: LioContentTarget
    let tile: Tile?
    let hotels: [String: Intro]
    let order: [String]

    func nextExpiry(after time: Int) -> Int? {
        guard expiresAt > time else { return nil }
        return hotels.values.reduce(expiresAt) { earliest, hotel in
            hotel.validUntil > time ? min(earliest, hotel.validUntil) : earliest
        }
    }

    struct Intro: Sendable {
        let zh, en, source: String
        let verifiedAt, validUntil: Int

        func text(_ language: LioLanguage) -> String { language.text(en, zh) }
    }

    struct Tile: Sendable {
        let digest: String
        let bytes: Int

        func decode(_ data: Data) throws -> CGImage {
            guard data.count == bytes, LioContentManifest.digest(data) == digest,
                  data.starts(with: [137, 80, 78, 71, 13, 10, 26, 10]),
                  data.suffix(12).elementsEqual([0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96, 130]),
                  Self.allowedChunks(data), LioTranslatedPhoto.pixelSize(data) != nil,
                  let source = CGImageSourceCreateWithData(data as CFData, nil),
                  let image = CGImageSourceCreateImageAtIndex(source, 0, [kCGImageSourceShouldCacheImmediately: true] as CFDictionary),
                  CGImageSourceGetStatusAtIndex(source, 0) == .statusComplete else { throw Failure.image }
            return image
        }

        // Match the publisher's closed PNG subset. No animation, text chunks or trailing files.
        private static func allowedChunks(_ data: Data) -> Bool {
            var offset = 8
            while offset + 12 <= data.count {
                let chunk = data.dropFirst(offset)
                let length = chunk.prefix(4).reduce(0) { $0 * 256 + Int($1) }
                let name = String(decoding: chunk.dropFirst(4).prefix(4), as: UTF8.self)
                offset += 12 + length
                switch name {
                case "IEND": return length == 0 && offset == data.count
                case "IHDR", "PLTE", "IDAT", "tRNS", "gAMA", "sRGB", "pHYs", "cHRM": continue
                default: return false
                }
            }
            return false
        }
    }

    typealias Failure = LioAppContent.Failure

    static func digest(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    private enum Policy: StrictJSONPolicy {
        static let failure = LioAppContent.Failure.manifest
        static let maximumDepth = 5
        static let requiresObjectRoot = true
    }

    private static func document(_ data: Data, fields: Set<String>) throws -> [String: StrictJSONValue] {
        var reader = StrictJSONReader<Policy>(bytes: Array(data))
        guard case let .object(object) = try reader.document(), Set(object.keys) == fields else { throw Failure.manifest }
        return object
    }

    private static func base64(_ value: StrictJSONValue?) throws -> Data {
        guard case let .string(encoded) = value, let data = Data(base64Encoded: encoded),
              data.base64EncodedString() == encoded else { throw Failure.manifest }
        return data
    }

    private static func integer(_ value: StrictJSONValue?, in bounds: ClosedRange<Int> = 1...Int.max) throws -> Int {
        guard case let .number(token) = value, let number = Int(token), bounds.contains(number) else { throw Failure.manifest }
        return number
    }

    private static func plainText(_ value: StrictJSONValue?) throws -> String {
        guard case let .string(text) = value, (1...280).contains(text.unicodeScalars.count),
              !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              text.rangeOfCharacter(from: .controlCharacters.union(.newlines)) == nil,
              text.precomposedStringWithCompatibilityMapping.range(
                of: #"(?i)[<>]|//|www\.|(?:https?|data|javascript|mailto|file|tel|ftp|vbscript):|(?:[a-z0-9-]+\.)+[a-z]{2,}\b"#,
                options: .regularExpression) == nil else { throw Failure.manifest }
        return text
    }

    private enum EnvelopeKey: String, CaseIterable { case payload, signature }

    init(envelope: Data, key: Curve25519.Signing.PublicKey, build: Int, city: String) throws {
        guard envelope.count <= Self.limit else { throw Failure.manifest }
        let outer = try Self.document(envelope, fields: Set(EnvelopeKey.allCases.map(\.rawValue)))
        let payload = try Self.base64(outer[EnvelopeKey.payload.rawValue])
        let signature = try Self.base64(outer[EnvelopeKey.signature.rawValue])
        guard signature.count == 64, key.isValidSignature(signature, for: payload) else { throw Failure.signature }
        payloadDigest = Self.digest(payload)
        let fields = try Self.document(payload, fields: [
            "schema", "environment", "channel", "min_build", "max_build", "city", "capabilities",
            "revision", "issued_at", "expires_at", "rollout_bps", "metro_tile", "hotels", "stay_order"
        ])
        guard case .string("g2c.content.1") = fields["schema"], case .string(let environment) = fields["environment"],
              let target = LioContentTarget(rawValue: environment),
              case .string("internal") = fields["channel"], case .string(city) = fields["city"],
              try Self.integer(fields["min_build"]) == build,
              try Self.integer(fields["max_build"]) == build,
              case let .array(capabilities) = fields["capabilities"],
              try capabilities.map(Self.code) == ["metro_tile", "hotel_intro", "stay_order"] else { throw Failure.target }
        self.target = target
        revision = try Self.integer(fields["revision"], in: 1...2_147_483_647)
        issuedAt = try Self.integer(fields["issued_at"])
        expiresAt = try Self.integer(fields["expires_at"])
        guard expiresAt > issuedAt, expiresAt - issuedAt <= 30 * 86400 else { throw Failure.manifest }
        rollout = try Self.integer(fields["rollout_bps"], in: 1...10_000)
        switch fields["metro_tile"] {
        case .null: tile = nil
        case .object(let item):
            guard Set(item.keys) == ["sha256", "bytes"], case let .string(hash) = item["sha256"],
                  hash.utf8.count == 64, hash.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) })
            else { throw Failure.manifest }
            tile = Tile(digest: hash, bytes: try Self.integer(item["bytes"], in: 1...2_097_152))
        default: throw Failure.manifest
        }
        let ids = Set(LioPlaceCatalog.current.hotels.filter { !$0.isDevelopment && $0.place.city == city }.map(\.id))
        guard case let .array(rows) = fields["hotels"], case let .array(list) = fields["stay_order"] else {
            throw Failure.manifest
        }
        order = try list.map(Self.code)
        guard order.isEmpty || (order.count == ids.count && Set(order) == ids) else { throw Failure.manifest }
        var changes: [String: Intro] = [:]
        for row in rows {
            guard case let .object(item) = row,
                  Set(item.keys) == ["id", "intro_short_zh", "intro_short_en", "source", "verified_at", "valid_until"],
                  case let .string(id) = item["id"], ids.contains(id), changes[id] == nil,
                  case let .string(source) = item["source"], source.wholeMatch(of: /[a-z0-9_-]{1,64}/) != nil
            else { throw Failure.manifest }
            let verified = try Self.integer(item["verified_at"])
            let until = try Self.integer(item["valid_until"])
            guard verified <= issuedAt, issuedAt < until, until <= expiresAt else { throw Failure.manifest }
            changes[id] = Intro(zh: try Self.plainText(item["intro_short_zh"]), en: try Self.plainText(item["intro_short_en"]),
                                source: source, verifiedAt: verified, validUntil: until)
        }
        hotels = changes
    }

    private static func code(_ value: StrictJSONValue) throws -> String {
        guard case let .string(code) = value else { throw Failure.manifest }
        return code
    }
}
