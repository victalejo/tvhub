import Foundation
import Observation

struct TVApp: Decodable, Identifiable, Hashable, Sendable {
    let id: String
    let name: String
    let color: String
}

struct Volume: Equatable, Sendable {
    var percent: Int
    var muted: Bool
}

enum Key: String, Sendable {
    case up, down, left, right, ok, back, home, playpause, rewind, forward, info, menu, backspace, enter
}

enum VolumeChange: String, Sendable { case up, down, mute }

/// Conexión con el servidor del TV Hub: el mismo WebSocket (/ws) y la misma API que usa el control web.
@MainActor
@Observable
final class RemoteClient {
    enum Status: Equatable { case offline, connecting, online }

    private(set) var pairing: Pairing? = PairingStore.load()
    private(set) var status: Status = .offline
    private(set) var apps: [TVApp] = []
    private(set) var volume: Volume?
    /// Último aviso para mostrar (error de la TV, sin conexión…). Cambia el id en cada aviso.
    private(set) var notice: (id: UUID, text: String)?

    private let session: URLSession = {
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 6
        cfg.waitsForConnectivity = false
        return URLSession(configuration: cfg)
    }()
    private var socket: URLSessionWebSocketTask?
    private var generation = 0
    private var retry = 0
    private var reconnectTask: Task<Void, Never>?
    private var pendingMove = (dx: 0.0, dy: 0.0)
    private var moveScheduled = false

    // MARK: Vinculación

    /// Comprueba el enlace contra la TV antes de guardarlo.
    func pair(with link: String) async throws {
        let candidate = try Pairing.parse(link)
        var req = URLRequest(url: candidate.url("/api/apps"))
        req.timeoutInterval = 6
        let (data, resp): (Data, URLResponse)
        do {
            (data, resp) = try await session.data(for: req)
        } catch {
            throw PairError.unreachable(candidate.host)
        }
        guard let http = resp as? HTTPURLResponse else { throw PairError.unreachable(candidate.host) }
        guard http.statusCode == 200 else { throw PairError.rejected }
        apps = (try? JSONDecoder().decode(AppsResponse.self, from: data))?.apps ?? []
        PairingStore.save(candidate)
        pairing = candidate
        connect()
    }

    func unpair() {
        disconnect()
        PairingStore.clear()
        pairing = nil
        apps = []
        volume = nil
    }

    enum PairError: LocalizedError {
        case unreachable(String), rejected
        var errorDescription: String? {
            switch self {
            case .unreachable(let host):
                "No encuentro la TV en \(host). Revisa que el iPhone esté en el mismo wifi y que la app tenga permiso de Red local."
            case .rejected:
                "La TV rechazó el enlace. Vuelve a generarlo con tvhub-setup en la Pi."
            }
        }
    }

    // MARK: Conexión

    func connect() {
        guard let pairing, socket == nil else { return }
        reconnectTask?.cancel()
        generation += 1
        let gen = generation
        status = .connecting
        var req = URLRequest(url: pairing.webSocketURL())
        // El servidor solo acepta el WebSocket desde su mismo origen.
        req.setValue(pairing.origin, forHTTPHeaderField: "Origin")
        let task = session.webSocketTask(with: req)
        socket = task
        task.resume()
        Task { await receive(task, gen: gen) }
        if apps.isEmpty { Task { await loadApps() } }
    }

    func disconnect() {
        reconnectTask?.cancel()
        generation += 1
        socket?.cancel(with: .goingAway, reason: nil)
        socket = nil
        status = .offline
    }

    private func receive(_ task: URLSessionWebSocketTask, gen: Int) async {
        while gen == generation {
            do {
                let msg = try await task.receive()
                guard gen == generation else { return }
                if status != .online { status = .online; retry = 0 }
                if case .string(let text) = msg { handle(text) }
            } catch {
                guard gen == generation else { return }
                socket = nil
                status = .offline
                scheduleReconnect()
                return
            }
        }
    }

    private func scheduleReconnect() {
        let delay = min(pow(2.0, Double(retry)), 8.0)
        retry += 1
        reconnectTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(delay))
            guard !Task.isCancelled else { return }
            self?.connect()
        }
    }

    private func handle(_ text: String) {
        guard let data = text.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
        if let err = obj["error"] as? String { show(err) }
        if let v = obj["volume"] as? [String: Any],
           let percent = v["percent"] as? Int, let muted = v["muted"] as? Bool {
            volume = Volume(percent: percent, muted: muted)
        }
    }

    private func loadApps() async {
        guard let pairing else { return }
        guard let (data, resp) = try? await session.data(from: pairing.url("/api/apps")),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let decoded = try? JSONDecoder().decode(AppsResponse.self, from: data) else { return }
        apps = decoded.apps
    }

    private struct AppsResponse: Decodable { let apps: [TVApp] }

    func show(_ text: String) { notice = (UUID(), text) }

    // MARK: Comandos (mismo formato que el control web)

    private func send(_ msg: [String: Any]) {
        guard let socket, status == .online,
              let data = try? JSONSerialization.data(withJSONObject: msg),
              let text = String(data: data, encoding: .utf8) else {
            if pairing != nil { show("Sin conexión con la TV") }
            connect()
            return
        }
        socket.send(.string(text)) { _ in }
    }

    func press(_ key: Key) { send(["t": "key", "k": key.rawValue]) }
    func launch(_ app: TVApp) { send(["t": "app", "id": app.id]) }
    func volume(_ change: VolumeChange) { send(["t": "vol", "d": change.rawValue]) }
    func click() { send(["t": "click"]) }
    func scroll(_ dy: Double) { send(["t": "scroll", "dy": Int(dy.rounded())]) }

    func type(_ text: String) {
        if !text.isEmpty { send(["t": "text", "s": text]) }
        press(.enter)
    }

    /// Junta los movimientos del dedo y manda uno por cuadro (~60 por segundo como mucho).
    func move(dx: Double, dy: Double) {
        pendingMove.dx += dx
        pendingMove.dy += dy
        guard !moveScheduled else { return }
        moveScheduled = true
        Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(16))
            self?.flushMove()
        }
    }

    private func flushMove() {
        moveScheduled = false
        let dx = Int(pendingMove.dx.rounded()), dy = Int(pendingMove.dy.rounded())
        pendingMove = (0, 0)
        if dx != 0 || dy != 0 { send(["t": "move", "dx": dx, "dy": dy]) }
    }
}
