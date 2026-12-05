import UIKit
import UniformTypeIdentifiers

/// Extensión de la hoja de compartir: manda el enlace a la TV con el emparejamiento de la app.
final class ShareViewController: UIViewController {
    private let card = UIView()
    private let label = UILabel()
    private let spinner = UIActivityIndicatorView(style: .medium)

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor.black.withAlphaComponent(0.35)
        card.backgroundColor = UIColor(white: 0.12, alpha: 1)
        card.layer.cornerRadius = 18
        label.textColor = .white
        label.font = .systemFont(ofSize: 16, weight: .semibold)
        label.numberOfLines = 0
        label.textAlignment = .center
        label.text = "Enviando a la TV…"
        spinner.color = .white
        spinner.startAnimating()
        let stack = UIStackView(arrangedSubviews: [spinner, label])
        stack.axis = .vertical
        stack.spacing = 12
        stack.alignment = .center
        stack.translatesAutoresizingMaskIntoConstraints = false
        card.translatesAutoresizingMaskIntoConstraints = false
        card.addSubview(stack)
        view.addSubview(card)
        NSLayoutConstraint.activate([
            card.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            card.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            card.widthAnchor.constraint(lessThanOrEqualToConstant: 300),
            card.leadingAnchor.constraint(greaterThanOrEqualTo: view.leadingAnchor, constant: 32),
            stack.topAnchor.constraint(equalTo: card.topAnchor, constant: 24),
            stack.bottomAnchor.constraint(equalTo: card.bottomAnchor, constant: -24),
            stack.leadingAnchor.constraint(equalTo: card.leadingAnchor, constant: 24),
            stack.trailingAnchor.constraint(equalTo: card.trailingAnchor, constant: -24),
        ])
        Task { await run() }
    }

    private func run() async {
        guard let pairing = PairingStore.load() else {
            return finish("Abre TV Hub y vincula la TV primero", ok: false)
        }
        guard let raw = await sharedLink() else {
            return finish("No encontré un enlace para enviar", ok: false)
        }
        do {
            try await send(raw, to: pairing)
            finish("Enviado a la TV ✓", ok: true)
        } catch let error as CastError {
            finish(error.message, ok: false)
        } catch {
            finish("No encuentro la TV. ¿Estás en el mismo wifi?", ok: false)
        }
    }

    private struct CastError: Error { let message: String }

    private func send(_ raw: String, to pairing: Pairing) async throws {
        var req = URLRequest(url: pairing.url("/api/cast"))
        req.httpMethod = "POST"
        req.timeoutInterval = 8
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["url": raw])
        let (data, resp) = try await URLSession.shared.data(for: req)
        guard let code = (resp as? HTTPURLResponse)?.statusCode else { throw CastError(message: "Respuesta inválida") }
        guard code == 200 else {
            let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String
            throw CastError(message: msg ?? (code == 403 ? "La TV rechazó la vinculación. Vuelve a vincular." : "La TV no respondió"))
        }
    }

    /// Primer enlace (o texto con enlace) de lo que se está compartiendo.
    private func sharedLink() async -> String? {
        let items = (extensionContext?.inputItems as? [NSExtensionItem]) ?? []
        for provider in items.flatMap({ $0.attachments ?? [] }) {
            for type in [UTType.url, UTType.plainText] where provider.hasItemConformingToTypeIdentifier(type.identifier) {
                if let text = await load(type, from: provider) { return text }
            }
        }
        return nil
    }

    private func load(_ type: UTType, from provider: NSItemProvider) async -> String? {
        await withCheckedContinuation { cont in
            provider.loadItem(forTypeIdentifier: type.identifier, options: nil) { item, _ in
                switch item {
                case let url as URL: cont.resume(returning: url.absoluteString)
                case let text as String: cont.resume(returning: text)
                default: cont.resume(returning: nil)
                }
            }
        }
    }

    private func finish(_ text: String, ok: Bool) {
        spinner.stopAnimating()
        label.text = text
        DispatchQueue.main.asyncAfter(deadline: .now() + (ok ? 0.9 : 2.2)) {
            self.extensionContext?.completeRequest(returningItems: nil)
        }
    }
}
