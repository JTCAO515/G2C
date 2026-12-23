import Foundation

/// Serializes overlapping photo-picker loads so a slower, superseded request never overwrites a newer selection.
struct LioMenuPhotoLoadGate: Sendable {
    private(set) var current: UUID?

    mutating func begin() -> UUID {
        let token = UUID()
        current = token
        return token
    }

    func accepts(_ token: UUID, isCancelled: Bool) -> Bool {
        !isCancelled && current == token
    }

    mutating func finish(_ token: UUID) {
        if current == token { current = nil }
    }

    mutating func cancel() {
        current = nil
    }
}

#if os(iOS)
import AVFoundation
import PhotosUI
import SwiftUI
import UIKit

private struct LioMenuServiceKey: EnvironmentKey {
    static let defaultValue: LioMenuService? = nil
}

extension EnvironmentValues {
    /// Set by the host only when the build enables menu ordering (`G2CMenuOrderEnabled`, or Debug's
    /// `--lio-menu-preview`); the Tools card is hidden while it is `nil`.
    var lioMenuService: LioMenuService? {
        get { self[LioMenuServiceKey.self] }
        set { self[LioMenuServiceKey.self] = newValue }
    }
}

/// Menu ordering (点餐模式): photograph a menu, read each dish with dietary flags, then show staff a Chinese
/// order card. Behind `G2CMenuOrderEnabled`, hidden by default.
struct LioMenuOrderView: View {
    let language: LioLanguage
    let service: LioMenuService
    /// Saved food memory, or `nil` when memory is unavailable. Only `diet.spicy` is used, to pre-select
    /// "no spicy food"; it stays in this page's memory and is never stored or sent.
    let memoryNotes: [LioMenuDietNote]?
    @State private var needs: [LioDietaryNeed] = []
    /// #2853: halal, vegetarian and allergies ticked here are kept with the show cards; nil keeps nothing.
    let detailsStore: LioShowCardDetailsStore?
    @State private var appliedMemory = false
    @State private var photo: Data?
    @State private var reading: LioMenuReading?
    @State private var failure: LioMenuFailure?
    @State private var order = LioMenuOrder()
    @State private var showsCard = false
    @State private var pickerItem: PhotosPickerItem?
    @State private var loadTask: Task<Void, Never>?
    @State private var loadGate = LioMenuPhotoLoadGate()
    @State private var showsCamera = false
    @State private var cameraProblem: String?

    /// `needs` are ticked when the page opens (#1739: the show-card food allergies); the traveller can untick them.
    init(language: LioLanguage, service: LioMenuService, memoryNotes: [LioMenuDietNote]?, needs: [LioDietaryNeed] = [],
         detailsStore: LioShowCardDetailsStore? = nil) {
        self.language = language
        self.detailsStore = detailsStore
        self.service = service
        self.memoryNotes = memoryNotes
        _needs = State(initialValue: needs)
    }

    /// The Tools page. Server memory is not read by Tools; the diets and allergies kept with the show cards on this
    /// device are ticked (#1739), and what is ticked here is kept there too (#2853). Built here rather than in the
    /// registry so the files that touch those details stay apart from the network clients (659 guard test).
    @MainActor static func inTools(_ context: LioToolContext, service: LioMenuService) -> Self {
        Self(language: context.language, service: service, memoryNotes: nil,
             needs: context.travelProfile().profile.menuNeeds,
             detailsStore: context.services.get(LioTravelProfileSource.self)?.showCardDetails())
    }

    private var spicyMemory: String? { memoryNotes.flatMap(LioMenuMemory.noSpicySource) }

    /// #2362: reading progress and errors sit under the dietary choices and photo buttons, below the screen's edge.
    private static let statusID = "lio.menu.status-area"
    private var statusKey: String { "\(photo != nil)|\(String(describing: failure))|\(cameraProblem ?? "")" }

    var body: some View {
        ScrollViewReader { scroll in
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    if let reading {
                        LioMenuResults(language: language, reading: reading, restrictions: needs,
                                       order: $order)
                    } else {
                        LioMenuIntro(language: language, needs: $needs, spicyMemory: spicyMemory,
                                     keepsTicks: detailsStore != nil) { inputs }
                        status.id(Self.statusID)
                    }
                }
                .padding(18)
            }
            .onChange(of: needs) { before, after in
                // Only this change is written, onto the file as it is now, so a diet or allergy changed meanwhile on
                // the cards page is not undone. Best effort: a file that cannot be written now keeps its old ticks.
                guard let detailsStore else { return }
                try? LioDietSync.keep(from: before, to: after, in: detailsStore)
            }
            .onChange(of: statusKey) {
                guard reading == nil, photo != nil || failure != nil || cameraProblem != nil else { return }
                withAnimation { scroll.scrollTo(Self.statusID, anchor: .bottom) }
            }
        }
        .foregroundStyle(LioTheme.ink)
        .lioPageCanvas()
        .tint(LioTheme.vermilion)
        .navigationTitle(LioMenuCopy.navigationTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if reading != nil {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(LioMenuCopy.newMenu(language)) {
                        reading = nil
                        order = LioMenuOrder()
                    }
                    .accessibilityIdentifier("lio.menu.restart")
                }
            }
        }
        .safeAreaInset(edge: .bottom) {
            if reading != nil, !order.isEmpty {
                Button {
                    for note in LioMenuNote.suggested(for: needs) where !order.has(note) { order.toggle(note) }
                    showsCard = true
                } label: {
                    Text(LioMenuCopy.showStaffOrder(order.count, language: language))
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .padding(.horizontal, 18)
                .padding(.bottom, LioTheme.Spacing.xs)
                .background(LioTheme.paper)
                .accessibilityIdentifier("lio.menu.show-card")
            }
        }
        .sheet(isPresented: $showsCard) {
            if let reading {
                LioMenuCardSheet(language: language, reading: reading, order: $order)
            }
        }
        .sheet(isPresented: $showsCamera) {
            LioMenuCamera { data in
                showsCamera = false
                if let data {
                    loadTask?.cancel()
                    loadTask = nil
                    loadGate.cancel()
                    photo = data
                }
            }
            .ignoresSafeArea()
        }
        .onAppear {
            guard !appliedMemory else { return }
            appliedMemory = true
            if spicyMemory != nil, !needs.contains(.noSpicy) { needs.insert(.noSpicy, at: 0) }
        }
        .onChange(of: pickerItem) { _, item in
            guard let item else { return }
            pickerItem = nil
            loadTask?.cancel()
            let token = loadGate.begin()
            loadTask = Task {
                let data = try? await item.loadTransferable(type: Data.self)
                guard loadGate.accepts(token, isCancelled: Task.isCancelled) else { return }
                loadGate.finish(token)
                loadTask = nil
                if let data { photo = data } else {
                    failure = .unreadablePhoto
                }
            }
        }
        .onDisappear {
            loadTask?.cancel()
            loadTask = nil
            loadGate.cancel()
        }
        .task(id: photo) {
            guard let photo else { return }
            failure = nil
            cameraProblem = nil
            do {
                guard let jpeg = try? await LioTranslationImageEncoder.jpeg(from: photo) else {
                    throw LioMenuFailure.unreadablePhoto
                }
                let found = try await service.read(jpeg)
                guard !Task.isCancelled, self.photo == photo else { return }
                reading = found
            } catch is CancellationError {
                // A newer photo replaced this one, or the account changed: never keep this photo around.
                if self.photo == photo { self.photo = nil }
                return
            } catch {
                guard !Task.isCancelled, self.photo == photo else { return }
                failure = error as? LioMenuFailure ?? .unavailable
            }
            // The photo is not kept once it is read.
            self.photo = nil
        }
    }

    private var status: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            if photo != nil {
                ProgressView(LioMenuCopy.readingMenu(language))
                    .frame(maxWidth: .infinity)
                    .accessibilityIdentifier("lio.menu.reading")
            }
            if let problem = cameraProblem ?? failure.map(message) {
                Text(problem)
                    .foregroundStyle(LioTheme.danger)
                    .accessibilityIdentifier("lio.menu.failed")
                    .lioStateNotice(cameraProblem == nil && failure == .offline ? .offline : .error,
                                    title: problem, identifier: "lio.menu.failed")
            }
        }
    }

    private func message(_ failure: LioMenuFailure) -> String {
        LioMenuCopy.failureMessage(failure, language: language)
    }

    private var inputs: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            Button {
                Task { await openCamera() }
            } label: {
                Label(LioMenuCopy.photographMenu(language), systemImage: "camera")
            }
            // R1 (#2778): the one vermilion action on the page; choosing a photo is the secondary one.
            .buttonStyle(LioPrimaryButtonStyle())
            .accessibilityIdentifier("lio.menu.camera")
            PhotosPicker(selection: $pickerItem, matching: .images) {
                Label(LioMenuCopy.choosePhoto(language), systemImage: "photo.on.rectangle")
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.menu.photo")
        }
        .disabled(photo != nil)
    }

    private func openCamera() async {
        cameraProblem = nil
        guard UIImagePickerController.isSourceTypeAvailable(.camera),
              Bundle.main.object(forInfoDictionaryKey: "NSCameraUsageDescription") != nil else {
            cameraProblem = LioMenuCopy.cameraUnavailable(language)
            return
        }
        let granted: Bool
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: granted = true
        case .notDetermined: granted = await AVCaptureDevice.requestAccess(for: .video)
        default: granted = false
        }
        if granted { showsCamera = true } else {
            cameraProblem = LioMenuCopy.cameraPermissionDenied(language)
        }
    }
}

// MARK: - Intro

struct LioMenuIntro<Actions: View>: View {
    let language: LioLanguage
    @Binding var needs: [LioDietaryNeed]
    /// The memory words behind a pre-selected "no spicy food", if any.
    let spicyMemory: String?
    /// #2853: the ticks are kept with the show cards, so the page says so.
    var keepsTicks = false
    @ViewBuilder let actions: Actions
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioMenuCopy.introTitle(language))
                    .font(.title2.weight(.bold))
                Text(LioMenuCopy.introSubtitle(language))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            // R1 (#2778): the photo actions sit above the dietary choices so they are on the first screen.
            actions
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(LioMenuCopy.whatDoYouAvoid(language))
                    .font(.headline)
                group(LioMenuCopy.dietGroup(language), LioDietaryNeed.preferences)
                if let spicyMemory, needs.contains(.noSpicy) {
                    Text(LioMenuCopy.spicyMemoryNote(spicyMemory, language: language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.menu.memory")
                }
                group(LioMenuCopy.allergiesGroup(language), LioDietaryNeed.allergies)
            }
            .padding(LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            Text(LioMenuCopy.privacyNotice(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.menu.privacy")
            if keepsTicks {
                // #2853: wording JT approved 2026-12-10.
                Text(LioMenuCopy.keptTicksNotice(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.menu.kept")
            }
        }
    }

    private func group(_ title: String, _ options: [LioDietaryNeed]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.inkSecondary)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 140), spacing: LioTheme.Spacing.xs, alignment: .leading)],
                      alignment: .leading, spacing: LioTheme.Spacing.xs) {
                ForEach(options, id: \.self) { need in chip(need) }
            }
        }
    }

    private func chip(_ need: LioDietaryNeed) -> some View {
        let on = needs.contains(need)
        return Button {
            if on { needs.removeAll { $0 == need } } else { needs.append(need) }
        } label: {
            Label(LioMenuCopy.dietaryNeed(need, language), systemImage: on ? "checkmark.circle.fill" : "circle")
                .font(.subheadline)
                .foregroundStyle(LioTheme.ink)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .padding(.horizontal, LioTheme.Spacing.sm)
                // R1 §2 (#2778): a ticked need is the `wash` selection with a vermilion outline, not a solid fill.
                .background(on ? LioTheme.wash(colorScheme) : LioTheme.surfaceSunken,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .overlay {
                    if on {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                            .stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth)
                    }
                }
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier("lio.menu.need.\(need.rawValue)")
    }
}

// MARK: - Results

struct LioMenuResults: View {
    let language: LioLanguage
    let reading: LioMenuReading
    let restrictions: [LioDietaryNeed]
    @Binding var order: LioMenuOrder

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            if reading.isSample {
                Text(LioMenuCopy.sampleNotice(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityIdentifier("lio.menu.sample")
            }
            if reading.truncated {
                Text(LioMenuCopy.truncatedNotice(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.menu.truncated")
            }
            Text(LioMenuCopy.dishCountSummary(reading.dishes.count, language: language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
            ForEach(reading.dishes) { dish in
                LioMenuDishCard(language: language, dish: dish,
                                flags: LioMenuFlag.flags(for: dish, restrictions: restrictions),
                                quantity: order.quantity(of: dish),
                                add: { order.add(dish) }, remove: { order.remove(dish) })
            }
            Text(LioMenuCopy.resultsFooter(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.menu.footer")
        }
    }
}

struct LioMenuDishCard: View {
    let language: LioLanguage
    let dish: LioMenuDish
    let flags: [LioMenuFlag]
    let quantity: Int
    let add: () -> Void
    let remove: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(dish.nameZH ?? LioMenuCopy.unreadableDish(language))
                        .font(.title3.weight(.bold))
                        .foregroundStyle(dish.isLegible ? LioTheme.ink : LioTheme.inkSecondary)
                    if dish.isLegible {
                        let subtitle = language == .chinese ? dish.nameEN : dish.localizedName(language)
                        Text(subtitle).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                if let price = dish.priceText {
                    Text(price).font(.subheadline.monospacedDigit()).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            ForEach(flags, id: \.self) { flag in
                LioMenuFlagBadge(language: language, flag: flag)
            }
            if dish.isLegible {
                Text(dish.localizedSummary(language))
                detail(LioMenuCopy.mainIngredients(language), dish.localizedIngredients(language))
                HStack(spacing: LioTheme.Spacing.md) {
                    spice
                    detail(LioMenuCopy.method(language), dish.localizedMethod(language))
                }
                detail(LioMenuCopy.portion(language), dish.localizedPortion(language))
                stepper
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityIdentifier("lio.menu.dish.\(dish.id)")
    }

    private func detail(_ title: String, _ value: String) -> some View {
        (Text(title + LioMenuCopy.colonSeparator(language)).foregroundStyle(LioTheme.inkSecondary) + Text(value))
            .font(.subheadline)
    }

    @ViewBuilder private var spice: some View {
        if let level = dish.spice {
            HStack(spacing: 2) {
                ForEach(0..<max(level.rawValue, 1), id: \.self) { _ in
                    Image(systemName: level == .notSpicy ? "leaf" : "flame.fill")
                }
                Text(level.text(language))
            }
            .font(.subheadline)
            .foregroundStyle(level == .notSpicy ? LioTheme.jade : LioTheme.vermilion)
        } else {
            Text(LioMenuCopy.spiceUnclear(language)).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
        }
    }

    private var stepper: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            Spacer()
            if quantity > 0 {
                Button(action: remove) {
                    Image(systemName: "minus").font(.headline).foregroundStyle(LioTheme.vermilion)
                        .frame(width: 44, height: 44)
                        .background(LioTheme.surfaceSunken, in: Circle())
                }
                    .accessibilityLabel(LioMenuCopy.removeOne(language))
                    .accessibilityIdentifier("lio.menu.remove.\(dish.id)")
                Text("\(quantity)").font(.headline.monospacedDigit()).frame(minWidth: 24)
            }
            Button(action: add) {
                Image(systemName: "plus").font(.headline).foregroundStyle(LioTheme.onVermilion)
                    .frame(width: 44, height: 44)
                    .background(LioTheme.vermilion, in: Circle())
            }
            .disabled(quantity >= LioMenuOrder.maximumQuantity)
            .accessibilityLabel(LioMenuCopy.addOne(language))
            .accessibilityIdentifier("lio.menu.add.\(dish.id)")
        }
    }
}

struct LioMenuFlagBadge: View {
    let language: LioLanguage
    let flag: LioMenuFlag

    var body: some View {
        Label(flag.text(language), systemImage: symbol)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(flag.isWarning ? LioTheme.onVermilion : LioTheme.ink)
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .background(background, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .fixedSize(horizontal: false, vertical: true)
    }

    private var symbol: String {
        switch flag {
        case .unsuitable: "xmark.circle.fill"
        case .check, .mayContain: "exclamationmark.triangle.fill"
        case .unreadable: "questionmark.circle"
        }
    }

    private var background: Color {
        switch flag {
        case .unsuitable: LioTheme.vermilion
        case .check, .mayContain: LioTheme.gold.opacity(0.35)
        case .unreadable: LioTheme.surfaceSunken
        }
    }
}

// MARK: - Card for staff

/// The waiter card, drawn by the shared show card (#1611): Chinese large for staff, English small for the
/// traveller, screen kept awake. The note toggles sit under the card and change it as they are ticked.
struct LioMenuCardSheet: View {
    let language: LioLanguage
    let reading: LioMenuReading
    @Binding var order: LioMenuOrder

    var body: some View {
        LioShowCardSheet(language: language, content: order.card(in: reading, language: language).showCard,
                         title: LioMenuCopy.showStaff(language), identifierPrefix: "lio.menu.card") {
            LioMenuNoteToggles(language: language, order: $order)
        }
    }
}

struct LioMenuNoteToggles: View {
    let language: LioLanguage
    @Binding var order: LioMenuOrder

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioMenuCopy.addNoteForStaff(language)).font(.headline)
            ForEach(notes, id: \.id) { note in
                Button { order.toggle(note) } label: {
                    HStack {
                        Image(systemName: order.has(note) ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(order.has(note) ? LioTheme.vermilion : LioTheme.inkSecondary)
                        VStack(alignment: .leading, spacing: 0) {
                            Text(note.chinese)
                            if language != .chinese {
                                Text(note.text(language)).font(.caption).foregroundStyle(LioTheme.inkSecondary)
                            }
                        }
                        Spacer()
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(order.has(note) ? .isSelected : [])
                .accessibilityIdentifier("lio.menu.note.\(note.id)")
            }
        }
    }

    /// Notes already on the card first, then the everyday ones.
    private var notes: [LioMenuNote] {
        order.notes + LioMenuNote.common.filter { !order.notes.contains($0) }
    }
}

// MARK: - Camera

private struct LioMenuCamera: UIViewControllerRepresentable {
    let onCapture: (Data?) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onCapture: onCapture) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}

    @MainActor final class Coordinator: NSObject, UINavigationControllerDelegate, UIImagePickerControllerDelegate {
        let onCapture: (Data?) -> Void

        init(onCapture: @escaping (Data?) -> Void) { self.onCapture = onCapture }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            onCapture((info[.originalImage] as? UIImage)?.jpegData(compressionQuality: 0.9))
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { onCapture(nil) }
    }
}
#endif
