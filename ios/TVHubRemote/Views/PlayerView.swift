import SwiftUI

/// Barra de transporte: progreso, ±10 s, play/pausa, saltar intro, siguiente episodio y subtítulos.
struct PlayerPanel: View {
    @Environment(RemoteClient.self) private var remote
    @State private var scrubbing = false
    @State private var scrubTime: Double = 0

    var body: some View {
        VStack(spacing: 18) {
            progress
            transport
            HStack(spacing: 10) {
                RemoteKey(symbol: "forward.end.alt.fill", label: "Saltar intro") {
                    remote.control(.skip)
                }
                RemoteKey(symbol: "forward.end.fill", label: "Siguiente") {
                    remote.control(.next)
                }
                RemoteKey(symbol: subtitlesSymbol, label: "Subtítulos") {
                    remote.control(.subs)
                }
            }
            HStack(spacing: 10) {
                RemoteKey(symbol: "arrow.uturn.backward", label: "Atrás") { remote.press(.back) }
                RemoteKey(symbol: "speaker.minus.fill", label: "Volumen", repeats: true) { remote.volume(.down) }
                RemoteKey(symbol: "speaker.plus.fill", label: "Volumen", repeats: true) { remote.volume(.up) }
            }
            Spacer(minLength: 0)
        }
        // Mientras la pestaña está a la vista, pregunta a la TV cada segundo.
        .task {
            while !Task.isCancelled {
                if !scrubbing { remote.refreshMedia() }
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }

    private var media: MediaState? { remote.media }

    private var subtitlesSymbol: String {
        media?.subtitles == true ? "captions.bubble.fill" : "captions.bubble"
    }

    @ViewBuilder private var progress: some View {
        VStack(spacing: 6) {
            if let media, media.duration > 0 {
                Slider(
                    value: Binding(
                        get: { scrubbing ? scrubTime : min(media.time, media.duration) },
                        set: { scrubTime = $0 }),
                    in: 0...media.duration
                ) { editing in
                    if editing {
                        scrubTime = media.time
                        scrubbing = true
                    } else {
                        scrubbing = false
                        Haptics.tap()
                        remote.seek(to: scrubTime)
                    }
                }
                HStack {
                    Text(format(scrubbing ? scrubTime : media.time))
                    Spacer()
                    Text("-" + format(max(0, media.duration - (scrubbing ? scrubTime : media.time))))
                }
                .font(.caption.monospacedDigit())
                .foregroundStyle(Theme.muted)
            } else {
                Text(media == nil ? "No hay nada reproduciéndose en la TV" : "En vivo")
                    .font(.subheadline)
                    .foregroundStyle(Theme.muted)
                    .frame(maxWidth: .infinity, minHeight: 52)
            }
        }
        .padding(.horizontal, 4)
    }

    private var transport: some View {
        HStack(spacing: 22) {
            circle("gobackward.10", size: 64) { remote.seek(by: -10) }
                .accessibilityLabel("Retroceder 10 segundos")
            circle(media?.playing == true ? "pause.fill" : "play.fill", size: 88, filled: true) {
                remote.control(.playpause)
            }
            .accessibilityLabel(media?.playing == true ? "Pausa" : "Reproducir")
            circle("goforward.10", size: 64) { remote.seek(by: 10) }
                .accessibilityLabel("Adelantar 10 segundos")
        }
        .frame(maxWidth: .infinity)
    }

    private func circle(_ symbol: String, size: CGFloat, filled: Bool = false,
                        action: @escaping () -> Void) -> some View {
        Image(systemName: symbol)
            .font(.system(size: size * 0.36, weight: .semibold))
            .foregroundStyle(filled ? Color.black : .white)
            .frame(width: size, height: size)
            .background(Circle().fill(filled ? Color.white : Theme.card))
            .contentShape(Circle())
            .onPress {
                Haptics.press()
                action()
            }
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { action() }
    }

    private func format(_ seconds: Double) -> String {
        let s = Int(seconds.rounded(.down))
        let h = s / 3600, m = (s % 3600) / 60, sec = s % 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, sec) : String(format: "%d:%02d", m, sec)
    }
}
