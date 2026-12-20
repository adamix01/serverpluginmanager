import queue, threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox as msg, simpledialog, filedialog
import updates as u
import publisher as pub


class UpdatePanel:
    def __init__(self, a, exe, warning):
        self.a = a
        self.exe = exe
        self.root = a.root
        self.warning = warning
        self.critical = self.busy = False
        self.offer = None
        self.events = queue.Queue()
        self.auto = tk.BooleanVar(value=True)
        self.state = tk.StringVar()
        self.detail = tk.StringVar()
        self.progress = tk.IntVar()
        f = a.update_area
        ttk.Label(f, text="Aktualizacje Windows   •   " + u.VERSION, style="Title.TLabel").pack(anchor="w")

        def label(var):
            ttk.Label(f, textvariable=var, wraplength=a.px(605), justify="left").pack(
                anchor="w", pady=6
            )

        label(self.detail)
        label(self.state)
        ttk.Progressbar(f, variable=self.progress, length=300).pack(fill="x", pady=6)
        self.actions = ttk.Frame(f)
        self.actions.pack(fill="x", pady=6)
        a.shortcut.configure(command=self.show)
        self.render()
        self.root.after(100, self.poll)

    def show(self):
        self.a.tabs.select(self.a.update_tab)

    def initial(self):
        if not self.c and not (u.HOME / "later").exists():
            self.show()
        if self.warning:
            self.show()
            self.state.set(self.warning)
            return
        if self.c and self.auto.get():
            self.check()

    def render(self):
        for w in self.actions.winfo_children():
            w.destroy()
        self.c = u.channel()
        c = self.c
        self.auto.set(c.get("auto", True))

        def button(name, fn, primary=False):
            ttk.Button(
                self.actions,
                text=name,
                command=fn,
                style="Accent.TButton" if primary else "TButton",
            ).pack(anchor="w", pady=3)

        if c:
            import webbrowser
            button("Otwórz wydania na GitHubie ↗", lambda: webbrowser.open("https://github.com/" + c["repo"] + "/releases"))
            self.detail.set(
                "GitHub   •   "
                + c["repo"]
                + "\nKlucz wydawcy   "
                + u.fingerprint(c["key"])
            )
            self.state.set("Zainstalowano wersję " + u.VERSION)
            if self.offer:
                button("Aktualizuj do " + self.offer["version"], self.install, True)
            button("Sprawdź aktualizacje", self.check, not self.offer)
            ttk.Checkbutton(
                self.actions,
                text="Sprawdzaj przy uruchomieniu",
                variable=self.auto,
                command=self.toggle,
            ).pack(anchor="w", pady=6)
            button("Opublikuj nową wersję…", self.publish)
            button("Podłącz inne repozytorium…", self.join)
        else:
            self.detail.set(
                "Skonfiguruj GitHub przy pierwszym uruchomieniu. Możesz też wrócić tutaj później."
            )
            self.state.set(
                "Aplikacja może utworzyć publiczne repozytorium i opublikować w nim program oraz podpis. Dane serwera pozostaną na komputerze."
            )
            button("Utwórz repozytorium", lambda: self.publish(True), True)
            button("Podłącz istniejące wydania…", self.join)
            button("Opublikuj w istniejącym repozytorium…", self.publish)
            button("Później", self.later)

    def later(self):
        u.HOME.mkdir(exist_ok=True, parents=True)
        (u.HOME / "later").touch()
        self.a.tabs.select(0)

    def toggle(self):
        self.c["auto"] = self.auto.get()
        u.write_json(u.HOME / "channel.json", self.c)

    def run(self, text, work, done, critical=False):
        if self.busy:
            return
        self.busy = True
        self.critical = critical
        self.state.set(text)
        self.progress.set(0)
        for w in self.actions.winfo_children():
            w.state(["disabled"])

        def worker():
            try:
                self.events.put((done, work(), None))
            except Exception as e:
                self.events.put(
                    (
                        None,
                        None,
                        str(e)
                        if isinstance(e, u.Problem)
                        else "Operacja nie powiodła się ("
                        + type(e).__name__
                        + "). Sprawdź połączenie i dostęp do plików.",
                    )
                )

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        self.root.after(100, self.poll)
        while not self.events.empty():
            item = self.events.get()
            if isinstance(item, int):
                self.progress.set(item)
                continue
            done, result, err = item
            self.busy = self.critical = False
            if self.a.upgrading:
                self.a.upgrading = False
                for i in [0, 1]:
                    self.a.tabs.tab(i, state="normal")
            for w in self.actions.winfo_children():
                w.state(["!disabled"])
            if err:
                self.state.set(err)
                self.progress.set(0)
            else:
                try:
                    done(result)
                except Exception as e:
                    self.state.set(
                        str(e)
                        if isinstance(e, u.Problem)
                        else "Nie udało się zapisać ustawień."
                    )
            break

    def check(self):
        c = self.c
        self.run(
            "Sprawdzanie GitHuba…", lambda: u.latest(c["repo"], c["key"]), self.found
        )

    def found(self, m):
        self.offer = m if u.number(m["version"]) > u.number(u.VERSION) else None
        self.render()
        self.a.shortcut.configure(
            text="Aktualizuj • " + m["version"] if self.offer else "Aktualizacje"
        )
        self.state.set(
            "Dostępna wersja "
            + m["version"]
            + ". Aktualizacja ponownie otworzy aplikację."
            if self.offer
            else "Masz aktualną wersję " + u.VERSION + "."
        )

    def join(self):
        raw = simpledialog.askstring(
            "GitHub", "Adres repozytorium z wydaniami ServerPlugin Manager"
        )
        if not raw:
            return

        def accept(m):
            if msg.askyesno(
                "Zaufany wydawca",
                "Sprawdź adres i porównaj odcisk z komputerem wydawcy.\n\n"
                + m["repo"]
                + "\n"
                + u.fingerprint(m["key"])
                + "\n\nCzy ufasz temu wydawcy?",
                default="no",
            ):
                u.connect(m)
                self.found(m)
            else:
                self.render()

        self.run("Sprawdzanie podpisu…", lambda: u.latest(raw), accept)

    def install(self):
        if self.busy or not self.a.available():
            return
        m = self.offer
        self.a.upgrading = True
        for i in [0, 1]:
            self.a.tabs.tab(i, state="disabled")

        def update():
            u.stage(m, self.events.put)
            u.launch_verified(m)

        self.run(
            "Pobieranie i sprawdzanie programu. Poczekaj na otwarcie nowego okna…",
            update,
            lambda _: self.root.destroy(),
            True,
        )

    def publish(self, create=False):
        path = self.exe
        name = pub.DEFAULT_REPO
        if create:
            name = simpledialog.askstring(
                "GitHub", "Nazwa nowego publicznego repozytorium", initialvalue=name
            )
            if not name:
                return
        elif self.c:
            name = self.c["repo"]
            selected = filedialog.askopenfilename(
                title="Wybierz zaufany EXE nowej wersji",
                filetypes=[("Program Windows", "*.exe")],
            )
            if not selected:
                return
            path = Path(selected)
        else:
            name = simpledialog.askstring(
                "GitHub", "Adres własnego publicznego repozytorium"
            )
            if not name:
                return

        def prepare():
            repo = u.repository("owner/" + name if create else name)
            info = u.inspect_exe(path)
            account = pub.login()
            return (
                (account + "/" + repo.split("/")[1] if create else repo),
                info,
                account,
            )

        def confirm(data):
            repo, info, account = data
            if not msg.askyesno(
                "Publikacja publiczna",
                ("Utworzyć repozytorium i opublikować" if create else "Opublikować")
                + " wersję "
                + info[0]
                + "?\n\nhttps://github.com/"
                + repo
                + "\n"
                + str(path)
                + "\n\nKażdy będzie mógł pobrać EXE i podpis. Potwierdź wyłącznie zaufany plik.",
                default="no",
            ):
                self.state.set("Anulowano publikację.")
                return
            self.run(
                "Publikowanie na GitHubie…",
                lambda: pub.publish(repo, path, info, account, create),
                published,
                True,
            )

        def published(m):
            self.found(m)
            self.state.set("Opublikowano wersję " + m["version"] + " na GitHubie.")

        self.run(
            "Jeśli pojawi się okno GitHub CLI, wykonaj instrukcje logowania w przeglądarce.",
            prepare,
            confirm,
            True,
        )
