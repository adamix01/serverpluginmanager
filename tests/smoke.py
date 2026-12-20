import os, tempfile, io, json, sys
from pathlib import Path
from unittest.mock import patch
import tkinter as tk

with tempfile.TemporaryDirectory() as d:
    os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = d
    import updates as u, publisher as p, manager as a, panel

    exe = Path(sys.argv[1]).resolve()
    info = u.inspect_exe(exe)
    print(info)
    assert info[0] == u.VERSION
    root = tk.Tk()
    manager = a.ServerPluginManager(root)
    panel = panel.UpdatePanel(manager, exe, "")
    manager.updater = panel
    panel.initial()
    root.update()
    assert manager.tabs.index("current") == 2
    print("UI", root.winfo_geometry())
    for t in range(3):
        manager.tabs.select(t)
        root.update()
        print(t, manager.pages[t].winfo_reqheight())
    repo = u.repository("https://github.com/Test/Manager")
    assert repo == "test/manager"
    future = str(u.number(u.VERSION)[0]+1)+".0.0"
    f = Path(d) / "dummy.exe"
    f.write_bytes(exe.read_bytes()[:512] + u.marker(future))
    m = p.sign(repo, u.inspect_exe(f), p.Ed25519PrivateKey.generate())
    u.connect(m)
    panel.found(m)
    root.update()
    assert panel.offer == m
    data = {
        "draft": False,
        "prerelease": False,
        "tag_name": "v"+future,
        "assets": [{"name": i, "state": "uploaded"} for i in [u.ASSET, u.MANIFEST]],
    }
    with patch.object(
        u,
        "fetch",
        side_effect=[
            io.BytesIO(json.dumps(data).encode()),
            io.BytesIO(u.canonical(m)),
            io.BytesIO(f.read_bytes()[:-1]),
            io.BytesIO(f.read_bytes()),
        ],
    ):
        assert u.latest(repo, m["key"]) == m
        try:
            u.stage(m)
            assert False
        except u.Problem:
            pass
        assert u.stage(m).read_bytes() == f.read_bytes()
    with patch.object(u.subprocess, "Popen") as launch:
        launch.return_value.poll.return_value = 1
        try:
            u.launch_verified(m)
            assert False
        except u.Problem:
            pass
        assert not (u.HOME / "active.json").exists()

        def ready(args, cwd):
            (cwd / (args[-1] + ".ready")).write_text(future)
            launch.return_value.poll.return_value = None
            return launch.return_value

        launch.side_effect = ready
        u.launch_verified(m)
        assert u.redirect()
    try:
        u.verify(dict(m, version="1.3.0"), repo)
        assert False
    except u.Problem:
        pass
    with patch.object(a.keyring, "get_password", return_value="dummy") as key:
        assert manager._api_token_value("url", "id") == "dummy"
        key.assert_called_with("ServerPluginManager/ControlAPI", "url|id")
        assert manager._password("host", 2022, "user")[0] == "dummy"
        key.assert_called_with("ServerPluginManager/SFTP", "host|2022|user")
    root.destroy()
    print("PASS")
