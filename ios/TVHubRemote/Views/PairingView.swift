import SwiftUI
import VisionKit

struct PairingView: View {
    @Environment(RemoteClient.self) private var remote
    @State private var link = ""
    @State private var busy = false
    @State private var error: String?
    @State private var scanning = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    Image(systemName: "appletvremote.gen4.fill")
                        .font(.system(size: 56))
                        .foregroundStyle(Theme.accent)
                        .frame(maxWidth: .infinity)
                        .padding(.top, 24)

                    Text("Vincula tu TV Hub")
                        .font(.largeTitle.bold())
                        .frame(maxWidth: .infinity)

                    Text("En la Pi, `tvhub-setup` muestra un enlace como **http://192.168.0.28:8095/p/…**. Escanéalo como código QR o pégalo aquí.")
                        .foregroundStyle(Theme.muted)

                    if DataScannerViewController.isSupported {
                        Button {
                            scanning = true
                        } label: {
                            Label("Escanear código QR", systemImage: "qrcode.viewfinder")
                                .font(.headline)
                                .frame(maxWidth: .infinity, minHeight: 50)
                        }
                        .buttonStyle(.borderedProminent)
                    }

                    VStack(spacing: 10) {
                        TextField("http://192.168.0.28:8095/p/…", text: $link, axis: .vertical)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.URL)
                            .padding(14)
                            .background(Theme.card, in: RoundedRectangle(cornerRadius: 12))

                        HStack {
                            Button {
                                if let s = UIPasteboard.general.string { link = s }
                            } label: {
                                Label("Pegar", systemImage: "doc.on.clipboard")
                                    .frame(maxWidth: .infinity, minHeight: 44)
                            }
                            .buttonStyle(.bordered)

                            Button {
                                Task { await pair(link) }
                            } label: {
                                Group {
                                    if busy { ProgressView() } else { Text("Vincular").bold() }
                                }
                                .frame(maxWidth: .infinity, minHeight: 44)
                            }
                            .buttonStyle(.borderedProminent)
                            .disabled(link.isEmpty || busy)
                        }
                    }

                    if let error {
                        Label(error, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(Theme.danger)
                            .font(.callout)
                    }
                }
                .padding(20)
            }
            .background(Theme.background)
            .sheet(isPresented: $scanning) {
                QRScannerView { code in
                    scanning = false
                    link = code
                    Task { await pair(code) }
                }
                .ignoresSafeArea()
            }
        }
    }

    private func pair(_ text: String) async {
        busy = true
        error = nil
        defer { busy = false }
        do {
            try await remote.pair(with: text)
            Haptics.press()
        } catch {
            self.error = error.localizedDescription
        }
    }
}

/// Lector de QR de VisionKit: devuelve el primer código que parezca un enlace.
struct QRScannerView: UIViewControllerRepresentable {
    let onCode: (String) -> Void

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let vc = DataScannerViewController(
            recognizedDataTypes: [.barcode(symbologies: [.qr])],
            qualityLevel: .balanced,
            isHighlightingEnabled: true)
        vc.delegate = context.coordinator
        try? vc.startScanning()
        return vc
    }

    func updateUIViewController(_ vc: DataScannerViewController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(onCode: onCode) }

    final class Coordinator: NSObject, DataScannerViewControllerDelegate {
        let onCode: (String) -> Void
        private var done = false
        init(onCode: @escaping (String) -> Void) { self.onCode = onCode }

        func dataScanner(_ scanner: DataScannerViewController, didAdd items: [RecognizedItem],
                         allItems: [RecognizedItem]) {
            guard !done else { return }
            for case .barcode(let code) in items {
                if let value = code.payloadStringValue, value.hasPrefix("http") {
                    done = true
                    scanner.stopScanning()
                    onCode(value)
                    return
                }
            }
        }
    }
}
