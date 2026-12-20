import SwiftUI
import UIKit
import UniformTypeIdentifiers

private let apiKeychainService = "pl.serverpluginmanager.control-api"

struct ContentView: View {
    @State private var host = ""
    @State private var port = "2022"
    @State private var username = ""
    @State private var password = ""
    @State private var remoteDirectory = "/plugins"
    @State private var accountID = ""
    @State private var rememberPassword = true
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
                Section("Połączenie SFTP") {
                    TextField("Host", text: $host).textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("Port", text: $port).keyboardType(.numberPad)
                    TextField("Login SFTP", text: $username).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Hasło SFTP", text: $password)
                    TextField("Folder pluginów", text: $remoteDirectory)
                    Toggle("Zapamiętaj hasło w pęku kluczy iOS", isOn: $rememberPassword)
                    Button("Zapisz hasło z Face ID / Touch ID") { savePassword() }
                        .disabled(password.isEmpty || host.isEmpty || username.isEmpty)
                }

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
                    Button("Wgraj plugin") { upload() }
                        .disabled(selectedFile == nil)
                    Text("Wysyłanie SFTP z iPhone'a jest w tej wersji prototypu wyłączone do czasu wdrożenia i sprawdzenia bezpiecznego przypinania klucza SSH.")
                        .font(.footnote).foregroundStyle(.secondary)
                }

                Section("Status aplikacji") { Text(status).font(.footnote) }
            }
            .navigationTitle("ServerPlugin Manager")
            .fileImporter(isPresented: $showImporter, allowedContentTypes: [.data], allowsMultipleSelection: false) { result in
                switch result {
                case .success(let urls): selectedFile = urls.first
                case .failure(let error): status = error.localizedDescription
                }
            }
            .onChange(of: host + "|" + port + "|" + username) { _, value in
                accountID = value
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

    private func savePassword() {
        accountID = host.lowercased() + "|" + port + "|" + username
        do {
            try KeychainVault.savePassword(password, account: accountID)
            password = ""
            status = "Hasło SFTP zapisane w iOS Keychain i chronione biometrią."
        } catch {
            status = "Nie udało się zapisać hasła: \(error.localizedDescription)"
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
        guard let file = selectedFile else { return }
        status = "Przygotowanie wysyłania…"
        Task {
            do {
                let secret: String
                if !password.isEmpty {
                    secret = password
                } else {
                    let key = host.lowercased() + "|" + port + "|" + username
                    secret = try KeychainVault.loadPassword(account: key)
                }
                try await SFTPUploader.upload(
                    fileURL: file,
                    host: host,
                    port: Int(port) ?? 2022,
                    username: username,
                    password: secret,
                    remoteDirectory: remoteDirectory
                )
            } catch {
                status = error.localizedDescription
            }
        }
    }
}
