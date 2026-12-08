import Testing
@testable import CJShell

/// #2408: after the fresh Apple authorization is cancelled or failed, "delete anyway" is the only extra command and
/// only while the confirmation is still open; "back" just closes the choice, nothing is sent.
@MainActor struct AccountCleanupAppleChoiceTests {
    @Test func deleteAnywayNeedsTheOpenChoiceAndBackSendsNothing() async throws {
        let host = AccountCleanupContainerHost()
        var commands: [AccountCleanupCommand] = []
        var dismissed = 0
        host.bind { commands.append($0) }
        host.appleChoiceDismissed = { dismissed += 1 }

        var value = AccountCleanupPresentation(); value.canConfirm = true
        host.show(value)
        host.perform(.confirmWithoutApple)
        host.dismissAppleChoice()
        #expect(!host.busy && dismissed == 0)

        value.appleDeclined = true
        host.show(value)
        host.dismissAppleChoice()
        #expect(!host.presentation.appleDeclined && dismissed == 1 && commands.isEmpty)

        host.show(value)
        host.perform(.confirmWithoutApple)
        for _ in 0..<50 where host.busy { await Task.yield() }
        #expect(commands == [.confirmWithoutApple])

        value.canConfirm = false
        host.show(value)
        host.perform(.confirmWithoutApple)
        for _ in 0..<50 where host.busy { await Task.yield() }
        #expect(commands == [.confirmWithoutApple])
    }

    @Test func choiceCopyNamesBothOutcomesInBothLanguages() {
        for language in ShellLanguage.allCases {
            #expect(!AccountCleanupAppleCopy.notice(language).isEmpty)
        }
        #expect(AccountCleanupAppleCopy.notice(.english).contains("Sign in with Apple"))
        #expect(AccountCleanupAppleCopy.notice(.chinese).contains("通过 Apple 登录"))
        #expect(AccountCleanupAppleCopy.deleteAnyway(.chinese) == "仍然注销" && AccountCleanupAppleCopy.back(.chinese) == "返回")
    }
}
