import Foundation
import XCTest
@testable import CJLioUser

@MainActor
final class LioProfileSetupTests: XCTestCase {
    private let owner = LioProfileSetupClient.Owner(environment: UUID(), account: UUID())
    private var sent: [URLRequest] = []
    private var replies: [(Int, String)] = []
    private var current = true

    private func client(owner: LioProfileSetupClient.Owner? = nil) -> LioProfileSetupClient {
        LioProfileSetupClient(baseURL: URL(string: "https://example.test")!, owner: owner ?? self.owner,
                              isCurrent: { [unowned self] in current }, bearer: { "token" }) { [unowned self] request in
            sent.append(request)
            guard !replies.isEmpty else { throw URLError(.notConnectedToInternet) }
            let (status, body) = replies.removeFirst()
            return (Data(body.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
        }
    }

    private func profile(name: String? = nil, born: String? = nil) -> (Int, String) {
        let quoted: (String?) -> String = { $0.map { "\"\($0)\"" } ?? "null" }
        return (200, """
        {"version":"ME-PROFILE.1","preferred_name":\(quoted(name)),"birth_year_month":\(quoted(born)),"help_with":[],\
        "needs":[],"needs_other":null,"updated_at":null,"min_age":18}
        """)
    }

    private func body(_ index: Int) throws -> [String: Any] {
        try XCTUnwrap(JSONSerialization.jsonObject(with: XCTUnwrap(sent[index].httpBody)) as? [String: Any])
    }

    func testTheSwitchIsOffUnlessTheBuildSaysYes() {
        XCTAssertFalse(LioProfileSetupFeature.enabled(infoValue: nil))
        XCTAssertFalse(LioProfileSetupFeature.enabled(infoValue: "NO"))
        XCTAssertFalse(LioProfileSetupFeature.enabled(infoValue: "$(G2C_ONBOARDING_PROFILE_ENABLED)"))
        XCTAssertTrue(LioProfileSetupFeature.enabled(infoValue: "YES"))
    }

    func testWithoutAClientNothingIsShownOrSent() async {
        let model = LioProfileSetupModel()
        await model.check(with: nil)
        XCTAssertNil(model.step)
        XCTAssertTrue(sent.isEmpty)
    }

    func testACompleteProfileGoesStraightToTheAppAndIsAskedOnce() async {
        replies = [profile(name: "Anna", born: "1994-07")]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        XCTAssertNil(model.step)
        await model.check(with: client())
        XCTAssertEqual(sent.count, 1)
    }

    func testAMissingNameOrBirthMonthShowsTheStepsWithWhatIsAlreadyThere() async {
        for reply in [profile(), profile(name: "Anna"), profile(born: "1994-07")] {
            replies = [reply]
            let model = LioProfileSetupModel()
            await model.check(with: client())
            XCTAssertEqual(model.step, .name)
        }
        replies = [profile(born: "1994-07")]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        XCTAssertEqual(model.year, 1994)
        XCTAssertEqual(model.month, 7)
    }

    func testAServerWithTheFeatureOffShowsNothing() async {
        replies = [(404, "{}")]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        await model.check(with: client())
        XCTAssertNil(model.step)
        XCTAssertEqual(sent.count, 1)
    }

    func testAReadThatFailsShowsNothingAndIsTriedAgain() async {
        let model = LioProfileSetupModel()
        await model.check(with: client())
        XCTAssertNil(model.step)
        replies = [profile()]
        await model.check(with: client())
        XCTAssertEqual(model.step, .name)
        XCTAssertEqual(sent.count, 2)
    }

    func testAnUnreadableReplyShowsNothing() async {
        replies = [(200, "{\"version\":\"ME-PROFILE.2\"}")]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        XCTAssertNil(model.step)
    }

    func testNameThenBirthMonthSavesBothInOneRequest() async throws {
        replies = [profile(), profile(name: "Anna", born: "1994-07")]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        XCTAssertFalse(model.canContinue)
        model.name = "  Anna "
        await model.advance()
        XCTAssertEqual(model.step, .birth)
        XCTAssertEqual(sent.count, 1)
        XCTAssertFalse(model.canContinue)
        model.year = 1994
        model.month = 7
        await model.advance()
        XCTAssertEqual(model.step, .help)
        XCTAssertEqual(sent[1].httpMethod, "PUT")
        XCTAssertEqual(sent[1].url?.path, "/v4/me/profile")
        XCTAssertEqual(sent[1].value(forHTTPHeaderField: "Authorization"), "Bearer token")
        XCTAssertEqual(sent[1].value(forHTTPHeaderField: "Content-Type"), "application/octet-stream")
        XCTAssertEqual(try body(1) as NSDictionary,
                       ["version": "ME-PROFILE.1", "preferred_name": "Anna", "birth_year_month": "1994-07"])
    }

    func testTheNameIsOneToThirtyCharacters() async {
        replies = [profile()]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        model.name = "   "
        XCTAssertFalse(model.canContinue)
        model.name = String(repeating: "名", count: 31)
        XCTAssertFalse(model.canContinue)
        model.name = String(repeating: "名", count: 30)
        XCTAssertTrue(model.canContinue)
    }

    private func atBirth() async -> LioProfileSetupModel {
        replies.insert(profile(), at: 0)
        let model = LioProfileSetupModel()
        await model.check(with: client())
        model.name = "Anna"
        await model.advance()
        model.year = 2015
        model.month = 1
        return model
    }

    func testUnderTheMinimumAgeStaysOnTheStepAndCannotBeSkipped() async {
        replies = [(422, "{\"failure\":\"under_min_age\",\"min_age\":18}")]
        let model = await atBirth()
        await model.advance()
        XCTAssertEqual(model.step, .birth)
        XCTAssertEqual(model.problem, .underMinAge(18))
        model.later()
        XCTAssertEqual(model.step, .birth)
    }

    func testTheRequiredStepCanBePutOffOnlyAfterTheServerCouldNotBeReached() async {
        let model = await atBirth()
        model.later()
        XCTAssertEqual(model.step, .birth)
        await model.advance()
        XCTAssertEqual(model.problem, .unavailable)
        model.later()
        XCTAssertNil(model.step)
    }

    func testARefusedRequestIsNotSkippable() async {
        replies = [(400, "{\"failure\":\"invalid\"}")]
        let model = await atBirth()
        await model.advance()
        XCTAssertEqual(model.problem, .invalid)
        model.later()
        XCTAssertEqual(model.step, .birth)
    }

    func testTheNameStepCannotBeSkipped() async {
        replies = [profile()]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        model.later()
        XCTAssertEqual(model.step, .name)
    }

    private func atHelp() async -> LioProfileSetupModel {
        replies = [profile(name: "Anna", born: "1994-07")]
        let model = await atBirth()
        await model.advance()
        XCTAssertEqual(model.step, .help)
        return model
    }

    func testMaybeLaterSendsNothing() async {
        let model = await atHelp()
        model.needs = [.halal]
        model.later()
        XCTAssertNil(model.step)
        XCTAssertEqual(sent.count, 2)
        XCTAssertTrue(model.needs.isEmpty)
    }

    func testTickedNeedsGoWithTheConsentTextVersion() async throws {
        let model = await atHelp()
        replies = [profile(name: "Anna", born: "1994-07")]
        model.help = [.food, .planTrip]
        model.needs = [.other, .halal]
        model.other = " Ground floor "
        await model.advance()
        XCTAssertNil(model.step)
        XCTAssertEqual(try body(2) as NSDictionary,
                       ["version": "ME-PROFILE.1", "help_with": ["plan_trip", "food"], "needs": ["halal", "other"],
                        "needs_other": "Ground floor", "consent_text_version": "me-profile-text.1"])
    }

    func testHelpTopicsAloneSendNoNeedsAndNoConsent() async throws {
        let model = await atHelp()
        replies = [profile(name: "Anna", born: "1994-07")]
        model.help = [.translate]
        model.other = "typed, then unticked"
        await model.advance()
        XCTAssertEqual(try body(2) as NSDictionary, ["version": "ME-PROFILE.1", "help_with": ["translate"]])
    }

    func testAFailedOptionalSaveKeepsTheStepUp() async {
        let model = await atHelp()
        model.needs = [.allergy]
        await model.advance()
        XCTAssertEqual(model.step, .help)
        XCTAssertEqual(model.problem, .unavailable)
    }

    func testTheOtherLineIsCappedAtSixty() {
        let model = LioProfileSetupModel()
        model.other = String(repeating: "x", count: 80)
        XCTAssertEqual(model.other.count, 60)
    }

    func testAnotherAccountStartsClean() async {
        let model = await atHelp()
        model.needs = [.halal]
        replies = [profile()]
        await model.check(with: client(owner: .init(environment: UUID(), account: UUID())))
        XCTAssertEqual(model.step, .name)
        XCTAssertEqual(model.name, "")
        XCTAssertTrue(model.needs.isEmpty)
    }

    func testAnAnswerAfterTheSessionEndedIsDropped() async {
        current = true
        let model = LioProfileSetupModel()
        let stale = LioProfileSetupClient(baseURL: URL(string: "https://example.test")!, owner: owner,
                                          isCurrent: { [unowned self] in current }, bearer: { "token" }) { [unowned self] request in
            current = false
            let (status, body) = profile()
            return (Data(body.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
        }
        await model.check(with: stale)
        XCTAssertNil(model.step)
    }
}
