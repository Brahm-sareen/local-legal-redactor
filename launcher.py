"""
Desktop shell for the Local Legal Redactor.

Starts Streamlit on a random loopback port, then displays it in a native
macOS window (WKWebView) instead of a browser tab. Closing the window stops
Streamlit. Nothing here reaches the network: the window talks to a socket on
127.0.0.1 that only this machine can see.

Run directly (`python launcher.py`) or via the .app bundle built by
build_mac_app.sh.
"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import webview

HERE = Path(__file__).resolve().parent
APP_TITLE = "Local Legal Redactor"
STARTUP_TIMEOUT_S = 180  # first launch loads a ~400MB NER model from disk

_SPLASH = """
<html><head><meta charset="utf-8"><style>
  html,body{height:100%;margin:0}
  body{display:flex;flex-direction:column;align-items:center;justify-content:center;
       font:15px -apple-system,BlinkMacSystemFont,sans-serif;color:#3c4043;
       background:#fafafa;-webkit-user-select:none}
  .lock{font-size:44px;margin-bottom:18px}
  .sub{color:#80868b;font-size:13px;margin-top:8px;text-align:center;max-width:340px;line-height:1.5}
  @media (prefers-color-scheme:dark){body{background:#1c1c1e;color:#e8eaed}.sub{color:#9aa0a6}}
</style></head><body>
  <div class="lock">&#128274;</div>
  <div><b>Starting the redactor&hellip;</b></div>
  <div class="sub">Loading the language model. This takes a few seconds &mdash;
  longer the very first time.</div>
</body></html>
"""

_FAILED = """
<html><head><meta charset="utf-8"><style>
  body{font:15px -apple-system,sans-serif;padding:40px;color:#3c4043;line-height:1.6}
  code{background:#f1f3f4;padding:2px 6px;border-radius:4px;font-size:13px}
</style></head><body>
  <h3>The redactor didn't start</h3>
  <p>Nothing was sent anywhere &mdash; it simply failed to launch on this Mac.</p>
  <p>The details are in <code>~/Library/Logs/LocalRedactor.log</code>. Send that
  file to whoever gave you this app.</p>
</body></html>
"""


def _free_port() -> int:
    """Let the OS pick an unused port, so two copies can't collide."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _server_is_up(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _start_streamlit(port: int) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable, "-m", "streamlit", "run", str(HERE / "app.py"),
            "--server.port", str(port),
            "--server.address", "127.0.0.1",
            "--server.headless", "true",          # don't also open a browser tab
            "--server.fileWatcherType", "none",
            "--browser.gatherUsageStats", "false",  # no telemetry, ever
        ],
        cwd=str(HERE),
        stdout=sys.stdout,
        stderr=sys.stderr,
        stdin=subprocess.DEVNULL,
    )


def _name_the_app_in_the_dock() -> None:
    """
    Without this the Dock and the menu bar label the app "python", because the
    process is the venv interpreter rather than the .app's own executable.
    Cosmetic only — a failure here must never stop the app from opening.
    """
    icns = os.environ.get("REDACTOR_ICNS") or str(HERE / "icon.icns")
    try:
        from AppKit import NSApplication, NSImage
        from Foundation import NSBundle

        info = NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info["CFBundleName"] = APP_TITLE
        if Path(icns).exists():
            image = NSImage.alloc().initByReferencingFile_(icns)
            if image is not None:
                NSApplication.sharedApplication().setApplicationIconImage_(image)
    except Exception as exc:  # noqa: BLE001 - cosmetic, never fatal
        print(f"could not set Dock name/icon: {exc}", file=sys.stderr)


def main() -> int:
    port = _free_port()
    server = _start_streamlit(port)
    _name_the_app_in_the_dock()

    window = webview.create_window(
        APP_TITLE,
        html=_SPLASH,
        width=1150,
        height=860,
        min_size=(760, 620),
    )

    def swap_in_app(win) -> None:
        deadline = time.monotonic() + STARTUP_TIMEOUT_S
        while time.monotonic() < deadline:
            if server.poll() is not None:      # Streamlit died on the way up
                break
            if _server_is_up(port):
                win.load_url(f"http://127.0.0.1:{port}")
                return
            time.sleep(0.25)
        win.load_html(_FAILED)

    try:
        webview.start(swap_in_app, window)     # blocks until the window closes
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
