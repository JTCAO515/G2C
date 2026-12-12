import Foundation
import Testing
@testable import CJLioUser

struct LioArrivalHotelTests {
    private func stay(_ address: String?, source: LioStayHotel.Source = .manual,
                      name: String = "示例酒店") -> LioStayHotel {
        let place = LioTaxiPlace(nameZH: name, nameEN: "Example Hotel", addressZH: address,
                                 addressEN: "8 Example Road",
                                 coordinate: .init(latitude: 40, longitude: 116, referenceSystem: .gcj02))
        return LioStayHotel(place: place, roomNumber: "908", phone: "12345", source: source)
    }

    @Test func confirmedStaysUseOnlyTheirChineseAddress() {
        for source in [LioStayHotel.Source.manual, .hotelSearch, .trip] {
            let card = LioArrivalHotel(myHotel: stay(" 北京市东城区示例路8号\n", source: source))
            #expect(card.shortcutAddress == "北京市东城区示例路8号")
            #expect(card.nameZH == "示例酒店")
            #expect(card.nameEN == "Example Hotel")
        }
    }

    @Test func insufficientAddressesDoNotEnableTheSign() {
        let suggestion = LioArrivalHotel(nameZH: "示例酒店", nameEN: nil, addressZH: "示例路8号", source: .trip)
        #expect(suggestion.shortcutAddress == nil)
        for address in [nil, "  ", "8 Example Road", "地址待确认", "不知道", "示例路门牌号未知", "示例酒店", "北京市东城区"] {
            #expect(LioArrivalHotel(myHotel: stay(address)).shortcutAddress == nil)
        }
        #expect(LioArrivalHotel(myHotel: stay("示例路8号", name: " ")).shortcutAddress == nil)
    }

    @MainActor @Test func savedSearchResultsNeedMoreThanAnAdministrativeNameOrAddressHint() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioReturnHotelStore(directory: directory, isCurrent: { true })
        let insufficient = ["江苏省镇江市", "江西省景德镇市", "北京市东城区东华门街道", "暂无门牌号",
                            "东城区王府井东街", "王府井东街暂无门牌号", "东华门街道8号", "江苏省镇江市8号"]
        let complete = ["东城区王府井东街8号", "江苏省镇江市中山路18号", "江西省景德镇市珠山路８号",
                        "北京市东城区东华门街道王府井东街甲八号"]
        for address in insufficient + complete {
            let data = Data("""
            {"version":"TAXI.1","items":[{"name_zh":"示例连锁酒店","address_zh":"\(address)",
              "lat":40,"lng":116,"coordinate_system":"GCJ-02"}]}
            """.utf8)
            let place = try #require(try LioTaxiWire.readPlaces(data).first)
            try store.save(LioStayHotel(place: place, roomNumber: nil, source: .manual))
            let saved = try #require(try store.load())
            #expect(LioArrivalHotel(myHotel: saved).shortcutAddress == (complete.contains(address) ? address : nil))
        }
    }

    @MainActor @Test func aRevokedAccountCannotSupplyTheArrivalHotel() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioReturnHotelStore(directory: directory, isCurrent: { true })
        try store.save(stay("示例路8号"))
        let revoked = LioReturnHotelStore(directory: directory, isCurrent: { false })
        #expect(throws: CancellationError.self) { try revoked.load().map(LioArrivalHotel.init(myHotel:)) }
    }
}
