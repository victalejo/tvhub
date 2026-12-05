import Foundation
import Security

/// Guarda la vinculación en el llavero (la sesión da control de la TV: no va en UserDefaults).
enum PairingStore {
    private static let service = "com.victalejo.tvhubremote"
    private static let account = "pairing"
    /// Grupo compartido con la extensión de compartir (ver entitlements en project.yml).
    private static let group = "L6WGLNT9XZ.com.victalejo.tvhubremote.shared"

    static func load() -> Pairing? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var out: AnyObject?
        guard SecItemCopyMatching(query as CFDictionary, &out) == errSecSuccess,
              let data = out as? Data else { return nil }
        return try? JSONDecoder().decode(Pairing.self, from: data)
    }

    /// Pasa una vinculación guardada por una versión anterior al grupo que ve la extensión.
    static func migrate() {
        if let pairing = load() { save(pairing) }
    }

    static func save(_ pairing: Pairing) {
        clear()
        guard let data = try? JSONEncoder().encode(pairing) else { return }
        let item: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrAccessGroup as String: group,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
            kSecValueData as String: data,
        ]
        SecItemAdd(item as CFDictionary, nil)
    }

    static func clear() {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(query as CFDictionary)
    }
}
