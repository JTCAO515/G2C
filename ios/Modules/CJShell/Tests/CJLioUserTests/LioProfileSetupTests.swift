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

    /// A reopened app is a new model. A signed-in traveler is asked again only while a required field is missing.
    func testReopeningTheAppAsksASignedInTravelerOnlyWhileARequiredFieldIsMissing() async {
        for (reply, asked) in [(profile(name: "Anna", born: "1994-07"), false), (profile(name: "Anna"), true),
                               (profile(born: "1994-07"), true), (profile(), true)] {
            replies = [reply]
            let reopened = LioProfileSetupModel()
            await reopened.check(with: client())
            XCTAssertEqual(reopened.isPresenting, asked, reply.1)
        }
    }

    /// With the server's switch off the route is 404 for everyone, whatever their profile would have said.
    func testWithTheServersSwitchOffNobodyIsAsked() async {
        for owner in [owner, .init(environment: UUID(), account: UUID())] {
            replies = [(404, "")]
            let reopened = LioProfileSetupModel()
            await reopened.check(with: client(owner: owner))
            XCTAssertFalse(reopened.isPresenting)
        }
    }

    func testWhatIsAlreadyStoredStartsTicked() async {
        replies = [(200, """
        {"version":"ME-PROFILE.1","preferred_name":"Anna","birth_year_month":null,"help_with":["food"],\
        "needs":[{"code":"allergy"},{"code":"other"}],"needs_other":"Peanuts","updated_at":null,"min_age":18}
        """)]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        XCTAssertEqual(model.help, [.food])
        XCTAssertEqual(model.needs, [.allergy, .other])
        XCTAssertEqual(model.other, "Peanuts")
    }

    private func atHelp(stored: String) async -> LioProfileSetupModel {
        replies = [(200, """
        {"version":"ME-PROFILE.1","preferred_name":"Anna","birth_year_month":null,\(stored),"updated_at":null,"min_age":18}
        """), profile(name: "Anna", born: "1994-07"), profile(name: "Anna", born: "1994-07")]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        await model.advance()
        model.year = 1994
        model.month = 7
        await model.advance()
        XCTAssertEqual(model.step, .help)
        return model
    }

    func testUntickingTheLastStoredNeedDeletesIt() async throws {
        let model = await atHelp(stored: #""help_with":[],"needs":[{"code":"halal"}],"needs_other":null"#)
        model.needs = []
        XCTAssertTrue(model.canContinue)
        await model.advance()
        XCTAssertNil(model.step)
        XCTAssertEqual(try body(2) as NSDictionary, ["version": "ME-PROFILE.1", "needs": [String]()])
    }

    func testUntickingOneStoredNeedSendsWhatRemains() async throws {
        let model = await atHelp(stored: #""help_with":["food"],"needs":[{"code":"halal"},{"code":"allergy"}],"needs_other":null"#)
        model.needs = [.allergy]
        await model.advance()
        XCTAssertEqual(try body(2) as NSDictionary,
                       ["version": "ME-PROFILE.1", "needs": ["allergy"], "consent_text_version": "me-profile-text.2"])
    }

    func testEmptyingTheStoredLineDeletesIt() async throws {
        let model = await atHelp(stored: #""help_with":[],"needs":[{"code":"other"}],"needs_other":"Peanuts""#)
        model.other = ""
        await model.advance()
        XCTAssertEqual(try body(2) as NSDictionary, ["version": "ME-PROFILE.1", "needs_other": NSNull()])
    }

    func testFinishingWithNothingChangedSendsNothing() async {
        let model = await atHelp(stored: #""help_with":["food"],"needs":[{"code":"other"}],"needs_other":"Peanuts""#)
        await model.advance()
        XCTAssertNil(model.step)
        XCTAssertEqual(sent.count, 2)
    }

    func testAStoredCodeThisBuildDoesNotKnowIsKept() async throws {
        let model = await atHelp(stored: #""help_with":[],"needs":[{"code":"halal"},{"code":"later_code"}],"needs_other":null"#)
        model.needs = []
        await model.advance()
        XCTAssertEqual(try body(2) as NSDictionary,
                       ["version": "ME-PROFILE.1", "needs": ["later_code"], "consent_text_version": "me-profile-text.2"])
    }

    /// The text a tick agrees to and its version move together; the server stores the version with each tick.
    func testTheConsentTextIsPinnedToItsVersion() {
        XCTAssertEqual(LioProfileSetupClient.needsConsentTextVersion, "me-profile-text.2")
        XCTAssertEqual(LioProfileSetupCopy.needsConsentChinese,
                       "勾选即同意 Lio 保存这些，你可以在「我的」里查看、修改和删除。这些内容可能涉及你的健康、信仰或同行人。不勾就不存。")
        XCTAssertEqual(LioProfileSetupCopy.needsConsentEnglish,
                       "Ticking one means you agree to Lio saving it. You can view, change and delete these in Me. They can reveal your health, your beliefs or who you travel with. Nothing unticked is saved.")
    }

    /// Lio does not read the profile, so the screen says so and sends urgent things to the chat.
    func testTheScreenSaysLioDoesNotUseTheseInItsAnswers() {
        XCTAssertEqual(LioProfileSetupCopy.notUsedInAnswersChinese,
                       "这些只保存在你的账号里，Lio 回答时不会用到。过敏、饮食禁忌等要紧的事，请在对话里直接告诉 Lio。")
        XCTAssertEqual(LioProfileSetupCopy.notUsedInAnswersEnglish,
                       "These are only saved in your account. Lio doesn’t use them when answering. For anything important, like allergies or foods you can’t eat, tell Lio directly in the chat.")
    }

    /// Privacy policy 1.7: the answers are stored and shown, so no step says they shape suggestions.
    func testNoStepSaysTheAnswersAreUsedForRecommendations() {
        for text in [LioProfileSetupCopy.birthReasonEnglish, LioProfileSetupCopy.birthReasonChinese,
                     LioProfileSetupCopy.needsConsentEnglish, LioProfileSetupCopy.needsConsentChinese] {
            for claim in ["suggestion", "recommend", "推荐", "建议更合适"] {
                XCTAssertFalse(text.localizedCaseInsensitiveContains(claim), text)
            }
        }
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
                        "needs_other": "Ground floor", "consent_text_version": "me-profile-text.2"])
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

    func testAServerTurnedOffHalfwayStoresNothingAndEndsTheSteps() async {
        let model = await atHelp()
        replies = [(404, "{}")]
        model.needs = [.halal, .allergy]
        await model.advance()
        XCTAssertNil(model.step)
        XCTAssertEqual(sent.count, 3)
        await model.check(with: client())
        await model.advance()
        XCTAssertEqual(sent.count, 3)
    }

    func testWithTheServerOffTickedNeedsAreNeverSent() async {
        replies = [(404, "{}")]
        let model = LioProfileSetupModel()
        await model.check(with: client())
        model.needs = [.halal]
        await model.advance()
        XCTAssertEqual(sent.map(\.httpMethod), ["GET"])
        XCTAssertNil(sent[0].httpBody)
    }

    func testWithTheBuildSwitchOffTickedNeedsAreNeverSent() async {
        let model = LioProfileSetupModel()
        await model.check(with: nil)
        model.needs = [.halal]
        await model.advance()
        model.later()
        XCTAssertTrue(sent.isEmpty)
    }

    func testDeletingSendsAnExplicitNullOrTheRemainingCodes() async throws {
        replies = [profile(name: "Anna"), profile(name: "Anna")]
        _ = try await client().deleteBirthYearMonth()
        XCTAssertEqual(try body(0) as NSDictionary, ["version": "ME-PROFILE.1", "birth_year_month": NSNull()])
        _ = try await client().remove(keepingHelp: ["food"], keepingNeeds: [], clearingOther: true)
        XCTAssertEqual(try body(1) as NSDictionary,
                       ["version": "ME-PROFILE.1", "help_with": ["food"], "needs": [String](), "needs_other": NSNull()])
    }

    func testAReadCarriesWhatTheMePageShows() async throws {
        replies = [(200, """
        {"version":"ME-PROFILE.1","preferred_name":"Anna","birth_year_month":"1994-07","help_with":["food"],\
        "needs":[{"code":"halal","consented_at":"t","consent_text_version":"v"}],"needs_other":null,\
        "updated_at":"2026-12-16T08:30:12.345+00:00","min_age":18}
        """)]
        let read = try await client().read()
        XCTAssertEqual(read.helpWith, ["food"])
        XCTAssertEqual(read.needCodes, ["halal"])
        XCTAssertNil(read.needsOther)
        XCTAssertEqual(read.updatedAt, "2026-12-16T08:30:12.345+00:00")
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
