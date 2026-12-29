#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quantum Proxy (v4.0) giriş noktası: pywebview yerel arayüz, DWM koyu başlık, WM_SETICON ve Win32 tepsi."""

import atexit
import ctypes
import ctypes.wintypes as wintypes
import os
import sys
import threading
import time
from pathlib import Path

APP_TITLE = "Quantum Proxy"
APP_USER_MODEL_ID = "QuantumProxy.App"
IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT_DIR)).resolve() if IS_FROZEN else ROOT_DIR


def _resolve_data_dir() -> Path:
    """Kurulu (Program Files / installed.flag) modda kullanıcı verilerini %LOCALAPPDATA%\\QuantumProxy'de tutar."""
    if not IS_FROZEN:
        return ROOT_DIR
    use_appdata = (ROOT_DIR / "installed.flag").is_file()
    if not use_appdata:
        try:
            probe = ROOT_DIR / ".qp_write_test"
            probe.write_text("1", encoding="utf-8")
            probe.unlink(missing_ok=True)
        except OSError:
            use_appdata = True
    if use_appdata:
        local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        target = local_app / "QuantumProxy"
        target.mkdir(parents=True, exist_ok=True)
        return target
    return ROOT_DIR


DATA_DIR = _resolve_data_dir()
WEB_DIR = (BUNDLE_DIR / "web") if (BUNDLE_DIR / "web").is_dir() else (ROOT_DIR / "web")
ICO_PATH = next(
    (p for p in (ROOT_DIR / "proxy_ikon.ico", BUNDLE_DIR / "proxy_ikon.ico", BUNDLE_DIR / "assets" / "uygulama.ico", ROOT_DIR / "assets" / "uygulama.ico") if p.exists()),
    ROOT_DIR / "proxy_ikon.ico",
)


def _maybe_run_internal_cli() -> bool:
    """Donmuş .exe modunda yardımcı servis veya yönetici kurulum bayraklarını arayüz açmadan yürütür."""
    if len(sys.argv) < 2:
        return False
    mode = sys.argv[1].strip().lower()
    if mode == "--check-package":
        import tempfile
        from api import QuantumAPI
        from core.engine import ProxyEngine
        from system.app_routes import check, configuration
        with tempfile.TemporaryDirectory() as temp:
            sample = QuantumAPI(entry_script=ROOT_DIR/"main.py",engine=ProxyEngine(data_dir=Path(temp)))
            import segno
            if not segno.make("https://portal.example.org/",micro=False).png_data_uri().startswith("data:image/png"):
                raise RuntimeError("QR bileşeni eksik")
            from acme import client, challenges
            from winrt.windows.networking.connectivity import NetworkInformation
            from winrt.windows.networking.networkoperators import NetworkOperatorTetheringManager
            from winrt.windows.foundation import Uri
            from winrt.windows.foundation import collections
            from winrt.windows.networking import HostName
            if not HostName("192.168.137.1").canonical_name:
                raise RuntimeError("Hotspot cihaz bileşeni eksik")
            from core.guest_portal import dns
            from core.portal_tls import x509
            if not dns.message.make_query("localhost","A").to_wire() or not x509.DNSName("localhost"):
                raise RuntimeError("DNS veya TLS bileşeni eksik")
            if sample.snapshot()["guest"]["active"]:
                raise RuntimeError("Misafir Ağı başlangıç durumu hatalı")
            if not isinstance(sample.snapshot()["network"]["native"]["profiles"],dict):
                raise RuntimeError("Uygulama profilleri eksik")
            for asset in ("index.html","js/network.js","js/guests.js","js/panels.js","js/certificates.js","js/language.js","css/dashboard.css"):
                if not (WEB_DIR/asset).is_file():
                    raise RuntimeError(asset)
            check(configuration({"sample-app.exe":"wifi","sample-two.exe":"ethernet"},
                                {"wifi":"Wi-Fi","ethernet":"Ethernet 2"}))
        return True
    if mode == "--guest-gate":
        from system.guest_session import helper
        helper(sys.argv[2:])
        return True
    if mode == "--app-routes":
        from system.app_routes import helper
        helper(sys.argv[2:])
        return True
    if mode == "--vpn-helper":
        from vpn_helper import run_helper_server

        base = Path(sys.argv[2]).resolve() if len(sys.argv) >= 3 else DATA_DIR
        run_helper_server(base)
        return True
    if mode in ("--vpn-perm-install", "--vpn-perm-uninstall"):
        from system.vpn_perm import run_cli_action

        flag = "--install" if mode == "--vpn-perm-install" else "--uninstall"
        base = Path(sys.argv[2]).resolve() if len(sys.argv) >= 3 else DATA_DIR
        run_cli_action(flag, base)
        return True
    return False


if __name__ == "__main__" and _maybe_run_internal_cli():
    sys.exit(0)

import webview

from api import QuantumAPI
from chrome import apply_win11_window_chrome as _apply_chrome, get_hwnd
from system.winint import WinTrayIcon

# pywebview 6.2.1 WinForms arka ucunda frameless=True FormBorderStyle.None kullanır ve kenar boyutlandırmayı kapatır.
# Kararlılık için yerel Windows 11 çerçevesi + DWM başlık çubuğu (sayfa üst rengiyle dikişsiz) + yuvarlak köşe kullanılır.
USE_FRAMELESS = False


def _set_app_user_model_id():
    """Görev çubuğunda Python yerine Quantum Proxy simgesinin görünmesini sağlar."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def _get_native_hwnd(window) -> int:
    return get_hwnd(window)


def apply_win11_window_chrome(window, dark_mode: bool = True):
    """Koyu/açık mod, yuvarlak köşe, sayfa üst rengiyle aynı başlık/kenarlık rengi ve simge (bkz. chrome.py)."""
    top_hex = "#7A3041" if dark_mode else "#F2D4DC"
    _apply_chrome(window, ICO_PATH, top_hex=top_hex, dark_mode=dark_mode)


def _sync_root_logo():
    """Kök klasördeki proxy_logo.png dosyasını web/assets/proxy_logo.png ile güncel tutar."""
    src = ROOT_DIR / "proxy_logo.png"
    dst = WEB_DIR / "assets" / "proxy_logo.png"
    if src.exists():
        try:
            if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime or src.stat().st_size != dst.stat().st_size:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
        except Exception:
            pass


def main():
    _set_app_user_model_id()
    _sync_root_logo()
    entry = Path(sys.executable).resolve() if IS_FROZEN else Path(__file__).resolve()
    api = QuantumAPI(entry_script=entry, data_dir=DATA_DIR)
    api.start_background()

    is_dark_boot = api.engine.ui_theme != "light"
    window = webview.create_window(
        title=APP_TITLE,
        url=str(WEB_DIR / "index.html"),
        js_api=api,
        width=1180,
        height=760,
        min_size=(1000, 680),
        resizable=True,
        frameless=USE_FRAMELESS,
        easy_drag=False,
        background_color="#0A1019" if is_dark_boot else "#EEF2F8",
        text_select=False,
    )

    state = {"tray": None, "closing": False}

    def restore_from_tray():
        if state["tray"]:
            state["tray"].hide()
        try:
            form = getattr(window, "native", None)
            if form is not None:
                from System import Action

                def _show_win():
                    try:
                        form.Show()
                        form.WindowState = type(form.WindowState).Normal
                        form.Activate()
                    except Exception:
                        pass

                form.Invoke(Action(_show_win))
            else:
                window.show()
                window.restore()
            hwnd = get_hwnd(window)
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(hwnd)
        except Exception:
            try:
                window.show()
            except Exception:
                pass

    def toggle_from_tray():
        if api.engine.running:
            api.stop_proxy()
        else:
            api.start_proxy()

    def exit_cleanly():
        if state["closing"]:
            return
        state["closing"] = True
        if state["tray"]:
            state["tray"].hide()
        api.shutdown()
        try:
            window.destroy()
        except Exception:
            pass

    def minimize_to_tray():
        ok = bool(state["tray"].show()) if state["tray"] else False
        if not ok:
            return False
        try:
            form = getattr(window, "native", None)
            if form is not None:
                from System import Action
                form.Invoke(Action(form.Hide))
            else:
                window.hide()
            return True
        except Exception:
            return False

    tray = WinTrayIcon(
        APP_TITLE,
        on_show=restore_from_tray,
        on_toggle=toggle_from_tray,
        on_exit=exit_cleanly,
        icon_path=ICO_PATH if ICO_PATH.exists() else None,
    )
    tray.attach_window(window)
    state["tray"] = tray
    api.attach_window(
        window,
        frameless=USE_FRAMELESS,
        on_tray=minimize_to_tray,
        on_close=exit_cleanly,
        on_notify=tray.notify,
    )
    atexit.register(exit_cleanly)

    def _register_session_end_hook():
        """Windows oturum kapatma / yeniden başlatma sırasında sistem proxy'sini ve VPN'i temiz geri alır."""
        try:
            from Microsoft.Win32 import SessionEndingEventHandler, SystemEvents

            def _on_session_ending(sender, args):
                try:
                    api.shutdown()
                except Exception:
                    pass

            SystemEvents.SessionEnding += SessionEndingEventHandler(_on_session_ending)
        except Exception:
            pass

    def _on_shown():
        # DWM başlık rengi ve WM_SETICON'ı hem hemen hem WinForms tema kurulumundan sonra uygula
        apply_win11_window_chrome(window, dark_mode=is_dark_boot)
        _register_session_end_hook()

        if sys.argv[1:]==["--resume-portal"]:
            def resume_portal():
                result = api.guest_action("start")
                if not result["ok"]:
                    api._guest_notice("Erişim Portalı başlatılamadı. "+result["mesaj"])
                    return
                if not api.engine.running:
                    api.start_proxy()
            threading.Thread(target=resume_portal,daemon=True).start()

        def _reapply():
            time.sleep(0.25)
            apply_win11_window_chrome(window, dark_mode=(api.engine.ui_theme != "light"))

        threading.Thread(target=_reapply, daemon=True).start()

    def _on_closed():
        if not state["closing"]:
            state["closing"] = True
            tray.hide()
            api.shutdown()

    window.events.shown += _on_shown
    window.events.closing += _on_closed
    window.events.closed += _on_closed

    webview.start(
        http_server=True,
        icon=str(ICO_PATH) if ICO_PATH.exists() else None,
        debug=False,
    )


if __name__ == "__main__":
    main()
