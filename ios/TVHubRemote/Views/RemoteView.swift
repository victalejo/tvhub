import SwiftUI

struct RemoteView: View {
    @Environment(RemoteClient.self) private var remote
    @State private var tab = Tab.control
    @State private var toast: String?
    @State private var showKeyboard = false
    @State private var confirmUnpair = false

    enum Tab: String, CaseIterable { case control = "Control", player = "Reproductor", trackpad = "Trackpad" }

    var body: some View {
        VStack(spacing: 16) {
            header
            AppsRow()
            Picker("Modo", selection: $tab) {
                ForEach(Tab.allCases, id: \.self) { Text($0.rawValue) }
            }
            .pickerStyle(.segmented)

            Group {
                switch tab {
                case .control: ControlPanel()
                case .player: PlayerPanel()
                case .trackpad: TrackpadPanel()
                }
            }
            .frame(maxHeight: .infinity)

            Button {
                showKeyboard = true
            } label: {
                Label("Escribir en la TV", systemImage: "keyboard")
                    .frame(maxWidth: .infinity, minHeight: 46)
            }
            .buttonStyle(.bordered)
        }
        .padding(.horizontal, 18)
        .padding(.top, 8)
        .padding(.bottom, 4)
        .background(Theme.background.ignoresSafeArea())
        .overlay(alignment: .bottom) { toastView }
        .sheet(isPresented: $showKeyboard) {
            KeyboardSheet().presentationDetents([.height(190)])
        }
        .confirmationDialog("¿Desvincular esta TV?", isPresented: $confirmUnpair, titleVisibility: .visible) {
            Button("Desvincular", role: .destructive) { remote.unpair() }
        }
        .onAppear { remote.connect() }
        .onChange(of: remote.notice?.id) { _, _ in
            guard let text = remote.notice?.text else { return }
            withAnimation { toast = text }
            Task {
                try? await Task.sleep(for: .seconds(2.5))
                withAnimation { if toast == text { toast = nil } }
            }
        }
    }

    private var header: some View {
        HStack {
            Text("TV Hub").font(.title2.bold())
            Spacer()
            HStack(spacing: 6) {
                Circle().fill(statusColor).frame(width: 8, height: 8)
                Text(statusText).font(.subheadline).foregroundStyle(Theme.muted)
            }
            Menu {
                if let p = remote.pairing { Text("\(p.host):\(String(p.port))") }
                Button("Reconectar", systemImage: "arrow.clockwise") {
                    remote.disconnect(); remote.connect()
                }
                Button("Desvincular TV", systemImage: "link.badge.plus", role: .destructive) {
                    confirmUnpair = true
                }
            } label: {
                Image(systemName: "ellipsis.circle").font(.title3).padding(.leading, 8)
            }
        }
    }

    private var statusColor: Color {
        switch remote.status {
        case .online: Theme.online
        case .connecting: .orange
        case .offline: Theme.danger
        }
    }

    private var statusText: String {
        switch remote.status {
        case .online: "Conectado"
        case .connecting: "Conectando…"
        case .offline: "Sin conexión"
        }
    }

    @ViewBuilder private var toastView: some View {
        if let toast {
            Text(toast)
                .font(.callout)
                .padding(.horizontal, 16).padding(.vertical, 12)
                .background(.ultraThinMaterial, in: Capsule())
                .padding(.bottom, 70)
                .transition(.move(edge: .bottom).combined(with: .opacity))
        }
    }
}

struct AppsRow: View {
    @Environment(RemoteClient.self) private var remote

    var body: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 10), count: 2), spacing: 10) {
            ForEach(remote.apps) { app in
                Button {
                    Haptics.press()
                    remote.launch(app)
                } label: {
                    Text(app.name)
                        .font(.headline)
                        .foregroundStyle(.white)
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .background(Color(hex: app.color), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                }
                .buttonStyle(.plain)
            }
        }
    }
}

struct ControlPanel: View {
    @Environment(RemoteClient.self) private var remote

    var body: some View {
        VStack(spacing: 14) {
            DPadView()
                .frame(maxWidth: 300, maxHeight: 300)
                .aspectRatio(1, contentMode: .fit)
                .frame(maxHeight: .infinity)
            HStack(spacing: 10) {
                RemoteKey(symbol: "arrow.uturn.backward", label: "Atrás") { remote.press(.back) }
                RemoteKey(symbol: "house.fill", label: "Inicio") { remote.press(.home) }
                RemoteKey(symbol: "playpause.fill", label: "Play/Pausa") { remote.press(.playpause) }
            }
            HStack(spacing: 10) {
                RemoteKey(symbol: "speaker.minus.fill", label: "Volumen", repeats: true) { remote.volume(.down) }
                RemoteKey(symbol: remote.volume?.muted == true ? "speaker.slash.fill" : "speaker.wave.2.fill",
                          label: volumeLabel) { remote.volume(.mute) }
                RemoteKey(symbol: "speaker.plus.fill", label: "Volumen", repeats: true) { remote.volume(.up) }
            }
        }
    }

    private var volumeLabel: String {
        guard let v = remote.volume else { return "Silencio" }
        return v.muted ? "Silencio" : "\(v.percent)%"
    }
}

struct RemoteKey: View {
    let symbol: String
    let label: String
    var repeats = false
    let action: () -> Void

    var body: some View {
        VStack(spacing: 6) {
            Image(systemName: symbol).font(.title3)
            Text(label).font(.caption2).foregroundStyle(Theme.muted).lineLimit(1)
        }
        .frame(maxWidth: .infinity, minHeight: 64)
        .background(Theme.card, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
        .contentShape(Rectangle())
        .onPress(repeats: repeats) {
            Haptics.tap()
            action()
        }
        .accessibilityElement()
        .accessibilityLabel(label)
        .accessibilityAddTraits(.isButton)
        .accessibilityAction { action() }
    }
}

struct KeyboardSheet: View {
    @Environment(RemoteClient.self) private var remote
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @FocusState private var focused: Bool

    var body: some View {
        VStack(spacing: 12) {
            Text("Escribir en la TV").font(.headline)
            HStack {
                TextField("Buscar o escribir…", text: $text)
                    .focused($focused)
                    .submitLabel(.send)
                    .onSubmit(send)
                    .padding(12)
                    .background(Theme.card, in: RoundedRectangle(cornerRadius: 12))
                Button("Enviar", action: send).buttonStyle(.borderedProminent)
            }
            Button {
                remote.press(.backspace)
            } label: {
                Label("Borrar en la TV", systemImage: "delete.left")
            }
            .font(.subheadline)
        }
        .padding(20)
        .onAppear { focused = true }
    }

    private func send() {
        remote.type(text)
        text = ""
        dismiss()
    }
}
