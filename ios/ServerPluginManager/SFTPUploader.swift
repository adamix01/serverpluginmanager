import Foundation

/// Uploads a selected .jar file to the SFTP root's plugins folder.
/// The user must pin/verify the SSH host key before enabling a production build.
/// This implementation deliberately does not use `.acceptAny` because that would
/// disable SSH host identity verification and could expose the saved password.
struct SFTPUploader {
    static func upload(
        fileURL: URL,
        host: String,
        port: Int,
        username: String,
        password: String,
        remoteDirectory: String
    ) async throws {
        guard fileURL.pathExtension.lowercased() == "jar" else {
            throw NSError(domain: "ServerPluginManager", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "Wybierz plik .jar."])
        }
        // TODO(security): configure SwiftSFTP's strict known-hosts / pinned-key
        // acceptance with the fingerprint confirmed by the user from IceHost.
        // The upload is intentionally blocked until this is implemented.
        throw NSError(domain: "ServerPluginManager", code: 2,
                      userInfo: [NSLocalizedDescriptionKey:
                        "Wysyłanie z iPhone'a jest zablokowane do czasu dodania i sprawdzenia odcisku klucza SSH serwera. Nie używamy niezabezpieczonego trybu acceptAny."])
    }
}

/// Pterodactyl-compatible server power and status API.
enum ServerAPIClient {
    static func status(baseURL: String, serverIdentifier: String, token: String) async throws -> String {
        let data = try await request(
            baseURL: baseURL,
            serverIdentifier: serverIdentifier,
            pathSuffix: "/resources",
            token: token,
            method: "GET"
        )
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        let attributes = root?["attributes"] as? [String: Any]
        return (attributes?["current_state"] as? String)
            ?? (attributes?["state"] as? String)
            ?? "Otrzymano odpowiedź API"
    }

    static func power(baseURL: String, serverIdentifier: String, token: String, signal: String) async throws {
        guard ["start", "stop", "restart"].contains(signal) else {
            throw NSError(domain: "ServerPluginManager", code: 20,
                          userInfo: [NSLocalizedDescriptionKey: "Nieobsługiwana akcja serwera."])
        }
        _ = try await request(
            baseURL: baseURL,
            serverIdentifier: serverIdentifier,
            pathSuffix: "/power",
            token: token,
            method: "POST",
            body: ["signal": signal]
        )
    }

    private static func request(
        baseURL: String,
        serverIdentifier: String,
        pathSuffix: String,
        token: String,
        method: String,
        body: [String: String]? = nil
    ) async throws -> Data {
        let cleanedBase = baseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        guard let base = URL(string: cleanedBase), base.scheme == "https", base.host != nil else {
            throw NSError(domain: "ServerPluginManager", code: 21,
                          userInfo: [NSLocalizedDescriptionKey: "Adres API musi być poprawnym adresem HTTPS."])
        }
        let allowedID = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")
        guard !serverIdentifier.isEmpty,
              serverIdentifier.unicodeScalars.allSatisfy({ allowedID.contains($0) }),
              !token.isEmpty else {
            throw NSError(domain: "ServerPluginManager", code: 22,
                          userInfo: [NSLocalizedDescriptionKey: "Wpisz poprawne ID serwera i klucz API."])
        }
        guard let url = URL(string: "/api/client/servers/\(serverIdentifier)\(pathSuffix)", relativeTo: base)?.absoluteURL else {
            throw NSError(domain: "ServerPluginManager", code: 23,
                          userInfo: [NSLocalizedDescriptionKey: "Nie udało się utworzyć adresu API."])
        }

        var request = URLRequest(url: url)
        request.httpMethod = method
        request.timeoutInterval = 20
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let body {
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }

        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw NSError(domain: "ServerPluginManager", code: 24,
                          userInfo: [NSLocalizedDescriptionKey: "Nieprawidłowa odpowiedź serwera API."])
        }
        guard (200...299).contains(http.statusCode) else {
            var detail = ""
            if let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let errors = root["errors"] as? [[String: Any]],
               let first = errors.first,
               let message = first["detail"] as? String {
                detail = " — \(message)"
            }
            throw NSError(domain: "ServerPluginManager", code: http.statusCode,
                          userInfo: [NSLocalizedDescriptionKey: "API zwróciło HTTP \(http.statusCode)\(detail). Sprawdź adres panelu, ID serwera, rodzaj klucza i uprawnienia."])
        }
        return data
    }
}
