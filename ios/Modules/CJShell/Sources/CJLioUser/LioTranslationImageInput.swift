#if os(iOS)
import AVFoundation
import PhotosUI
import SwiftUI
import UIKit

enum LioTranslationImageAction: Equatable, Sendable {
    case camera
    case library
}

struct LioTranslationImageInput: View {
    let language: LioLanguage
    let source: LioTranslationLanguage
    let enabled: Bool
    let isCurrent: @MainActor () -> Bool
    let onImage: (Data) -> Void
    @State private var photoPickerPresented = false
    @State private var photoRequest: UUID?
    @State private var cameraRequest: UUID?
    @State private var camera: Camera?
    @State private var input: Input?

    private struct Camera: Identifiable { let id: UUID }

    private struct Input: Identifiable {
        enum Source {
            case library(PhotosPickerItem)
            case camera(Data)
        }
        let id = UUID()
        let source: Source
    }
    @State private var failure: LioTranslationMediaFailure?
    @State private var cameraPermission: LioScanPermissionState?
    /// Shown above the input bar; `opensSettings` adds an "Open Settings" action.
    @Binding var notice: LioTranslationInputNotice?
    /// Optional external trigger from the unified Translate quick-scan pills.
    @Binding var requestedAction: LioTranslationImageAction?

    init(
        language: LioLanguage,
        source: LioTranslationLanguage,
        enabled: Bool,
        isCurrent: @escaping @MainActor () -> Bool,
        onImage: @escaping (Data) -> Void,
        notice: Binding<LioTranslationInputNotice?>,
        requestedAction: Binding<LioTranslationImageAction?> = .constant(nil)
    ) {
        self.language = language
        self.source = source
        self.enabled = enabled
        self.isCurrent = isCurrent
        self.onImage = onImage
        _notice = notice
        _requestedAction = requestedAction
    }

    var body: some View {
        Menu {
            if cameraPermission?.prioritizesPhotoLibrary == true {
                libraryMenuButton
                cameraMenuButton
            } else {
                cameraMenuButton
                libraryMenuButton
            }
        } label: {
            Image(systemName: "camera")
                .font(.title3.weight(.semibold))
                .foregroundStyle(enabled ? LioTheme.ink : LioTheme.inkSecondary)
                // R1 (#2782): the glyph stays inside its 44pt circle at the largest text sizes; the menu text still scales.
                .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                .frame(width: 44, height: 44)
                .background(LioTheme.surfaceSunken, in: Circle())
        }
        .disabled(!enabled)
        .accessibilityLabel(language.text("Translate a photo", "拍照或选图翻译"))
        .accessibilityIdentifier("lio.translation.camera-menu")
        .onChange(of: failure) { _, _ in syncNotice() }
        .onChange(of: cameraPermission) { _, _ in syncNotice() }
        .onChange(of: requestedAction) { _, action in
            guard let action else { return }
            requestedAction = nil
            guard enabled, isCurrent() else { return }
            switch action {
            case .camera:
                requestCamera()
            case .library:
                photoRequest = UUID()
                photoPickerPresented = true
            }
        }
        .photosPicker(isPresented: $photoPickerPresented, selection: selection(for: photoRequest), matching: .images)
        .sheet(item: $camera) { presented in
            LioTranslationCamera(isCurrent: { camera?.id == presented.id && isCurrent() }) { data in
                guard camera?.id == presented.id, isCurrent() else { return }
                camera = nil
                if let data { input = Input(source: .camera(data)) }
            }
            .ignoresSafeArea()
        }
        .onChange(of: enabled) { _, available in
            if !available { retireInput() }
        }
        .onChange(of: source) { retireInput() }
        .onDisappear { retireInput() }
        .task(id: input?.id) {
            guard let input, isCurrent() else { return }
            do {
                failure = nil
                let data: Data
                switch input.source {
                case .library(let item):
                    guard let selected = try await item.loadTransferable(type: Data.self) else {
                        throw LioTranslationMediaFailure.unreadableImage
                    }
                    data = selected
                case .camera(let captured): data = captured
                }
                try Task.checkCancellation()
                guard self.input?.id == input.id, isCurrent() else { return }
                onImage(data)
            } catch is CancellationError {
                return
            } catch {
                guard self.input?.id == input.id, isCurrent(), !Task.isCancelled else { return }
                failure = error as? LioTranslationMediaFailure ?? .unreadableImage
            }
            if self.input?.id == input.id { self.input = nil }
        }
    }

    private func selection(for request: UUID?) -> Binding<PhotosPickerItem?> {
        Binding(get: { nil }, set: { item in
            guard let request, request == photoRequest, let item, isCurrent() else { return }
            photoRequest = nil
            input = Input(source: .library(item))
        })
    }

    private var cameraMenuButton: some View {
        Button {
            requestCamera()
        } label: {
            Label(language.text("Take photo", "拍照"), systemImage: "camera")
        }
        .disabled(cameraRequest != nil || cameraPermission?.isUnavailable == true)
        .accessibilityIdentifier("lio.translation.camera")
    }

    private var libraryMenuButton: some View {
        Button {
            guard enabled, isCurrent() else { return }
            photoRequest = UUID()
            photoPickerPresented = true
        } label: {
            Label(language.text("Choose from library", "从相册选"), systemImage: "photo.on.rectangle")
        }
        .accessibilityIdentifier("lio.translation.photo")
    }

    private func syncNotice() {
        if let failure {
            notice = LioTranslationInputNotice(text: message(failure), opensSettings: failure == .cameraDenied)
        } else if let cameraPermission, let permissionNotice = cameraPermission.inputNotice(language) {
            notice = permissionNotice
        } else {
            notice = nil
        }
    }

    private func retireInput() {
        cameraRequest = nil
        camera = nil
        photoRequest = nil
        photoPickerPresented = false
        input = nil
        failure = nil
        cameraPermission = nil
    }

    private func requestCamera() {
        guard cameraRequest == nil, enabled, isCurrent() else { return }
        let request = UUID()
        cameraRequest = request
        Task { await authorizeCamera(request) }
    }

    private func authorizeCamera(_ request: UUID) async {
        guard cameraRequest == request else { return }
        defer { if cameraRequest == request { cameraRequest = nil } }
        guard isCurrent() else { return }
        let initial = LioScanPermissionState.resolve(
            hasCameraHardware: UIImagePickerController.isSourceTypeAvailable(.camera),
            hasUsageDescription: Bundle.main.object(forInfoDictionaryKey: "NSCameraUsageDescription") != nil,
            authorization: Self.mapAuthorization(AVCaptureDevice.authorizationStatus(for: .video))
        )
        failure = nil
        switch initial {
        case .authorized:
            cameraPermission = .authorized
            camera = Camera(id: request)
        case .cameraDenied, .cameraRestricted, .hardwareUnavailable:
            cameraPermission = initial
        case .notDetermined:
            let gate = LioMediaPermissionGate(isCurrent: { cameraRequest == request && isCurrent() })
            do {
                let granted = try await gate.request {
                    await AVCaptureDevice.requestAccess(for: .video)
                }
                guard cameraRequest == request, isCurrent() else { return }
                let updated = Self.mapAuthorization(AVCaptureDevice.authorizationStatus(for: .video))
                let resolved = LioScanPermissionState.afterRequest(granted: granted, updatedAuthorization: updated)
                cameraPermission = resolved
                if resolved == .authorized { camera = Camera(id: request) }
            } catch is CancellationError {
                return
            } catch {
                cameraPermission = .hardwareUnavailable
            }
        }
    }

    private static func mapAuthorization(_ status: AVAuthorizationStatus) -> LioScanPermissionState.RawAuthorization {
        switch status {
        case .notDetermined: .notDetermined
        case .authorized: .authorized
        case .denied: .denied
        case .restricted: .restricted
        @unknown default: .unknown
        }
    }

    private func message(_ failure: LioTranslationMediaFailure) -> String {
        switch failure {
        case .noText: language.text("No text was found in this photo.", "这张图片里没有识别到文字。")
        case .cameraDenied: LioScanPermissionState.cameraDenied.noticeText(language) ?? ""
        case .cameraUnavailable: LioScanPermissionState.hardwareUnavailable.noticeText(language) ?? ""
        default: language.text("Couldn’t read this photo. Try another image.", "暂时无法识别这张图片，请换一张。")
        }
    }
}

private struct LioTranslationCamera: UIViewControllerRepresentable {
    let isCurrent: @MainActor () -> Bool
    let onCapture: (Data?) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(isCurrent: isCurrent, onCapture: onCapture) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}

    @MainActor final class Coordinator: NSObject, UINavigationControllerDelegate, UIImagePickerControllerDelegate {
        let isCurrent: @MainActor () -> Bool
        let onCapture: (Data?) -> Void

        init(isCurrent: @escaping @MainActor () -> Bool, onCapture: @escaping (Data?) -> Void) {
            self.isCurrent = isCurrent
            self.onCapture = onCapture
        }

        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            guard isCurrent() else { return }
            onCapture((info[.originalImage] as? UIImage)?.jpegData(compressionQuality: 0.95))
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            if isCurrent() { onCapture(nil) }
        }
    }
}
#endif
