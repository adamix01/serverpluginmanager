"""Public GitHub downloads. Nothing in this module needs GitHub or IceHost credentials."""

from __future__ import annotations
import base64, hashlib, json, os, re, secrets, subprocess, tempfile, time
from pathlib import Path
from urllib import request, parse, error
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from version import VERSION

HOME = (
    Path(os.environ.get("LOCALAPPDATA", Path.home()))
    / "ServerPluginManager"
    / "Updates"
)
ASSET = "ServerPluginManager-Windows-x64.exe"
MANIFEST = "spm-windows.json"
LIMIT = 250 * 1024**2
HOSTS = {
    "api.github.com",
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
    "github-releases.githubusercontent.com",
}
VER = r"(?:0|[1-9][0-9]{0,5})"
TRIPLE = VER + r"\." + VER + r"\." + VER


class Problem(Exception):
    pass


def number(v):
    if not isinstance(v, str) or not re.fullmatch(TRIPLE, v):
        raise Problem("Wydanie musi mieć numer w formacie 1.2.3.")
    return tuple(map(int, v.split(".")))


def repository(raw):
    name = raw.strip().rstrip("/")
    if name.startswith("https://github.com/"):
        name = name[19:]
    name = name.removesuffix(".git")
    if not re.fullmatch(
        r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?/[A-Za-z0-9_][a-zA-Z0-9_.-]{0,99}",
        name,
    ):
        raise Problem(
            "Wpisz adres publicznego repozytorium lub nazwę w formacie konto/projekt."
        )
    return name.lower()


def canonical(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(canonical(data))
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_json(path, default=None):
    if not path.exists():
        return default
    if path.stat().st_size > 65536:
        raise Problem("Zbyt duży plik ustawień aktualizacji.")
    result = json.loads(path.read_bytes())
    if not isinstance(result, dict):
        raise Problem("Błędny plik ustawień aktualizacji.")
    return result


def fingerprint(key):
    return " ".join(
        re.findall(
            ".{4}",
            hashlib.sha256(base64.b64decode(key, validate=True))
            .hexdigest()
            .upper()[:32],
        )
    )


def marker(version):
    number(version)
    return ("\nSPM-WIN64-RELEASE:" + version + "\n").encode("ascii")


def inspect_exe(exe):
    size = exe.stat().st_size
    if not 128 <= size <= LIMIT:
        raise Problem("Niewłaściwy rozmiar programu.")
    with exe.open("rb") as f:
        header = f.read(64)
        if header[:2] != b"MZ":
            raise Problem("Wybierz program Windows z rozszerzeniem .exe.")
        offset = int.from_bytes(header[60:64], "little")
        f.seek(offset)
        if f.read(6) != b"PE\x00\x00\x64\x86":
            raise Problem("Potrzebna jest wersja dla Windows x64.")
        f.seek(-80, 2)
        match = re.search(rb"\nSPM-WIN64-RELEASE:([0-9.]+)\n\Z", f.read())
        if not match:
            raise Problem("Brakuje numeru wersji ServerPlugin Manager.")
        version = match[1].decode("ascii")
        number(version)
        f.seek(0)
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return version, size, digest


def verify(m, repo, pin=None, tag=None):
    try:
        if not isinstance(m, dict) or set(m) != {
            "app",
            "repo",
            "version",
            "size",
            "sha256",
            "key",
            "signature",
        }:
            raise ValueError()
        if m["app"] != "spm.windows.x64.v1" or m["repo"] != repository(repo):
            raise ValueError()
        if pin is not None and m["key"] != pin:
            raise Problem("Zmienił się klucz wydawcy. Instalacja została zablokowana.")
        number(m["version"])
        if tag is not None and tag != "v" + m["version"]:
            raise ValueError()
        if (
            type(m["size"]) != int
            or not 128 <= m["size"] <= LIMIT
            or not re.fullmatch("[0-9a-f]{64}", m["sha256"])
        ):
            raise ValueError()
        pub = Ed25519PublicKey.from_public_bytes(
            base64.b64decode(m["key"], validate=True)
        )
        pub.verify(
            base64.b64decode(m["signature"], validate=True),
            canonical({k: v for k, v in m.items() if k != "signature"}),
        )
        return m
    except (ValueError, TypeError, KeyError, InvalidSignature, OverflowError) as exc:
        raise Problem(
            "Nieprawidłowy podpis lub opis wydania. Instalacja została zablokowana."
        ) from exc


def url_ok(url):
    p = parse.urlsplit(url)
    if p.scheme != "https" or p.netloc not in HOSTS or p.fragment:
        raise Problem("Zablokowano adres spoza GitHuba.")
    return url


class Redirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, url_ok(newurl))


def fetch(url):
    req = request.Request(
        url_ok(url),
        headers={
            "User-Agent": "ServerPluginManager/" + VERSION,
            "Accept": "application/vnd.github+json"
            if url.startswith("https://api.")
            else "application/octet-stream",
        },
    )
    try:
        res = request.build_opener(Redirect()).open(req, timeout=25)
        if res.status != 200:
            res.close()
            raise Problem("Niepełna odpowiedź z GitHuba.")
        return res
    except error.HTTPError as ex:
        why = {
            404: "Nie znaleziono publicznego wydania. Sprawdź adres i publikację.",
            403: "GitHub odmówił dostępu lub wyczerpano limit zapytań.",
            429: "Limit zapytań GitHuba. Spróbuj później.",
        }
        raise Problem(
            why.get(ex.code, f"GitHub zwrócił błąd HTTP {ex.code}.")
        ) from None
    except (error.URLError, OSError):
        raise Problem(
            "Nie udało się połączyć z GitHubem. Sprawdź połączenie z internetem."
        ) from None


def get_json(url, limit):
    with fetch(url) as r:
        raw = r.read(limit + 1)
    if len(raw) > limit:
        raise Problem("Odpowiedź GitHuba przekracza dozwolony rozmiar.")
    try:
        return json.loads(raw)
    except ValueError:
        raise Problem("GitHub nie zwrócił prawidłowych danych.") from None


def asset_url(repo, tag, name):
    return f"https://github.com/{repository(repo)}/releases/download/{tag}/{name}"


def latest(repo, pin=None):
    repo = repository(repo)
    data = get_json(
        "https://api.github.com/repos/" + repo + "/releases/latest", 1024 * 1024
    )
    if (
        not isinstance(data, dict)
        or data.get("draft") is not False
        or data.get("prerelease") is not False
    ):
        raise Problem("Brak stabilnego wydania.")
    tag = data.get("tag_name", "")
    if not isinstance(tag, str) or not re.fullmatch("v" + TRIPLE, tag):
        raise Problem("Nieobsługiwany numer wydania.")
    names = [
        a.get("name")
        for a in data.get("assets", [])
        if isinstance(a, dict) and a.get("state") == "uploaded"
    ]
    if names.count(MANIFEST) != 1 or names.count(ASSET) != 1:
        raise Problem("Wydanie nie zawiera obu plików aktualizacji Windows.")
    return verify(get_json(asset_url(repo, tag, MANIFEST), 8192), repo, pin, tag)


def channel():
    d = read_json(HOME / "channel.json", {})
    if not d:
        return {}
    if (
        d.get("repo") != repository(d.get("repo", ""))
        or len(base64.b64decode(d["key"], validate=True)) != 32
    ):
        raise Problem("Ustaw ponownie źródło aktualizacji.")
    return d


def connect(m, auto=True):
    verify(m, m["repo"])
    old = channel()
    if old and old["repo"] == m["repo"] and old["key"] != m["key"]:
        raise Problem("Klucz wydawcy nie jest zgodny z zapisanym.")
    write_json(
        HOME / "channel.json", {"repo": m["repo"], "key": m["key"], "auto": bool(auto)}
    )


def verify_file(path, m):
    if inspect_exe(path) != (m["version"], m["size"], m["sha256"]):
        raise Problem("Plik jest uszkodzony lub nie odpowiada podpisanemu wydaniu.")


def candidate(m):
    return HOME / (m["sha256"] + ".exe")


def stage(m, progress=lambda _pct: None):
    c = channel()
    verify(m, c["repo"], c["key"])
    if number(m["version"]) <= number(VERSION):
        raise Problem("Ta wersja jest już zainstalowana lub starsza.")
    HOME.mkdir(parents=True, exist_ok=True)
    target = candidate(m)
    temp = HOME / (secrets.token_hex(16) + ".part")
    try:
        with (
            fetch(asset_url(c["repo"], "v" + m["version"], ASSET)) as r,
            temp.open("xb") as f,
        ):
            total = 0
            while True:
                block = r.read(256 * 1024)
                if not block:
                    break
                total += len(block)
                if total > m["size"]:
                    raise Problem("Pobrany plik jest za duży.")
                f.write(block)
                progress(total * 100 // m["size"])
            f.flush()
            os.fsync(f.fileno())
        verify_file(temp, m)
        os.replace(temp, target)
        return target
    finally:
        temp.unlink(missing_ok=True)


def launch_verified(m, mode="--trial", timeout=75):
    """Wait for a fully initialized UI before switching the active release."""
    c = channel()
    verify(m, c["repo"], c["key"])
    exe = candidate(m)
    verify_file(exe, m)
    if number(m["version"]) <= number(VERSION):
        raise Problem("Wymagana nowsza wersja.")
    nonce = secrets.token_hex(16)
    ready = HOME / (nonce + ".ready")
    go = HOME / (nonce + ".go")
    child = subprocess.Popen([str(exe), mode, nonce], cwd=HOME)
    try:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if child.poll() is not None:
                break
            if ready.is_file():
                if ready.read_text(encoding="ascii") != m["version"]:
                    break
                if channel() != c:
                    raise Problem("Źródło zostało zmienione podczas aktualizacji.")
                if mode == "--trial":
                    write_json(HOME / "active.json", m)
                go.touch()
                return
            time.sleep(0.15)
        raise Problem(
            "Nowa wersja nie wystartowała. Pozostawiono dotychczasową aplikację."
        )
    finally:
        ready.unlink(missing_ok=True)


def handshake(nonce, timeout=90):
    if not re.fullmatch("[0-9a-f]{32}", nonce):
        return False
    ready = HOME / (nonce + ".ready")
    go = HOME / (nonce + ".go")
    temp = ready.with_suffix(".tmp")
    temp.write_text(VERSION, encoding="ascii")
    os.replace(temp, ready)
    end = time.monotonic() + timeout
    try:
        while time.monotonic() < end:
            if go.exists():
                return True
            time.sleep(0.1)
        return False
    finally:
        go.unlink(missing_ok=True)
        ready.unlink(missing_ok=True)


def redirect():
    active = read_json(HOME / "active.json")
    if not active:
        return False
    c = channel()
    if not c or active.get("repo") != c["repo"]:
        return False
    verify(active, c["repo"], c["key"])
    if number(active["version"]) <= number(VERSION):
        return False
    launch_verified(active, "--redirect")
    return True
