import Foundation
import Security
import LocalAuthentication

/// Stores secrets locally in iOS Keychain, protected by the enrolled biometrics.
enum KeychainVault {
    static func savePassword(_ password: String, account: String) throws {
        try saveSecret(password, service: "pl.serverpluginmanager.sftp", account: account)
    }

    static func loadPassword(account: String, reason: String = "Odblokuj dane SFTP") throws -> String {
        try loadSecret(service: "pl.serverpluginmanager.sftp", account: account, reason: reason)
    }

    static func saveSecret(_ secret: String, service: String, account: String) throws {
        guard !secret.isEmpty else {
            throw NSError(domain: "ServerPluginManager", code: 10,
                          userInfo: [NSLocalizedDescriptionKey: "Wartość nie może być pusta."])
        }
        let data = Data(secret.utf8)
        var error: Unmanaged<CFError>?
        guard let access = SecAccessControlCreateWithFlags(
            nil,
            kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            .biometryCurrentSet,
            &error
        ) else {
            throw error!.takeRetainedValue() as Error
        }

        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
        SecItemDelete(query as CFDictionary)

        var add = query
        add[kSecValueData as String] = data
        add[kSecAttrAccessControl as String] = access
        let status = SecItemAdd(add as CFDictionary, nil)
        guard status == errSecSuccess else {
            throw NSError(domain: NSOSStatusErrorDomain, code: Int(status))
        }
    }

    static func loadSecret(
        service: String,
        account: String,
        reason: String = "Odblokuj zapisane dane serwera"
    ) throws -> String {
        let context = LAContext()
        context.localizedReason = reason
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
            kSecUseAuthenticationContext as String: context,
            kSecUseOperationPrompt as String: reason
        ]
        var result: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data,
              let value = String(data: data, encoding: .utf8) else {
            throw NSError(domain: NSOSStatusErrorDomain, code: Int(status))
        }
        return value
    }

    static func deletePassword(account: String) {
        deleteSecret(service: "pl.serverpluginmanager.sftp", account: account)
    }

    static func deleteSecret(service: String, account: String) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
        SecItemDelete(query as CFDictionary)
    }
}
