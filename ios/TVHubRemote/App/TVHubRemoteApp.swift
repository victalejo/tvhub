import SwiftUI

@main
struct TVHubRemoteApp: App {
    @State private var remote: RemoteClient

    init() {
        PairingStore.migrate()
        _remote = State(initialValue: RemoteClient())
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(remote)
                .preferredColorScheme(.dark)
                .tint(Theme.accent)
        }
    }
}

struct RootView: View {
    @Environment(RemoteClient.self) private var remote
    @Environment(\.scenePhase) private var phase

    var body: some View {
        Group {
            if remote.pairing == nil {
                PairingView()
            } else {
                RemoteView()
            }
        }
        .onChange(of: phase) { _, new in
            // Al volver a la app, reconecta enseguida; en segundo plano, suelta el socket.
            if new == .active { remote.connect() } else if new == .background { remote.disconnect() }
        }
    }
}
