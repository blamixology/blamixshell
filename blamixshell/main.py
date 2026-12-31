"""Entry point: unlock (or create) the vault, then show the main window."""
from __future__ import annotations

import os
import sys


def main() -> None:
    # BlamixShell.exe mcp: the MCP server for AI assistants, over the pipes we were started with
    if len(sys.argv) > 1 and sys.argv[1] in ("mcp", "--mcp"):
        from . import mcp_server
        sys.exit(mcp_server.main("--allow-run" in sys.argv[2:]))
    from .handoff import parse_args
    request = parse_args(sys.argv[1:])        # --connect <server or user@host:port> [--key FILE] [--jump SERVER]
    # Chromium flags must be set before QtWebEngine starts
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-logging --log-level=3")
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BlamixShell.SSH.1")
        except Exception:
            pass

    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtGui import QIcon
    import PySide6.QtWebEngineWidgets  # noqa: F401  (must load before QApplication)
    from PySide6.QtWidgets import QApplication, QDialog

    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName("BlamixShell")
    app.setOrganizationName("BlamixShell")

    from .app import MainWindow
    from .dialogs import UnlockDialog
    from .models import Store
    from .paths import assets_dir, default_vault_path, set_vault_path, vault_path
    from .settings import Settings
    from .theme import apply_palette, set_theme
    from .vault import Vault, VaultError, WrongPassword

    early = Settings()                       # the look is chosen before any window is built
    set_theme(early.get("ui_theme", "Midnight"))
    apply_palette(app, early)
    ico = assets_dir() / ("app.ico" if sys.platform == "win32" else "app.png")
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    app.setDesktopFileName("blamixshell")   # matches the Linux .desktop entry

    from . import handoff
    if request and not os.environ.get("BLAMIXSHELL_SELFTEST") and handoff.send(request):
        sys.exit(0)                          # an open BlamixShell took it
    pending = [request] if request else []
    handler = {"fn": pending.append}         # until the window exists, requests wait here
    listener = handoff.listen(lambda req: handler["fn"](req))  # noqa: F841  (kept alive for the app's lifetime)

    path = vault_path()
    # a vault moved to OneDrive / a USB stick that isn't there right now: never create
    # a fresh empty vault in its place
    while path != default_vault_path() and not Vault.exists(path):
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(QMessageBox.Warning, "BlamixShell",
                          f"Your vault is set to\n{path}\nbut that file isn't there right now "
                          "(drive not connected, or still syncing?).")
        retry = box.addButton("Try again", QMessageBox.AcceptRole)
        local = box.addButton("Use the local vault instead", QMessageBox.DestructiveRole)
        box.addButton("Quit", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is retry:
            continue
        if box.clickedButton() is local:
            set_vault_path(None)
            path = vault_path()
            break
        sys.exit(0)
    create = not Vault.exists(path)
    holder: dict = {}

    def attempt(pw: str) -> str:
        try:
            if create:
                holder["store"] = Store(Vault.create(path, pw), {})
            else:
                v, data = Vault.open(path, pw)
                holder["store"] = Store(v, data)
            return ""
        except WrongPassword:
            return "Wrong master password."
        except VaultError as e:
            return str(e)
        except Exception as e:  # corrupted file etc.
            return f"Could not open the vault: {e}"

    try:  # close the PyInstaller one-file splash screen, if any
        import pyi_splash  # type: ignore
        pyi_splash.close()
    except Exception:
        pass

    if os.environ.get("BLAMIXSHELL_SELFTEST"):
        sys.exit(_selftest(app))

    # unlock with the Windows account, when it was asked for (Settings → Vault, or the unlock window)
    from . import oskey
    note = ""
    remembered = None if create else oskey.recall(path)
    if remembered is not None and attempt(remembered):
        oskey.forget()
        note = ("Windows unlock didn't work this time (was the master password changed?). Enter it once; tick "
                "“Remember” to keep it again.")
    if create or remembered is None or note:
        dlg = UnlockDialog(create, attempt, vault_path=path, note=note)
        if dlg.exec() != QDialog.Accepted:
            sys.exit(0)

    win = MainWindow(holder["store"], Settings())
    win.show()
    win.restore_session()
    handler["fn"] = win.handle_request
    for req in pending:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda r=req: win.handle_request(r))
    sys.exit(app.exec())


def _selftest(app) -> int:
    """Packaging check (CI): open the window + one terminal and verify xterm.js boots.
    Uses a throwaway in-memory vault; never touches your data."""
    import tempfile
    import time
    from pathlib import Path

    from .app import MainWindow
    from .models import Server, Store
    from .settings import Settings
    from .vault import Vault

    tmp = Path(tempfile.mkdtemp(prefix="blamixshell-selftest-"))
    store = Store(Vault.create(tmp / "v.sdv", "selftest", n_log2=10), {})
    store.upsert(Server(name="selftest", host="127.0.0.1", port=1, username="x", password="x"))
    win = MainWindow(store, Settings())
    win.show()
    win.connect_server(next(iter(store.servers)))
    pane = win.active_pane()
    end = time.time() + 30
    while time.time() < end and not pane._ready:
        app.processEvents()
        time.sleep(0.05)
    ok = pane._ready
    print("SELFTEST", "OK: terminal engine loaded" if ok else "FAILED: terminal did not load")
    pty_ok = _selftest_pty()
    ok = ok and pty_ok
    win._force_quit = True
    for p in win.all_panes():
        p.shutdown()
    return 0 if ok else 3


def _selftest_pty() -> bool:
    """Local terminals (used for AWS SSM shells): ConPTY / pty must work in the packaged app."""
    import sys
    import time
    from .pty_process import PtyProcess
    # a quick exit on purpose: the output must still arrive (macOS drops it unless handled)
    argv = ["cmd.exe", "/c", "echo pty-ok"] if sys.platform == "win32" else ["/bin/sh", "-c", "echo pty-ok; exit 3"]
    try:
        p = PtyProcess(argv, None, 80, 24)
        out, end = b"", time.time() + 15
        while b"pty-ok" not in out and time.time() < end:
            chunk = p.read()
            if not chunk:
                break
            out += chunk
        p.close()
        ok = b"pty-ok" in out
    except Exception as e:
        print("SELFTEST", f"FAILED: local terminal: {e}")
        return False
    print("SELFTEST", "OK: local terminal" if ok else "FAILED: local terminal printed nothing")
    return ok


if __name__ == "__main__":
    main()
