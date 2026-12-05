import SwiftUI
import UIKit

struct TrackpadPanel: View {
    @Environment(RemoteClient.self) private var remote

    var body: some View {
        VStack(spacing: 14) {
            TrackpadSurface(
                onMove: { remote.move(dx: $0 * 2.2, dy: $1 * 2.2) },
                onScroll: { remote.scroll(-$0 * 4) },
                onClick: { Haptics.tap(); remote.click() })
                .background(Theme.card, in: RoundedRectangle(cornerRadius: 20, style: .continuous))
                .overlay {
                    Text("Desliza para mover el puntero\nToca para hacer clic · dos dedos para desplazar")
                        .multilineTextAlignment(.center)
                        .font(.footnote)
                        .foregroundStyle(Theme.muted)
                        .allowsHitTesting(false)
                }
            HStack(spacing: 10) {
                RemoteKey(symbol: "arrow.uturn.backward", label: "Atrás") { remote.press(.back) }
                RemoteKey(symbol: "playpause.fill", label: "Play/Pausa") { remote.press(.playpause) }
                RemoteKey(symbol: "house.fill", label: "Inicio") { remote.press(.home) }
            }
        }
    }
}

/// Superficie táctil en UIKit: con un dedo mueve, con dos desplaza, y un toque corto es clic.
struct TrackpadSurface: UIViewRepresentable {
    var onMove: (Double, Double) -> Void
    var onScroll: (Double) -> Void
    var onClick: () -> Void

    func makeUIView(context: Context) -> PadView {
        let v = PadView()
        v.backgroundColor = .clear
        v.isMultipleTouchEnabled = true
        return v
    }

    func updateUIView(_ v: PadView, context: Context) {
        v.onMove = onMove
        v.onScroll = onScroll
        v.onClick = onClick
    }

    final class PadView: UIView {
        var onMove: ((Double, Double) -> Void)?
        var onScroll: ((Double) -> Void)?
        var onClick: (() -> Void)?

        private var last: CGPoint?
        private var moved: CGFloat = 0
        private var start = Date()
        private var maxFingers = 0

        override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
            let all = event?.allTouches?.filter { $0.view === self } ?? touches
            if last == nil { moved = 0; start = Date(); maxFingers = 0 }
            maxFingers = max(maxFingers, all.count)
            last = all.first?.location(in: self)
        }

        override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
            let all = event?.allTouches?.filter { $0.view === self && $0.phase != .ended } ?? touches
            guard let touch = all.first, let prev = last else { return }
            let p = touch.location(in: self)
            let dx = p.x - prev.x, dy = p.y - prev.y
            last = p
            moved += abs(dx) + abs(dy)
            if all.count >= 2 {
                onScroll?(Double(dy))
            } else {
                onMove?(Double(dx), Double(dy))
            }
        }

        override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
            let remaining = event?.allTouches?.filter {
                $0.view === self && $0.phase != .ended && $0.phase != .cancelled
            } ?? []
            if remaining.isEmpty {
                if maxFingers == 1, moved < 8, Date().timeIntervalSince(start) < 0.3 { onClick?() }
                last = nil
            } else {
                last = remaining.first?.location(in: self)
            }
        }

        override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
            last = nil
        }
    }
}
