import SwiftUI
import UIKit

enum Theme {
    static let background = Color(red: 0.06, green: 0.07, blue: 0.09)
    static let card = Color(red: 0.12, green: 0.13, blue: 0.17)
    static let card2 = Color(red: 0.17, green: 0.19, blue: 0.24)
    static let muted = Color(red: 0.54, green: 0.58, blue: 0.65)
    static let accent = Color(red: 0.31, green: 0.55, blue: 1.0)
    static let online = Color(red: 0.25, green: 0.82, blue: 0.47)
    static let danger = Color(red: 1.0, green: 0.36, blue: 0.36)
}

extension Color {
    /// "#rrggbb" del servidor; gris si viene mal.
    init(hex: String) {
        let s = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
        guard s.count == 6, let v = UInt32(s, radix: 16) else { self = Theme.card2; return }
        self.init(red: Double((v >> 16) & 0xff) / 255, green: Double((v >> 8) & 0xff) / 255,
                  blue: Double(v & 0xff) / 255)
    }
}

@MainActor
enum Haptics {
    private static let light = UIImpactFeedbackGenerator(style: .light)
    private static let medium = UIImpactFeedbackGenerator(style: .medium)
    private static let selection = UISelectionFeedbackGenerator()

    static func tap() { light.impactOccurred() }
    static func press() { medium.impactOccurred() }
    static func tick() { selection.selectionChanged() }
}

/// Botón que actúa al tocar (no al soltar), como un control remoto, y repite si se mantiene.
struct RemoteButtonStyle: ButtonStyle {
    var background: Color = Theme.card
    var shape: AnyShape = AnyShape(RoundedRectangle(cornerRadius: 16, style: .continuous))

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(shape.fill(configuration.isPressed ? Theme.card2 : background))
            .scaleEffect(configuration.isPressed ? 0.96 : 1)
            .animation(.easeOut(duration: 0.08), value: configuration.isPressed)
    }
}

struct PressRepeat: ViewModifier {
    let repeats: Bool
    let action: () -> Void
    @State private var pressed = false
    @State private var timer: Task<Void, Never>?

    func body(content: Content) -> some View {
        content
            .opacity(pressed ? 0.75 : 1)
            .scaleEffect(pressed ? 0.95 : 1)
            .animation(.easeOut(duration: 0.08), value: pressed)
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { _ in
                        guard !pressed else { return }
                        pressed = true
                        action()
                        guard repeats else { return }
                        timer = Task { @MainActor in
                            try? await Task.sleep(for: .milliseconds(450))
                            while !Task.isCancelled {
                                action()
                                try? await Task.sleep(for: .milliseconds(120))
                            }
                        }
                    }
                    .onEnded { _ in
                        pressed = false
                        timer?.cancel()
                        timer = nil
                    }
            )
    }
}

extension View {
    /// Acción al tocar; con `repeats`, se repite mientras se mantiene presionado.
    func onPress(repeats: Bool = false, _ action: @escaping () -> Void) -> some View {
        modifier(PressRepeat(repeats: repeats, action: action))
    }
}
