#if os(iOS)
import SwiftUI

private struct LioPassportStampsKey: EnvironmentKey {
    static let defaultValue: LioPassportStamps? = nil
}

extension EnvironmentValues {
    /// The current account's arrival marks, shared by the trip canvas and recap.
    public fileprivate(set) var lioPassportStamps: LioPassportStamps? {
        get { self[LioPassportStampsKey.self] }
        set { self[LioPassportStampsKey.self] = newValue }
    }
}

public extension View {
    func lioPassport(stamps: LioPassportStamps) -> some View {
        environment(\.lioPassportStamps, stamps)
    }
}

#endif
