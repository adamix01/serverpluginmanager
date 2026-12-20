import SwiftUI
import UIKit
import UniformTypeIdentifiers

private let apiKeychainService = "pl.serverpluginmanager.control-api"

struct ContentView: View {
    @State private var confirmUpload = false
    @State private var uploading = false
    @State private var selectedFile: URL?
    @State private var showImporter = false

    @AppStorage("controlApiBaseURL") private var apiBaseURL = "https://dash.icehost.pl"
    @AppStorage("controlApiServerID") private var apiServerID = ""
    @State private var apiToken = ""
    @State private var serverStatus = "Nie sprawdzono"
    @State private var pendingPower: String?
    @State private var showPowerConfirmation = false

    @State private var status = "Wprowadź dane serwera. Klucze API i hasła nie są wysyłane do czatu."
    @State private var showPanelInfo = false

    private var apiAccount: String {
        apiBaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ ")).lowercased()
            + "|" + apiServerID.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("API zarządzania serwerem") {
                    TextField("Adres panelu / API", text: $apiBaseURL)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                        .keyboardType(.URL)
                    TextField("ID serwera (z adresu panelu)", text: $apiServerID)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Klucz API serwera", text: $apiToken)
                    Button("Zapisz klucz API z Face ID / Touch ID") { saveApiToken() }
                        .disabled(apiToken.isEmpty || apiServerID.isEmpty)
                    Button("Testuj API i sprawdź status") { refreshServerStatus() }
                    Text("Status: \(serverStatus)").font(.footnote)
                    Text("Obsługiwany tryb: Pterodactyl Client API. Domyślny adres panelu można zmienić, jeśli IceHost podał inny.")
                        .font(.footnote).foregroundStyle(.secondary)
                }

                Section("Sterowanie serwerem") {
                    Button("START") { askPowerConfirmation("start") }
                    Button("STOP", role: .destructive) { askPowerConfirmation("stop") }
                    Button("RESTART") { askPowerConfirmation("restart") }
                    Text("Każde polecenie wymaga potwierdzenia. Klucz API jest pobierany z pęku kluczy i odblokowywany biometrią.")
                        .font(.footnote).foregroundStyle(.secondary)
                }

                Section("Plugin") {
                    Button("Wybierz plik .jar") { showImporter = true }
                    if let selectedFile {
                        Text(selectedFile.lastPathComponent).font(.footnote)
                    }
                    Button("Wgraj do /plugins") { confirmUpload = true }
                        .disabled(selectedFile == nil || uploading)
                        .confirmationDialog("Serwer musi być wyłączony. Plik o tej samej nazwie zostanie zastąpiony.", isPresented: $confirmUpload, titleVisibility: .visible) {
                            Button("Wyślij plik", role: .destructive) { upload() }
                        }
                    Text("Przesyłanie przez API panelu wymaga prawa zapisu plików. Limit 10 MB.").font(.footnote)
                }

                Section("Status aplikacji") { Text(status).font(.footnote) }
            }
            .disabled(uploading)
            .navigationTitle("ServerPlugin Manager")
            .fileImporter(isPresented: $showImporter, allowedContentTypes: [.data], allowsMultipleSelection: false) { result in
                switch result {
                case .success(let urls): selectedFile = urls.first
                case .failure(let error): status = error.localizedDescription
                }
            }
            .confirmationDialog("Potwierdź sterowanie serwerem", isPresented: $showPowerConfirmation, titleVisibility: .visible) {
                if pendingPower == "start" {
                    Button("Uruchom serwer") { sendPower("start") }
                } else if pendingPower == "stop" {
                    Button("Zatrzymaj serwer", role: .destructive) { sendPower("stop") }
                } else if pendingPower == "restart" {
                    Button("Zrestartuj serwer", role: .destructive) { sendPower("restart") }
                }
                Button("Anuluj", role: .cancel) { pendingPower = nil }
            } message: {
                Text("Ta czynność zostanie wysłana do API hostingu.")
            }
            .alert("IceHost", isPresented: $showPanelInfo) {
                Button("OK", role: .cancel) { }
            } message: {
                Text("Otwórz zakładkę Konsola w panelu IceHost i wykonaj wybraną akcję ręcznie.")
            }
        }
    }

    private func saveApiToken() {
        do {
            try validateApiSettings()
            try KeychainVault.saveSecret(apiToken, service: apiKeychainService, account: apiAccount)
            apiToken = ""
            status = "Klucz API zapisany w iOS Keychain i chroniony Face ID / Touch ID."
        } catch {
            status = "Nie udało się zapisać klucza API: \(error.localizedDescription)"
        }
    }

    private func validateApiSettings() throws {
        guard let url = URL(string: apiBaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))),
              url.scheme == "https", url.host != nil else {
            throw NSError(domain: "ServerPluginManager", code: 30,
                          userInfo: [NSLocalizedDescriptionKey: "Adres API musi być poprawnym adresem HTTPS."])
        }
        let allowedID = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")
        guard !apiServerID.isEmpty,
              apiServerID.unicodeScalars.allSatisfy({ allowedID.contains($0) }) else {
            throw NSError(domain: "ServerPluginManager", code: 31,
                          userInfo: [NSLocalizedDescriptionKey: "Wpisz ID serwera z adresu panelu (bez ukośników)."])
        }
    }

    private func apiTokenForRequest() throws -> String {
        if !apiToken.isEmpty { return apiToken }
        try validateApiSettings()
        return try KeychainVault.loadSecret(
            service: apiKeychainService,
            account: apiAccount,
            reason: "Odblokuj klucz API serwera"
        )
    }

    private func refreshServerStatus() {
        do {
            try validateApiSettings()
            let token = try apiTokenForRequest()
            status = "Łączenie z API…"
            Task {
                do {
                    let state = try await ServerAPIClient.status(
                        baseURL: apiBaseURL,
                        serverIdentifier: apiServerID,
                        token: token
                    )
                    await MainActor.run {
                        serverStatus = state
                        status = "Połączenie z API działa."
                    }
                } catch {
                    await MainActor.run {
                        serverStatus = "Błąd odczytu"
                        status = error.localizedDescription
                    }
                }
            }
        } catch {
            status = error.localizedDescription
        }
    }

    private func askPowerConfirmation(_ action: String) {
        do {
            try validateApiSettings()
            pendingPower = action
            showPowerConfirmation = true
        } catch {
            status = error.localizedDescription
        }
    }

    private func sendPower(_ action: String) {
        pendingPower = nil
        do {
            let token = try apiTokenForRequest()
            status = "Wysyłanie polecenia \(action.uppercased())…"
            Task {
                do {
                    try await ServerAPIClient.power(
                        baseURL: apiBaseURL,
                        serverIdentifier: apiServerID,
                        token: token,
                        signal: action
                    )
                    await MainActor.run {
                        status = "API przyjęło polecenie \(action.uppercased())."
                        serverStatus = "Odśwież status, aby sprawdzić wynik."
                    }
                } catch {
                    await MainActor.run {
                        status = "Błąd sterowania: \(error.localizedDescription)"
                    }
                }
            }
        } catch {
            status = error.localizedDescription
        }
    }

    private func upload() {
        guard let file = selectedFile, !uploading else { return }
        do {
            try validateApiSettings()
            let token = try apiTokenForRequest()
            let base = apiBaseURL, id = apiServerID
            uploading = true
            status = "Sprawdzam stan serwera…"
            Task {
                defer { uploading = false }
                do {
                    try await ServerAPIClient.upload(file, base, id, token)
                    status = "Wgrano do /plugins/\(file.lastPathComponent)"
                    selectedFile = nil
                } catch { status = error.localizedDescription }
            }
        } catch { status = error.localizedDescription }
    }
}
