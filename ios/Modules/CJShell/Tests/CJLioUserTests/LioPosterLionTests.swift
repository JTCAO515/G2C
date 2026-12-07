import Testing
@testable import CJLioUser

struct LioPosterLionTests {
    private let cities = ["beijing", "shanghai", "guangzhou"]

    /// Off, the illustrated poster takes the same cover as before #2341: the first one listed for the city.
    @Test func withTheSwitchOffTheCoverIsTheFirstListedAsOnMain() throws {
        for city in cities {
            let first = try #require(LioRedesignAssets.assets(city: city, kind: .cover).first)
            #expect(LioPosterLion.coverID(city: city, prefersTall: false) == first.id, "\(city)")
        }
        #expect(LioPosterLion.coverID(city: nil, prefersTall: false) == nil)
        #expect(LioPosterLion.coverID(city: "nowhere", prefersTall: false) == nil)
    }

    /// On, it takes the tall cover, which a 9:16 poster fills without cropping the picture to a strip.
    @Test func withTheSwitchOnTheCoverIsTheTallOne() throws {
        for city in cities {
            let id = try #require(LioPosterLion.coverID(city: city, prefersTall: true))
            let cover = try #require(LioRedesignAssets.asset(id: id))
            #expect(cover.kind == .cover && cover.city == city)
            #expect(cover.height > cover.width, "\(id)")
            #expect(id != LioPosterLion.coverID(city: city, prefersTall: false), "\(city)")
        }
        #expect(LioPosterLion.coverID(city: nil, prefersTall: true) == nil)
        #expect(LioPosterLion.coverID(city: "nowhere", prefersTall: true) == nil)
    }

    @Test func theSignatureLionIsTheBundledWalkingSticker() {
        #expect(LioRedesignAssets.asset(id: LioPosterLion.signatureID)?.kind == .sticker)
        #expect(LioPosterLion.signatureID == LioChatHomePose.walk.assetID)
    }
}
