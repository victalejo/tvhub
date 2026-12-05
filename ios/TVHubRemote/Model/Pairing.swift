import CryptoKit
import Foundation

/// Datos para hablar con un TV Hub: dónde está y la sesión derivada de la llave de vinculación.
struct Pairing: Codable, Equatable, Sendable {
    var host: String
    var port: Int
    var session: String

    var baseURL: URL { URL(string: "http://\(hostForURL):\(port)")! }

    private var hostForURL: String { host.contains(":") ? "[\(host)]" : host }

    var origin: String { "http://\(hostForURL):\(port)" }

    func url(_ path: String) -> URL {
        var c = URLComponents(url: baseURL, resolvingAgainstBaseURL: false)!
        c.path = path
        c.queryItems = [URLQueryItem(name: "s", value: session)]
        return c.url!
    }

    func webSocketURL() -> URL {
        var c = URLComponents(url: url("/ws"), resolvingAgainstBaseURL: false)!
        c.scheme = "ws"
        return c.url!
    }

    /// Igual que `_session_value` del servidor: HMAC-SHA256(token, "tvhub-remote-session-v1") en hex.
    static func session(forToken token: String) -> String {
        let key = SymmetricKey(data: Data(token.utf8))
        let mac = HMAC<SHA256>.authenticationCode(for: Data("tvhub-remote-session-v1".utf8), using: key)
        return mac.map { String(format: "%02x", $0) }.joined()
    }

    enum ParseError: LocalizedError {
        case notALink
        var errorDescription: String? {
            "No es un enlace de TV Hub. Debe verse como http://192.168.0.28:8095/p/…"
        }
    }

    /// Acepta el enlace que imprime `tvhub-setup` (…/p/<llave>) o uno ya vinculado (…/remote?s=<sesión>).
    static func parse(_ raw: String) throws -> Pairing {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let comps = URLComponents(string: text),
              comps.scheme == "http" || comps.scheme == "https",
              let host = comps.host, !host.isEmpty else { throw ParseError.notALink }
        let port = comps.port ?? 8095
        let parts = comps.path.split(separator: "/")
        if parts.count == 2, parts[0] == "p", parts[1].count >= 8 {
            return Pairing(host: host, port: port, session: session(forToken: String(parts[1])))
        }
        if comps.path == "/remote",
           let s = comps.queryItems?.first(where: { $0.name == "s" })?.value, s.count == 64 {
            return Pairing(host: host, port: port, session: s)
        }
        throw ParseError.notALink
    }
}
