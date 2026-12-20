from __future__ import annotations

import base64
import hashlib
import json
import os
import posixpath
import socket
import threading
import webbrowser
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import keyring
import paramiko
from version import VERSION

APP_NAME = "ServerPluginManager"
SERVICE_NAME = "ServerPluginManager/SFTP"
API_SERVICE_NAME = "ServerPluginManager/ControlAPI"
PANEL_URL = "https://dash.icehost.pl"
APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
CONFIG_FILE = APP_DIR / "config.json"
HOSTKEY_FILE = APP_DIR / "known_hosts.json"


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path: Path, data):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def fingerprint(key) -> str:
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


class ServerPluginManager:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("ServerPlugin Manager — IceHost")
        self.busy = False
        self.upgrading = False
        self.config = load_json(CONFIG_FILE, {})
        self.hostkeys = load_json(HOSTKEY_FILE, {})
        self.plugin_path = tk.StringVar()
        self.host = tk.StringVar(value=self.config.get("host", ""))
        self.port = tk.StringVar(value=str(self.config.get("port", 2022)))
        self.username = tk.StringVar(value=self.config.get("username", ""))
        self.remote_dir = tk.StringVar(value=self.config.get("remote_dir", "plugins"))
        self.password = tk.StringVar()
        self.remember = tk.BooleanVar(value=True)
        self.api_base_url = tk.StringVar(
            value=self.config.get("api_base_url", PANEL_URL)
        )
        self.server_identifier = tk.StringVar(
            value=self.config.get("server_identifier", "")
        )
        self.api_token = tk.StringVar()
        self.remember_api = tk.BooleanVar(value=True)
        self.server_status = tk.StringVar(value="Status serwera: nie sprawdzono")
        self.api_verified_identity = None
        self.status = tk.StringVar(
            value="Gotowe. Wybierz serwer, pluginy lub aktualizacje."
        )
        self._build_ui()

    def _build_ui(self):
        scale = max(1, self.root.winfo_fpixels("1i") / 96)
        self.px = lambda size: round(size * scale)
        width = min(self.px(814), self.root.winfo_screenwidth() - 32)
        height = min(self.px(652), self.root.winfo_screenheight() - 90)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(width, self.px(690)), min(height, self.px(585)))
        style = ttk.Style(self.root)
        style.theme_use("clam")
        bg, ink, blue = "#f4f7fb", "#172e49", "#145bca"
        self.root.configure(bg=bg)
        style.configure(
            ".",
            font=("Segoe UI", 10),
            foreground=ink,
            background=bg,
            bordercolor="#d6e0ee",
            lightcolor=bg,
            darkcolor=bg,
            focuscolor="#6593d9",
        )
        style.configure("TNotebook", tabmargins=0, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            padding=(self.px(18), self.px(8)),
            font=("Segoe UI", 10, "bold"),
            background=bg,
            foreground="#54637a",
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "white")],
            foreground=[("selected", blue)],
        )
        style.configure("TButton", background="#e1eaf6", padding=(10, 7), borderwidth=0)
        style.map(
            "TButton",
            background=[
                ("disabled", "#e5e9f1"),
                ("pressed", "#c3d6f0"),
                ("active", "#d1e2fa"),
            ],
            foreground=[("disabled", "#7c8998")],
        )
        style.configure(
            "Accent.TButton",
            font=("Segoe UI", 10, "bold"),
            background=blue,
            foreground="white",
        )
        style.map(
            "Accent.TButton",
            background=[
                ("disabled", "#cad7e8"),
                ("pressed", "#0b428b"),
                ("active", "#174eaf"),
            ],
            foreground=[("disabled", "#54637a")],
        )
        style.configure("TEntry", fieldbackground="white", padding=5)
        style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("Hint.TLabel", foreground="#47627f")
        style.configure("TLabelframe.Label", font=("Segoe UI", 10, "bold"))
        style.configure(
            "TProgressbar", background=blue, troughcolor="#dce6f4", borderwidth=0
        )
        bar = tk.Frame(self.root, bg="#122c49", padx=20, pady=13)
        bar.pack(fill="x")
        tk.Label(
            bar,
            text="ServerPlugin Manager",
            font=("Segoe UI", 16, "bold"),
            fg="white",
            bg="#122c49",
        ).pack(side="left")
        tk.Label(
            bar, text="v" + VERSION, font=("Segoe UI", 10), fg="#b3d2fa", bg="#122c49"
        ).pack(side="left", padx=10)
        self.shortcut = ttk.Button(
            bar, text="Aktualizacje", command=lambda: self.tabs.select(self.update_tab)
        )
        self.shortcut.pack(side="right")
        footer = ttk.Frame(self.root, padding=(18, 7))
        footer.pack(side="bottom", fill="x")
        ttk.Button(
            footer, text="Panel IceHost ↗", command=lambda: webbrowser.open(PANEL_URL)
        ).pack(side="right", padx=(8, 0))
        ttk.Label(
            footer,
            textvariable=self.status,
            style="Hint.TLabel",
            wraplength=self.px(515),
        ).pack(side="left", fill="x", expand=True)
        ttk.Separator(self.root).pack(side="bottom", fill="x")
        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(expand=True, fill="both", padx=14, pady=(10, 4))
        self.pages = []
        for title in ("Serwer", "Pluginy • SFTP", "Aktualizacje"):
            holder = ttk.Frame(self.tabs)
            self.tabs.add(holder, text=title)
            view = tk.Canvas(holder, bg=bg, highlightthickness=0, width=1, height=1)
            scroll = ttk.Scrollbar(holder, orient="vertical", command=view.yview)
            view.pack(side="left", fill="both", expand=True)
            page = ttk.Frame(view, padding=(8, 10, 8, 4))
            item = view.create_window(0, 0, anchor="nw", window=page)
            view.configure(yscrollcommand=scroll.set)

            def layout(event, canvas=view, content=page, window=item, sb=scroll):
                canvas.itemconfigure(window, width=canvas.winfo_width())
                h = content.winfo_reqheight()
                canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), h))
                if h > canvas.winfo_height():
                    if not sb.winfo_manager():
                        sb.pack(side="right", fill="y", before=canvas)
                else:
                    sb.pack_forget()
                    canvas.yview_moveto(0)

            view.bind("<Configure>", layout)
            page.bind("<Configure>", layout)
            self.pages.append(page)
        self.root.bind("<MouseWheel>", self._scroll)
        server, plugins, self.update_area = self.pages
        self.update_tab = self.tabs.tabs()[2]
        power = ttk.LabelFrame(server, text="Sterowanie serwerem Minecraft", padding=12)
        power.pack(fill="x", pady=(0, 12))
        ttk.Label(power, textvariable=self.server_status, wraplength=self.px(600)).pack(
            anchor="w", pady=(0, 10)
        )
        row = ttk.Frame(power)
        row.pack(fill="x")
        for action, title in (
            ("start", "Start"),
            ("stop", "Stop"),
            ("restart", "Restart"),
        ):
            ttk.Button(
                row, text=title, command=lambda a=action: self.confirm_power_action(a)
            ).pack(side="left", expand=True, fill="x", padx=3)
        api = ttk.LabelFrame(server, text="Połączenie z IceHost", padding=12)
        api.pack(fill="x")
        self._field(api, "Adres panelu", self.api_base_url, 0, 0, colspan=2)
        self._field(api, "ID serwera", self.server_identifier, 1, 0)
        self._field(api, "Klucz API serwera", self.api_token, 1, 1, show="*")
        ttk.Checkbutton(
            api,
            text="Zapamiętaj klucz w Menedżerze poświadczeń Windows",
            variable=self.remember_api,
        ).grid(row=4, column=0, columnspan=2, sticky="w")
        actions = ttk.Frame(api)
        actions.grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Button(
            actions,
            text="Testuj API / status",
            style="Accent.TButton",
            command=self.test_api,
        ).pack(side="left")
        ttk.Button(actions, text="Zapisz klucz API", command=self.save_api_token).pack(
            side="left", padx=8
        )
        ttk.Label(
            server,
            text="Przed sterowaniem serwerem przetestuj API. Jeśli klucz jest zapisany, zostaw jego pole puste.",
            style="Hint.TLabel",
            wraplength=self.px(595),
        ).pack(anchor="w", pady=10)
        conn = ttk.LabelFrame(plugins, text="Połączenie SFTP", padding=12)
        conn.pack(fill="x", pady=(0, 12))
        self._field(conn, "Host", self.host, 0, 0)
        self._field(conn, "Port", self.port, 0, 1)
        self._field(conn, "Login", self.username, 1, 0)
        self._field(conn, "Hasło SFTP", self.password, 1, 1, show="*")
        self._field(conn, "Folder na serwerze", self.remote_dir, 2, 0, colspan=2)
        ttk.Checkbutton(
            conn,
            text="Zapamiętaj hasło w Menedżerze poświadczeń Windows",
            variable=self.remember,
        ).grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Button(conn, text="Sprawdź połączenie", command=self.test_connection).grid(
            row=7, column=0, sticky="w", pady=(10, 0)
        )
        upload = ttk.LabelFrame(plugins, text="Wgrywanie pluginu", padding=12)
        upload.pack(fill="x")
        ttk.Button(
            upload,
            text="Wgraj plugin",
            style="Accent.TButton",
            command=self.upload_plugin,
        ).pack(side="right")
        ttk.Button(upload, text="Wybierz .jar…", command=self.choose_file).pack(
            side="right", padx=8
        )
        ttk.Entry(upload, textvariable=self.plugin_path).pack(
            side="left", fill="x", expand=True
        )
        ttk.Label(
            plugins,
            text="Najpierw sprawdź połączenie SFTP. Zatrzymaj serwer przed wgraniem pluginu i uruchom go po przesłaniu pliku.",
            style="Hint.TLabel",
            wraplength=self.px(595),
        ).pack(anchor="w", pady=10)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _scroll(self, event):
        view = self.pages[self.tabs.index("current")].master
        if (
            view.winfo_height()
            < self.pages[self.tabs.index("current")].winfo_reqheight()
        ):
            view.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def close(self):
        if self.busy or getattr(getattr(self, "updater", None), "critical", False):
            messagebox.showinfo(
                "Operacja w toku", "Zaczekaj na zakończenie trwającej operacji."
            )
            return
        self.root.destroy()

    def available(self):
        if self.busy or self.upgrading:
            messagebox.showinfo(
                "Operacja w toku", "Zaczekaj na zakończenie trwającej operacji."
            )
            return False
        return True

    def _field(self, parent, label, var, row, col, width=28, show=None, colspan=1):
        ttk.Label(parent, text=label).grid(
            row=row * 2, column=col, sticky="w", padx=(0, 12), pady=(2, 0)
        )
        entry = ttk.Entry(parent, textvariable=var, width=width, show=show)
        entry.grid(
            row=row * 2 + 1,
            column=col,
            columnspan=colspan,
            sticky="ew",
            padx=(0, 12),
            pady=(0, 7),
        )
        parent.columnconfigure(col, weight=1)

    def _connection_values(self):
        host = self.host.get().strip()
        user = self.username.get().strip()
        try:
            port = int(self.port.get().strip())
        except ValueError:
            raise ValueError("Port musi być liczbą.")
        remote_dir = self.remote_dir.get().strip() or "plugins"
        if not host or not user:
            raise ValueError("Wpisz host i login SFTP.")
        if not (1 <= port <= 65535):
            raise ValueError("Port musi być z zakresu 1–65535.")
        if not remote_dir.startswith("/"):
            remote_dir = "/" + remote_dir
        if ".." in Path(remote_dir).parts:
            raise ValueError("Ścieżka folderu nie może zawierać '..'.")
        return host, port, user, remote_dir

    def _password(self, host, port, user):
        key = f"{host}|{port}|{user}"
        entered = self.password.get()
        if entered:
            return entered, key
        if self.remember.get():
            saved = keyring.get_password(SERVICE_NAME, key)
            if saved:
                return saved, key
        raise ValueError("Wpisz hasło SFTP albo zapisz je po pierwszym połączeniu.")

    def _connect(self):
        host, port, user, remote_dir = self._connection_values()
        password, credential_id = self._password(host, port, user)
        transport = paramiko.Transport(
            socket.create_connection((host, port), timeout=15)
        )
        try:
            transport.banner_timeout = 15
            transport.auth_timeout = 15
            transport.start_client(timeout=15)
            key = transport.get_remote_server_key()
            fp = fingerprint(key)
            pin_id = f"{host.lower()}:{port}"
            known = self.hostkeys.get(pin_id)
            if known and known != fp:
                raise RuntimeError(
                    "Odcisk klucza SSH serwera się zmienił. Połączenie zablokowane. "
                    "Sprawdź zmianę bezpośrednio u IceHost — nie akceptuj jej w ciemno.\n\n"
                    f"Zapamiętany: {known}\nObecny: {fp}"
                )
            if not known:
                accepted = messagebox.askyesno(
                    "Pierwsze połączenie — sprawdź klucz SSH",
                    "Tożsamość serwera nie jest jeszcze zapisana. Porównaj ten odcisk z informacją od hostingu.\n\n"
                    f"Host: {host}:{port}\nOdcisk: {fp}\n\nCzy potwierdzasz, że to prawidłowy serwer?",
                )
                if not accepted:
                    raise RuntimeError(
                        "Nie zaakceptowano klucza SSH. Połączenie przerwane."
                    )
                self.hostkeys[pin_id] = fp
                save_json(HOSTKEY_FILE, self.hostkeys)
            transport.auth_password(user, password)
            if not transport.is_authenticated():
                raise RuntimeError("Serwer nie zaakceptował danych logowania SFTP.")
            if self.remember.get():
                keyring.set_password(SERVICE_NAME, credential_id, password)
            self.config.update(
                {"host": host, "port": port, "username": user, "remote_dir": remote_dir}
            )
            save_json(CONFIG_FILE, self.config)
            return transport, remote_dir
        except Exception:
            transport.close()
            raise

    def test_connection(self):
        if not self.available():
            return
        try:
            transport, remote_dir = self._connect()
            sftp = paramiko.SFTPClient.from_transport(transport)
            sftp.stat(remote_dir)
            sftp.close()
            transport.close()
            self.status.set(f"Połączenie działa. Folder docelowy: {remote_dir}")
            messagebox.showinfo(
                "Połączono", f"Połączenie SFTP działa.\nFolder: {remote_dir}"
            )
        except Exception as exc:
            self.status.set(f"Błąd połączenia: {exc}")
            messagebox.showerror("Nie udało się połączyć", str(exc))

    def choose_file(self):
        path = filedialog.askopenfilename(
            title="Wybierz plugin",
            filetypes=[("Plugin Minecraft", "*.jar"), ("Wszystkie pliki", "*.*")],
        )
        if path:
            self.plugin_path.set(path)

    def upload_plugin(self):
        if not self.available():
            return
        local = Path(self.plugin_path.get())
        if not local.is_file() or local.suffix.lower() != ".jar":
            messagebox.showwarning(
                "Wybierz plik", "Wybierz istniejący plik pluginu z rozszerzeniem .jar."
            )
            return
        if not messagebox.askyesno(
            "Potwierdź wysyłanie",
            "IceHost zaleca wyłączyć serwer przed instalacją pluginu.\n\nCzy serwer jest już zatrzymany i można wgrać plik?",
        ):
            return
        try:
            host, port, user, remote_dir = self._connection_values()
            password, _credential_id = self._password(host, port, user)
        except Exception as exc:
            messagebox.showerror("Brak danych połączenia", str(exc))
            return
        self.status.set("Wysyłanie pluginu…")
        self.busy = True
        threading.Thread(
            target=self._upload_worker,
            args=(local, host, port, user, password, remote_dir),
            daemon=True,
        ).start()

    def _upload_worker(
        self,
        local: Path,
        host: str,
        port: int,
        user: str,
        password: str,
        remote_dir: str,
    ):
        transport = None
        sftp = None
        try:
            # First-use host-key dialogs must be shown from the GUI thread. Connect here
            # only after the user has pinned the host key using the connection test.
            transport = paramiko.Transport(
                socket.create_connection((host, port), timeout=15)
            )
            transport.start_client(timeout=15)
            key = transport.get_remote_server_key()
            pin = self.hostkeys.get(f"{host.lower()}:{port}")
            fp = fingerprint(key)
            if not pin:
                raise RuntimeError(
                    "Najpierw kliknij 'Sprawdź połączenie', zaakceptuj i zapisz odcisk klucza SSH."
                )
            if pin != fp:
                raise RuntimeError(
                    "Odcisk klucza SSH zmienił się. Połączenie zablokowane."
                )
            transport.auth_password(user, password)
            if not transport.is_authenticated():
                raise RuntimeError("Nieprawidłowy login lub hasło SFTP.")
            sftp = paramiko.SFTPClient.from_transport(transport)
            sftp.stat(remote_dir)
            remote_file = posixpath.join(remote_dir, local.name)
            try:
                sftp.stat(remote_file)
                exists = True
            except OSError:
                exists = False
            if exists:
                # Wait for the UI confirmation result safely.
                import queue

                q = queue.Queue(maxsize=1)
                self.root.after(
                    0,
                    lambda: q.put(
                        messagebox.askyesno(
                            "Plik istnieje", f"{remote_file} już istnieje. Nadpisać go?"
                        )
                    ),
                )
                if not q.get(timeout=180):
                    raise RuntimeError("Przerwano — plik nie został nadpisany.")
            sftp.put(str(local), remote_file, confirm=True)
            self.root.after(0, lambda: self._upload_done(f"Wgrano: {remote_file}"))
        except Exception as exc:
            self.root.after(0, lambda err=str(exc): self._upload_error(err))
        finally:
            if sftp:
                sftp.close()
            if transport:
                transport.close()

    def _upload_done(self, text):
        self.busy = False
        self.status.set(text)
        messagebox.showinfo(
            "Wgrano plugin",
            text
            + "\n\nUruchom serwer ponownie w panelu IceHost, aby aktywować plugin.",
        )

    def _upload_error(self, error):
        self.busy = False
        self.status.set(f"Błąd wysyłania: {error}")
        messagebox.showerror("Błąd wysyłania", error)

    def _api_values(self):
        base_url = self.api_base_url.get().strip().rstrip("/")
        server_id = self.server_identifier.get().strip()
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(
                "Adres API musi być pełnym adresem HTTPS, np. https://dash.icehost.pl"
            )
        if not server_id or "/" in server_id or "\\" in server_id:
            raise ValueError("Wpisz ID serwera z adresu panelu (bez ukośników).")
        if any(ch.isspace() for ch in server_id):
            raise ValueError("ID serwera nie może zawierać spacji.")
        self.config.update({"api_base_url": base_url, "server_identifier": server_id})
        save_json(CONFIG_FILE, self.config)
        return base_url, server_id

    def _api_token_value(self, base_url, server_id):
        entered = self.api_token.get().strip()
        key = f"{base_url}|{server_id}"
        if entered:
            if self.remember_api.get():
                keyring.set_password(API_SERVICE_NAME, key, entered)
            return entered
        if self.remember_api.get():
            saved = keyring.get_password(API_SERVICE_NAME, key)
            if saved:
                return saved
        raise ValueError(
            "Wpisz klucz API serwera lub zapisz go w Menedżerze poświadczeń Windows."
        )

    def save_api_token(self):
        if not self.available():
            return
        try:
            base_url, server_id = self._api_values()
            token = self.api_token.get().strip()
            if not token:
                raise ValueError("Najpierw wklej klucz API do pola klucza.")
            if not self.remember_api.get():
                raise ValueError(
                    "Zaznacz zapamiętywanie klucza, aby zapisać go bezpiecznie w Windows."
                )
            keyring.set_password(API_SERVICE_NAME, f"{base_url}|{server_id}", token)
            self.api_token.set("")
            self.status.set("Klucz API zapisany w Menedżerze poświadczeń Windows.")
            messagebox.showinfo(
                "Zapisano",
                "Klucz API został zapisany lokalnie w Menedżerze poświadczeń Windows.",
            )
        except Exception as exc:
            messagebox.showerror("Nie udało się zapisać klucza", str(exc))

    def _api_request(self, base_url, method, path, token, body=None):
        url = base_url.rstrip("/") + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": f"ServerPluginManager/{VERSION}",
            },
        )
        try:

            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args):
                    return None

            with urllib.request.build_opener(NoRedirect()).open(
                request, timeout=20
            ) as response:
                payload = response.read()
                return response.status, (
                    json.loads(payload.decode("utf-8")) if payload else None
                )
        except urllib.error.HTTPError as exc:
            # Never include the request headers or token in any error text.
            detail = ""
            try:
                parsed = json.loads(exc.read().decode("utf-8"))
                detail = (
                    parsed.get("errors", [{}])[0].get("detail", "")
                    if isinstance(parsed, dict)
                    else ""
                )
            except Exception:
                pass
            suffix = f" — {detail}" if detail else ""
            raise RuntimeError(f"API zwróciło HTTP {exc.code}{suffix}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Nie można połączyć się z API: {exc.reason}") from None

    @staticmethod
    def _api_server_path(server_id, suffix):
        safe_id = urllib.parse.quote(server_id, safe="-")
        return f"/api/client/servers/{safe_id}{suffix}"

    def test_api(self):
        if not self.available():
            return
        try:
            base_url, server_id = self._api_values()
            token = self._api_token_value(base_url, server_id)
        except Exception as exc:
            messagebox.showerror("Brak konfiguracji API", str(exc))
            return
        path = self._api_server_path(server_id, "/resources")
        identity = self._api_identity(base_url, server_id, token)
        self.server_status.set("Status serwera: sprawdzanie API…")
        self.busy = True
        threading.Thread(
            target=self._api_test_worker,
            args=(base_url, path, token, identity),
            daemon=True,
        ).start()

    @staticmethod
    def _api_identity(base_url, server_id, token):
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        return f"{base_url}|{server_id}|{digest}"

    def _api_test_worker(self, base_url, path, token, identity):
        try:
            _status, data = self._api_request(base_url, "GET", path, token)
            attrs = (data or {}).get("attributes", {})
            state = (
                attrs.get("current_state")
                or attrs.get("state")
                or "odpowiedź otrzymana"
            )
            self.root.after(
                0,
                lambda value=str(state), check=identity: self._api_test_done(
                    value, check
                ),
            )
        except Exception as exc:
            self.root.after(0, lambda error=str(exc): self._api_test_error(error))

    def _api_test_done(self, state, identity):
        self.busy = False
        self.api_verified_identity = identity
        self.server_status.set(f"Status serwera: {state}")
        self.status.set("Połączenie z API działa.")
        messagebox.showinfo(
            "API działa", f"Pomyślnie połączono z API.\nAktualny stan: {state}"
        )

    def _api_test_error(self, error):
        self.busy = False
        self.api_verified_identity = None
        self.server_status.set("Status serwera: nie udało się odczytać")
        self.status.set(f"Błąd API: {error}")
        messagebox.showerror(
            "Test API nie powiódł się",
            error
            + "\n\nSprawdź adres panelu, ID serwera, rodzaj klucza i uprawnienia API.",
        )

    def confirm_power_action(self, action):
        if not self.available():
            return
        labels = {"start": "uruchomić", "stop": "zatrzymać", "restart": "zrestartować"}
        if action not in labels:
            return
        try:
            base_url, server_id = self._api_values()
            token = self._api_token_value(base_url, server_id)
        except Exception as exc:
            messagebox.showerror("Brak konfiguracji API", str(exc))
            return
        identity = self._api_identity(base_url, server_id, token)
        if self.api_verified_identity != identity:
            messagebox.showwarning(
                "Najpierw przetestuj API",
                "Najpierw kliknij „Testuj API / status” i upewnij się, że połączenie działa dla tego adresu, ID i klucza API.",
            )
            return
        if not messagebox.askyesno(
            "Potwierdź akcję",
            f"Czy na pewno chcesz {labels[action]} serwer?\n\nTa akcja zostanie wysłana do API IceHost.",
        ):
            return
        path = self._api_server_path(server_id, "/power")
        self.server_status.set(f"Status serwera: wysyłanie akcji {action.upper()}…")
        self.busy = True
        threading.Thread(
            target=self._power_worker, args=(base_url, path, action, token), daemon=True
        ).start()

    def _power_worker(self, base_url, path, action, token):
        try:
            status, _data = self._api_request(
                base_url, "POST", path, token, {"signal": action}
            )
            self.root.after(0, lambda: self._power_done(action, status))
        except Exception as exc:
            self.root.after(0, lambda error=str(exc): self._api_test_error(error))

    def _power_done(self, action, http_status):
        self.busy = False
        self.server_status.set(
            f"Wysłano akcję: {action.upper()} (HTTP {http_status}). Odśwież status za chwilę."
        )
        self.status.set(f"API przyjęło akcję {action.upper()}.")
        messagebox.showinfo(
            "Polecenie wysłane",
            f"API przyjęło polecenie {action.upper()}.\nOdśwież status przyciskiem „Testuj API / status”.",
        )
