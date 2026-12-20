"""Runs from the bundled, isolated Python environment. No user site packages."""

import ctypes, sys, os, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def start():
    import updates as u

    exe = Path(sys.argv[1]).resolve()
    mode = sys.argv[2] if len(sys.argv) > 2 else ""
    trial = mode in ("--trial", "--redirect")
    warning = ""
    if not mode:
        try:
            if u.redirect():
                return
        except Exception:
            warning = "Nie udało się otworzyć aktualizacji. Działa poprzednia wersja."
    elif mode == "--recovery":
        warning = "Uruchomiono wersję bazową."
    import tkinter as tk
    from manager import ServerPluginManager, APP_DIR
    from panel import UpdatePanel
    from tkinter import messagebox

    APP_DIR.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    manager = ServerPluginManager(root)
    manager.updater = UpdatePanel(manager, exe, warning)
    root.update_idletasks()
    if mode == "--trial":
        manager.status.set("Aktualizacja zakończona. Działa wersja " + u.VERSION + ".")
        manager.updater.show()
    if trial and not u.handshake(sys.argv[3]):
        root.destroy()
        return
    root.deiconify()
    root.after(350, manager.updater.initial)
    root.mainloop()


if __name__ == "__main__":
    try:
        if os.name == "nt":
            ctypes.windll.user32.SetProcessDPIAware()
            import keyring
            from keyring.backends.Windows import WinVaultKeyring

            keyring.set_keyring(WinVaultKeyring())
        start()
    except Exception as e:
        if os.name != "nt":
            raise
        error = type(e).__name__
        if isinstance(e, ImportError):
            error += " " + str(e.name)
        if len(sys.argv) < 3:
            ctypes.windll.user32.MessageBoxW(
                None,
                "Nie udało się uruchomić programu. Kod błędu: " + error,
                "ServerPlugin Manager",
                16,
            )
        sys.exit(1)
