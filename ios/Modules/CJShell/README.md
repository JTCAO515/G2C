# CJShell and CJLioUser

This [Swift package](Package.swift) exports two libraries. The [App entry](../../App/CJProbeApp.swift) chooses the host for each build.

| Working on | Start here |
|---|---|
| Traveler UI | [LioHome](Sources/CJLioUser/LioHome.swift) composes chat, trips, tools and Me. [LioTabContainer](Sources/CJLioUser/LioTabContainer.swift) respects tool visibility. [LioLandingTab](Sources/CJLioUser/Redesign/LioLandingTab.swift) selects the initial tab from launch inputs, build flags and local trip state. |
| Navigation | [LioRoute and LioRouter](Sources/CJLioUser/LioRoute.swift) handle registered tools and their allowed parameters. A link can prefill a screen. It cannot authorize a business write. |
| Engineering shell and domain hosts | [ShellView](Sources/CJShell/ShellView.swift) takes the window's [ShellState](Sources/CJShell/ShellState.swift). Keep that instance across language changes. Recreating it or changing the root identity discards navigation and draft state. |

The package resolves siblings and the root `CJAPI` from the same checkout. See [builds and tests](../../README.md) and [App acceptance](../../App/README.md). The package has separate [Lio](Tests/CJLioUserTests/) and [shell](Tests/CJShellTests/) test targets. The nested [feasibility harness](Tests/FeasibilityHostHarness/Package.swift) is a separate package.

## Local checks and display app

These checks cover the **standalone engineering demo** and its [UI contract](../../../contracts/ui/README.md). Its four tabs and disconnected services describe this fixture only. From the repository root, with Xcode and a dedicated external output directory:

```sh
bash ios/Modules/CJShell/scripts/build-demo.sh "${CJ_DEMO_DIR:?set a demo directory}"
```

The [script](scripts/build-demo.sh) builds `CJShellDemo.app` in that directory for an arm64 simulator. It uses the local package graph and does not launch a device. Older fixed-export and preparation instructions are historical. See the [evidence archive](../../../docs/evidence.md).

On a separately allocated simulator, install the bundle and launch `local.cj006.shell.demo`. Normal launch is the real disconnected shell. Launch with `--gallery` for explicitly synthetic bilingual state, large-font and long native body examples. Gallery is demo-only, outside package targets; it never starts service calls. It uses its own `cj006.demo.gallery` preference suite. The gallery's close button is a demo control, not part of product layout.

`--help-preview` opens the actual Help destination with no account/session resources, using the separate `cj006.demo.help` preference suite. Add `--chinese` for Chinese and `--large-text` for accessibility3 text size. This is a render entry only; initial navigation supplied by the demo does not verify link activation, scrolling, keyboard interaction or VoiceOver. It does not enable unavailable capabilities.

Manual checks for the demo:

1. Normal launch: only Assistant / Trips / Plugins / Memory; switch all four. Confirm plugin text says unavailable and contains no tool action.
2. Enter bilingual draft. Open Memory → Language; switch language and return. Draft and selected route must remain. Relaunch and confirm language survives; draft restoration is intentionally not offered.
3. Memory under each gallery state: account, language, help/privacy/support remain accessible. No state claims signed-in or saved.
4. Assistant: inspect top status safe area, three independent controls, history sheet, neutral avatar, disabled gift/attachment/voice/send, keyboard and last paragraph at both normal and accessibility text sizes. Use long native text sample to scroll/select text.
5. VoiceOver: inspect labels, disabled announcements, tab order, picker and back navigation. Repeat on allocated physical devices for final acceptance.

For the host boundaries, see [accounts](../../../contracts/ui/ACCOUNT-HOST.md), [sessions](../../../contracts/ui/SESSION-HOST.md), [messages](../../../contracts/ui/MESSAGE-HOST.md) and [read-only history](../../../contracts/ui/SERVER-HISTORY-HOST.md). The synthetic `--session-demo` and in-memory `--message-demo` options do not establish a live session or enable a real POST.
