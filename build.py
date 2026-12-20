"""Cross-build a self-contained manager. See README.md for the input layout."""

from pathlib import Path
import os, sys, zipfile, hashlib, subprocess, runpy

root = Path(__file__).resolve().parent
tools = Path(sys.argv[1]).resolve()
py = tools / "pywin" / "cpython-3.13.18-windows-x86_64-none"
version = runpy.run_path(str(root / "app/version.py"))["VERSION"]
binout = Path(sys.argv[2]).resolve()
binout.mkdir(parents=True, exist_ok=True)
gh = tools / "ghwin.zip"
assert (
    hashlib.sha256(gh.read_bytes()).hexdigest()
    == "b95bf2d953e3bf497bb2c0aed97ffcc5ed8471b80f0920d663a92a6111f05135"
)
bundle = root / "launcher/runtime.zip"


def add_file(path, name):
    if (
        path.is_file()
        and not path.is_symlink()
        and "__pycache__" not in path.parts
        and path.suffix not in (".pyc", ".pyo")
    ):
        z.write(path, name)


with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    for p in sorted(py.rglob("*")):
        r = p.relative_to(py)
        if r.parts[0] in (
            "include",
            "libs",
            "Scripts",
            "python",
            "BUILD",
        ) or r.as_posix().startswith(
            ("Lib/site-packages/", "Lib/idlelib/", "Lib/ensurepip/", "tcl/tk8.6/demos/")
        ):
            continue
        add_file(p, r.as_posix())
    for p in sorted((tools / "pylibs").rglob("*")):
        r = p.relative_to(tools / "pylibs")
        if r.parts[0] == "bin" or p.name in (
            "uv_cache.json",
            "direct_url.json",
            "uv_build.json",
            "RECORD",
        ):
            continue
        add_file(p, "Lib/site-packages/" + r.as_posix())
    for p in sorted((root / "app").glob("*.py")):
        add_file(p, "app/" + p.name)
    add_file(root / "GO-LICENSE.txt", "go-LICENSE.txt")
    with zipfile.ZipFile(gh) as arch:
        z.writestr("github/gh.exe", arch.read("bin/gh.exe"))
        z.writestr("github/LICENSE", arch.read("LICENSE"))
    assert len(set(n.lower() for n in z.namelist())) == len(z.namelist())
    for required in [
        "pythonw.exe",
        "DLLs/_tkinter.pyd",
        "Lib/tkinter/__init__.py",
        "Lib/site-packages/paramiko/__init__.py",
        "Lib/site-packages/keyring/__init__.py",
        "Lib/site-packages/cryptography/hazmat/bindings/_rust.pyd",
        "app/start.py",
        "tcl/tk8.6/tk.tcl",
        "github/gh.exe",
    ]:
        assert required in z.namelist(), required
exe = binout / f"ServerPluginManager-{version}-Windows-x64.exe"
subprocess.run(
    [
        "go",
        "build",
        "-trimpath",
        "-buildvcs=false",
        "-ldflags=-H=windowsgui -s -w",
        "-o",
        str(exe),
        "main.go",
    ],
    cwd=root / "launcher",
    check=True,
    env={**os.environ, "GOOS": "windows", "GOARCH": "amd64", "CGO_ENABLED": "0"},
)
with exe.open("ab") as f:
    f.write(f"\nSPM-WIN64-RELEASE:{version}\n".encode("ascii"))
print(exe, exe.stat().st_size, hashlib.sha256(exe.read_bytes()).hexdigest())
