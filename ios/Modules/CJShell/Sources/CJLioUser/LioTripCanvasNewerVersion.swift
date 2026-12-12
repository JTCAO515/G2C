#if os(iOS)
import SwiftUI

/// #2332 (build 61, F2): the trip changed on the server (Lio updated it in a chat) after the traveller changed this
/// canvas on the phone. The canvas keeps the traveller's version and says so, with the choice to switch to the new
/// one (undoable from the bar at the bottom) or keep their own until a later version comes.
struct LioTripCanvasNewerVersion: View {
    let language: LioLanguage
    let takeNewer: () -> Void
    let keepMine: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(LioTripCanvasNewerCopy.title(language), systemImage: "arrow.triangle.2.circlepath")
                .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
            Text(LioTripCanvasNewerCopy.detail(language))
                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.sm) { buttons }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { buttons }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-canvas.newer")
    }

    @ViewBuilder private var buttons: some View {
        Button(LioTripCanvasNewerCopy.take(language), action: takeNewer)
            .buttonStyle(.borderedProminent).tint(LioTheme.vermilion).foregroundStyle(LioTheme.onVermilion)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.trip-canvas.newer.take")
        Button(LioTripCanvasNewerCopy.keep(language), action: keepMine)
            .buttonStyle(.bordered).tint(LioTheme.ink)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.trip-canvas.newer.keep")
    }
}
#endif

/// #2332: the words. Placeholders in the canvas's voice; no `ui-copy.json` keys yet.
enum LioTripCanvasNewerCopy {
    static func title(_ l: LioLanguage) -> String { l.text("Lio updated this trip", "Lio 更新了这趟行程") }
    static func detail(_ l: LioLanguage) -> String {
        l.text(
            """
            You’re still viewing the version on this phone. Switching keeps your “Want to go” list. Stops you added stay on the same day or go to “Want to go” if that day is missing. Stops in both plans follow the new schedule. Other edits may be lost.
            Use Undo at the bottom to restore the whole previous version before making another edit or closing the bar.
            """,
            """
            你看到的仍是本机版本。换版会保留「想去」。你手动添加的地点会留在同一天，新版少了这一天就移到「想去」。两版都安排的地点以新版为准，其他调整可能丢失。
            再次编辑或关闭底部提示条前，可以撤销整次换版。
            """
        )
    }
    static func take(_ l: LioLanguage) -> String { l.text("Use the new version", "换成新版本") }
    static func keep(_ l: LioLanguage) -> String { l.text("Keep mine", "保留我的") }
}
