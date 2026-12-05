import SwiftUI

/// Cruceta circular: cuatro zonas de dirección y OK en el centro. Las flechas se repiten al mantener.
struct DPadView: View {
    @Environment(RemoteClient.self) private var remote

    var body: some View {
        GeometryReader { geo in
            let size = min(geo.size.width, geo.size.height)
            let ok = size * 0.38
            ZStack {
                Circle().fill(Theme.card)
                arrow("chevron.up", .up).offset(y: -size * 0.33)
                arrow("chevron.down", .down).offset(y: size * 0.33)
                arrow("chevron.left", .left).offset(x: -size * 0.33)
                arrow("chevron.right", .right).offset(x: size * 0.33)
                Circle()
                    .fill(Theme.card2)
                    .frame(width: ok, height: ok)
                    .overlay(Text("OK").font(.title3.bold()))
                    .onPress {
                        Haptics.press()
                        remote.press(.ok)
                    }
                    .accessibilityElement()
                    .accessibilityLabel("OK")
                    .accessibilityAddTraits(.isButton)
                    .accessibilityAction { remote.press(.ok) }
            }
            .frame(width: size, height: size)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private func arrow(_ symbol: String, _ key: Key) -> some View {
        Image(systemName: symbol)
            .font(.title.weight(.semibold))
            .foregroundStyle(.white.opacity(0.9))
            .frame(width: 84, height: 84)
            .contentShape(Rectangle())
            .onPress(repeats: true) {
                Haptics.tick()
                remote.press(key)
            }
            .accessibilityElement()
            .accessibilityLabel(key.rawValue)
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { remote.press(key) }
    }
}
