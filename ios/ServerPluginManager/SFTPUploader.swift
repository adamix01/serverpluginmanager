import Foundation

private final class BlockRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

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

    static func upload(_ file: URL, _ base: String, _ id: String, _ token: String) async throws {
        func issue(_ text: String) -> NSError {
            NSError(domain: "Upload", code: 1, userInfo: [NSLocalizedDescriptionKey: text])
        }
        let name = file.lastPathComponent
        guard name.range(of: #"^[a-zA-Z0-9][a-zA-Z0-9_.-]*[.]jar$"#, options: .regularExpression) != nil else {
            throw issue("Wybierz .jar z prostą nazwą bez spacji.")
        }
        let scoped = file.startAccessingSecurityScopedResource()
        defer { if scoped { file.stopAccessingSecurityScopedResource() } }
        let handle = try FileHandle(forReadingFrom: file)
        defer { try? handle.close() }
        guard let data = try handle.read(upToCount: 10000001), data.count <= 10000000,
              data.starts(with: [80,75,3,4]) else { throw issue("Sprawdź format JAR i limit 10 MB.") }
        let state = try await status(baseURL: base, serverIdentifier: id, token: token)
        guard state.lowercased() == "offline" else { throw issue("Zatrzymaj serwer przed wysłaniem.") }
        _ = try await request(baseURL: base, serverIdentifier: id, pathSuffix: "/files/write?file=%2Fplugins%2F" + name, token: token, method: "POST", binary: data)
    }

    private static func request(
        baseURL: String,
        serverIdentifier: String,
        pathSuffix: String,
        token: String,
        method: String,
        body: [String: String]? = nil, binary: Data? = nil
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

        if let binary {
            request.httpBody = binary
            request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            request.timeoutInterval = 90
        }
        let session = URLSession(configuration: .ephemeral)
        defer { session.finishTasksAndInvalidate() }
        let (data, response) = try await session.data(for: request, delegate: BlockRedirect())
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
