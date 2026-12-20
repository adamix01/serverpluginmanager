"""Owner-only publication via the official GitHub CLI. No server credentials here."""

from __future__ import annotations
import base64, json, os, re, subprocess, tempfile
from pathlib import Path
import keyring
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import updates as u

GH = Path(__file__).resolve().parents[1] / "github" / "gh.exe"
SERVICE = "ServerPluginManager/ReleaseSigning/v1"
DEFAULT_REPO = "ServerPluginManager"


def cli(*args, interactive=False, timeout=120):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("GH_", "GITHUB_"))
    }
    env.update(
        GH_HOST="github.com",
        GH_NO_UPDATE_NOTIFIER="1",
        GH_NO_EXTENSION_UPDATE_NOTIFIER="1",
    )
    if not interactive:
        env["GH_PROMPT_DISABLED"] = "1"
    if not GH.is_file():
        raise u.Problem("Brakuje pliku GitHub CLI w pakiecie Windows.")
    opts = {
        "env": env,
        "cwd": GH.parent,
        "creationflags": getattr(
            subprocess, "CREATE_NEW_CONSOLE" if interactive else "CREATE_NO_WINDOW", 0
        ),
    }
    if not interactive:
        opts.update(capture_output=True, stdin=subprocess.DEVNULL)
    try:
        proc = subprocess.run([str(GH), *args], timeout=timeout, **opts)
    except subprocess.TimeoutExpired:
        raise u.Problem(
            "Przekroczono czas. Sprawdź stan repozytorium na GitHubie przed ponowną próbą."
        ) from None
    if proc.returncode:
        # A GitHub CLI error can contain private information. Do not copy it to logs.
        err = (proc.stderr or b"").decode("utf-8", "replace").lower()
        msg = (
            "GitHub nie potwierdził operacji. Sprawdź konto, uprawnienia i połączenie."
        )
        if "already exists" in err or "already_exists" in err:
            msg = "Ta wersja lub nazwa już istnieje na GitHubie."
        elif "not found" in err or "http 404" in err:
            msg = "Nie znaleziono repozytorium lub brakuje uprawnień."
        elif "no git" in err:
            msg = "Sprawdź połączenie z GitHubem."
        raise u.Problem(msg)
    return (proc.stdout or b"").decode("utf-8", "replace").strip()


def login():
    try:
        # Check the login locally first, without interpreting a network error as expired credentials.
        cli("auth", "status", "--hostname", "github.com", "--active")
    except u.Problem:
        cli(
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--web",
            "--git-protocol",
            "https",
            "--skip-ssh-key",
            interactive=True,
            timeout=480,
        )
    name = cli("api", "user", "--jq", ".login")
    return u.repository(name + "/" + DEFAULT_REPO).split("/")[0]


def signing_key(repo, create=False):
    saved = keyring.get_password(SERVICE, repo)
    if saved:
        return Ed25519PrivateKey.from_private_bytes(
            base64.b64decode(saved, validate=True)
        )
    if not create:
        raise u.Problem(
            "Brak klucza wydawcy. Użyj komputera i konta Windows, na którym powstało pierwsze wydanie."
        )
    k = Ed25519PrivateKey.generate()
    keyring.set_password(
        SERVICE, repo, base64.b64encode(k.private_bytes_raw()).decode("ascii")
    )
    return signing_key(repo)


def sign(repo, info, k):
    version, size, digest = info
    data = {
        "app": "spm.windows.x64.v1",
        "repo": u.repository(repo),
        "version": version,
        "size": size,
        "sha256": digest,
        "key": base64.b64encode(k.public_key().public_bytes_raw()).decode("ascii"),
    }
    data["signature"] = base64.b64encode(k.sign(u.canonical(data))).decode("ascii")
    return u.verify(data, repo)


def ensure_repo(repo, create):
    owner, name = repo.split("/")
    if create:
        # GitHub rejects an existing repository, so it can never be overwritten via this path.
        cli(
            "api",
            "user/repos",
            "--method",
            "POST",
            "-f",
            "name=" + name,
            "-F",
            "private=false",
            "-F",
            "auto_init=true",
            "--silent",
        )
    info = json.loads(
        cli(
            "api",
            "repos/" + repo,
            "--jq",
            "{full_name: .full_name, private: .private, push: .permissions.push}",
        )
    )
    if (
        info.get("private") is not False
        or info.get("push") is not True
        or info.get("full_name", "").lower() != repo
    ):
        raise u.Problem("Wymagane jest własne publiczne repozytorium z prawem zapisu.")
    return cli(
        "api", "repos/" + repo + "/releases?per_page=1", "--jq", '.[0].tag_name // ""'
    )


def publish(repo, path, info, account, create=False):
    repo = u.repository(repo)
    if repo.split("/")[0] != account:
        raise u.Problem("Repozytorium musi należeć do zalogowanego konta.")
    if u.inspect_exe(path) != info:
        raise u.Problem("Wybrany plik został zmieniony.")
    exists = ensure_repo(repo, create)
    if exists:
        current = u.latest(repo)
        if u.number(info[0]) <= u.number(current["version"]):
            raise u.Problem("Na GitHubie jest już ta lub nowsza wersja.")
    k = signing_key(repo, create=not exists)
    m = sign(repo, info, k)
    if exists and current["key"] != m["key"]:
        raise u.Problem("Poprzednie wydanie ma inny klucz wydawcy.")
    c = u.channel()
    if c and c["repo"] == repo and c["key"] != m["key"]:
        raise u.Problem("Lokalny klucz nie pasuje do tego repozytorium.")
    tag = "v" + info[0]
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        # Re-read only the selected executable. No user data directory is uploaded.
        import shutil

        shutil.copyfile(path, folder / u.ASSET)
        u.verify_file(folder / u.ASSET, m)
        u.write_json(folder / u.MANIFEST, m)
        cli(
            "release",
            "create",
            tag,
            str(folder / u.ASSET),
            str(folder / u.MANIFEST),
            "--repo",
            repo,
            "--title",
            "ServerPlugin Manager " + info[0] + " dla Windows",
            "--notes",
            "Windows 10/11 x64. Pobierz plik EXE.",
            "--latest",
            timeout=420,
        )
    u.connect(m, c.get("auto", True))
    return m
