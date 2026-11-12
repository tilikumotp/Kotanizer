"""Start the local API and show it in a native pywebview window."""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

from app.config import settings

LOG_DIR = settings.data_dir / "logs"


def _setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    # Windowed PyInstaller builds have no console: stdout/stderr are None and
    # uvicorn's formatter crashes on `None.isatty()`. Route them to a file.
    if sys.stdout is None or sys.stderr is None:
        stream = open(LOG_DIR / "console.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    from loguru import logger

    logger.add(LOG_DIR / "kotanizer.log", rotation="5 MB", retention=3, encoding="utf-8", backtrace=True)


def _show_error(message: str) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "Kotanizer", 0x10)  # MB_ICONERROR
    else:
        print(message, file=sys.stderr)


def _already_running() -> bool:
    """Named mutex: a second launch must not fight the first one over the port and database."""
    if sys.platform != "win32":
        return False
    import ctypes

    kernel32 = ctypes.windll.kernel32
    # Handle is intentionally kept for the process lifetime.
    _already_running.handle = kernel32.CreateMutexW(None, False, "Local\\KotanizerSingleInstance")
    return kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


def _pick_port(host: str, preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((host, port))
                return probe.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("Boş bir yerel port bulunamadı.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch Kotanizer desktop")
    parser.add_argument("--context-path", type=Path)
    parser.add_argument("--browser", action="store_true", help="Open the local UI in the system browser")
    arguments = parser.parse_args()

    if _already_running():
        # ponytail: just inform the user; forwarding --context-path to the running window needs IPC.
        _show_error("Kotanizer zaten açık. Lütfen görev çubuğundaki pencereyi kullanın.")
        return

    import httpx
    import uvicorn
    from loguru import logger

    # Must happen before importing app.main: CORS origins are built from settings.port.
    settings.port = _pick_port(settings.host, settings.port)
    from app.main import app

    config = uvicorn.Config(app, host=settings.host, port=settings.port, log_level="info")
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, name="kotanizer-api", daemon=True)
    server_thread.start()
    base_url = f"http://{settings.host}:{settings.port}"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and server_thread.is_alive():
        try:
            response = httpx.get(f"{base_url}/api/health", timeout=0.5)
            if response.is_success:
                break
            time.sleep(0.2)
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        server.should_exit = True
        raise RuntimeError("Yerel servis 30 saniye içinde başlatılamadı.")

    if arguments.context_path is not None:
        query_path = arguments.context_path.expanduser().resolve()
        target = f"{base_url}/?{urlencode({'path': str(query_path)})}"
    else:
        target = base_url
    logger.info("Kotanizer UI ready at {}", target)
    if arguments.browser:
        import webbrowser
        webbrowser.open(target)
        try:
            while server_thread.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            server.should_exit = True
        return
    try:
        import webview
    except ImportError as exc:
        server.should_exit = True
        raise RuntimeError("Install pywebview to launch the native desktop window") from exc

    class DesktopBridge:
        """Native Python bridge exposed to JavaScript in pywebview."""

        def pick_folder(self) -> str:
            try:
                from app.main import _pick_folder_native

                return _pick_folder_native()
            except Exception as exc:
                logger.warning("DesktopBridge.pick_folder error: {}", exc)
            return ""

        def confirm(self, message: str, title: str = "Kotanizer") -> bool:
            """Native modal yes/no dialog; `window.confirm` is unreliable inside WebView2."""
            import ctypes

            MB_ICONQUESTION = 0x20
            MB_YESNO = 0x04
            MB_TOPMOST = 0x40000
            IDYES = 6
            result = ctypes.windll.user32.MessageBoxW(
                None, message, title, MB_ICONQUESTION | MB_YESNO | MB_TOPMOST
            )
            return result == IDYES

    try:
        bridge = DesktopBridge()
        webview.create_window(
            "Kotanizer",
            target,
            width=1440,
            height=920,
            min_size=(1024, 700),
            js_api=bridge,
        )
        webview.start()
    finally:
        server.should_exit = True
        server_thread.join(timeout=10)


if __name__ == "__main__":
    _setup_logging()
    try:
        main()
    except Exception as error:  # noqa: BLE001 - last-resort handler for a windowed app
        from loguru import logger

        logger.exception("Kotanizer failed to start")
        _show_error(f"Kotanizer başlatılamadı:\n{error}\n\nAyrıntılar: {LOG_DIR / 'kotanizer.log'}")
        sys.exit(1)
