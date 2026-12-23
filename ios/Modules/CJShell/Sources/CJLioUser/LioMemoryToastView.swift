import Foundation
#if os(iOS)
import SwiftUI
#endif

/// Controlled lifecycle state for an in-chat lightweight memory update toast (#3589 Milestone C).
/// Pure value type so transitions can be unit-tested cleanly without UI automation.
struct LioMemoryToastState: Equatable, Sendable {
    enum Phase: String, Equatable, Sendable {
        case visible
        case undone
        case dismissed
    }

    let toast: LioAnswerBlock.MemoryToast
    private(set) var phase: Phase

    init(_ toast: LioAnswerBlock.MemoryToast, phase: Phase = .visible) {
        self.toast = toast
        self.phase = phase
    }

    var isVisible: Bool { phase == .visible }
    var canUndo: Bool { phase == .visible && toast.actions.contains(.undo) }
    var canDismiss: Bool { phase == .visible && toast.actions.contains(.dismiss) }

    mutating func undo() {
        guard canUndo else { return }
        phase = .undone
    }

    mutating func dismiss() {
        guard canDismiss else { return }
        phase = .dismissed
    }
}

enum LioMemoryToastCopy {
    static func undo(_ language: LioLanguage) -> String {
        language.text("Undo", "撤回")
    }

    static func dismiss(_ language: LioLanguage) -> String {
        language.text("Dismiss", "忽略")
    }

    static func undone(_ language: LioLanguage) -> String {
        language.text("Preference update undone.", "已撤回这次记忆更新。")
    }

    static func scopeBadge(_ scope: LioAnswerBlock.MemoryToastScope, _ language: LioLanguage) -> String {
        switch scope {
        case .longTerm: language.text("Long-term", "长期偏好")
        case .journey: language.text("This trip", "本趟行程")
        }
    }
}

#if os(iOS)
/// Extremely lightweight in-chat toast for memory updates and sleep-time consolidations.
/// Uses `LioTheme` semantic tokens exclusively (no hardcoded colors or corner radii).
struct LioMemoryToastView: View {
    let state: LioMemoryToastState
    let language: LioLanguage
    let onUndo: () -> Void
    let onDismiss: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Group {
            if state.phase == .visible {
                visibleCard
            } else if state.phase == .undone {
                undoneNotice
            }
        }
        .animation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion), value: state.phase)
    }

    private var visibleCard: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "bookmark")
                .font(.footnote)
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(LioMemoryToastCopy.scopeBadge(state.toast.scope, language))
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                Text(state.toast.summary)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            if state.canUndo {
                Button(action: onUndo) {
                    Text(LioMemoryToastCopy.undo(language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, LioTheme.Spacing.xxs)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.memory.toast.undo")
            }

            if state.canDismiss {
                Button(action: onDismiss) {
                    Image(systemName: "xmark")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(minWidth: 44, minHeight: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(LioMemoryToastCopy.dismiss(language))
                .accessibilityIdentifier("lio.memory.toast.dismiss")
            }
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .background(
            RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                .fill(LioTheme.surfaceSunken)
        )
        .overlay(
            RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                .strokeBorder(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
        )
        .accessibilityIdentifier("lio.memory.toast")
    }

    private var undoneNotice: some View {
        HStack(spacing: LioTheme.Spacing.xxs) {
            Image(systemName: "arrow.uturn.backward")
                .font(.caption)
                .foregroundStyle(LioTheme.jade)
                .accessibilityHidden(true)
            Text(LioMemoryToastCopy.undone(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, LioTheme.Spacing.xs)
        .padding(.vertical, LioTheme.Spacing.xxs)
        .accessibilityIdentifier("lio.memory.toast.undone")
    }
}
#endif
