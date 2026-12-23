# -*- coding: utf-8 -*-
"""Quantum Proxy Windows güvenlik duvarı kuralları, başlangıç kaydı ve logolu Win32 sistem tepsisi."""

import ctypes
import ctypes.wintypes as wintypes
import sys
import threading
import time
from pathlib import Path

try:
    import winreg
except ImportError:
    winreg = None

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "QuantumProxy"
LEGACY_RUN_NAME = "YerelProxySunucusu"


def add_windows_firewall_rules(http_port: int, socks_port: int) -> bool:
    """UAC yönetici onayı ile QuantumProxy özel ağ gelen TCP güvenlik duvarı kurallarını ekler."""
    cmd = (
        f'/c netsh advfirewall firewall delete rule name="YerelProxy_HTTP" >nul 2>&1 & '
        f'netsh advfirewall firewall delete rule name="YerelProxy_SOCKS5" >nul 2>&1 & '
        f'netsh advfirewall firewall delete rule name="QuantumProxy_HTTP" >nul 2>&1 & '
        f'netsh advfirewall firewall delete rule name="QuantumProxy_SOCKS5" >nul 2>&1 & '
        f'netsh advfirewall firewall add rule name="QuantumProxy_HTTP" dir=in action=allow '
        f'protocol=TCP localport={http_port} profile=private & '
        f'netsh advfirewall firewall add rule name="QuantumProxy_SOCKS5" dir=in action=allow '
        f'protocol=TCP localport={socks_port} profile=private'
    )
    try:
        return ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", cmd, None, 0) > 32
    except Exception:
        return False


def is_startup_enabled() -> bool:
    """Windows açılışında Quantum Proxy otomatik başlatma kaydını kontrol eder."""
    if not winreg:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            for name in (RUN_VALUE_NAME, LEGACY_RUN_NAME):
                try:
                    winreg.QueryValueEx(key, name)
                    return True
                except FileNotFoundError:
                    continue
            return False
    except OSError:
        return False


def set_startup_enabled(enable: bool, entry_script: Path) -> bool:
    """Windows açılışında Quantum Proxy kaydını ekler veya kaldırır (eski kaydı temizler)."""
    if not winreg:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, LEGACY_RUN_NAME)
            except FileNotFoundError:
                pass
            if enable:
                if getattr(sys, "frozen", False) or entry_script.suffix.lower() == ".exe":
                    cmd = f'"{entry_script.resolve()}"'
                else:
                    py_exe = Path(sys.executable)
                    pythonw = py_exe.with_name("pythonw.exe")
                    exe_path = str(pythonw if pythonw.exists() else py_exe)
                    cmd = f'"{exe_path}" "{entry_script.resolve()}"'
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
    ]


class WinTrayIcon:
    """WinForms NotifyIcon (birincil) veya 64-bit güvenli Win32 Shell_NotifyIconW sistem tepsisi ikonu."""

    WM_USER_TRAY = 0x0400 + 20
    WM_COMMAND = 0x0111
    WM_DESTROY = 0x0002
    WM_LBUTTONUP = 0x0202
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205
    NIM_ADD = 0x00000000
    NIM_DELETE = 0x00000002
    NIF_ALL = 0x00000001 | 0x00000002 | 0x00000004
    IDI_APPLICATION = 32512
    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010

    def __init__(self, tooltip: str, on_show, on_toggle, on_exit, icon_path: Path | None = None):
        self.tooltip = tooltip[:63]
        self.on_show = on_show
        self.on_toggle = on_toggle
        self.on_exit = on_exit
        self.icon_path = Path(icon_path) if icon_path else None
        self._window = None
        self._wf_icon = None
        self._wf_menu = None
        self._hwnd = None
        self._active = False
        self._wndproc_ref = None

    def attach_window(self, window):
        """pywebview WinForms penceresini bağlar (tepsi ikonu güvenilir şekilde UI thread'de açılır)."""
        self._window = window

    def show(self) -> bool:
        if self._active:
            return True
        if self._try_winforms_show():
            self._active = True
            return True
        # WinForms yoksa Win32 fallback
        ready_evt = threading.Event()
        ok_holder = {"ok": False}
        self._active = True
        threading.Thread(target=self._run_loop, args=(ready_evt, ok_holder), daemon=True).start()
        ready_evt.wait(timeout=2.0)
        if not ok_holder["ok"]:
            self._active = False
        return ok_holder["ok"]

    def _try_winforms_show(self) -> bool:
        form = getattr(self._window, "native", None) if self._window else None
        if form is None:
            return False
        try:
            import clr
            clr.AddReference("System.Windows.Forms")
            clr.AddReference("System.Drawing")
            from System import Action
            from System.Drawing import Icon as WFDrawingIcon, SystemIcons
            from System.Windows.Forms import ContextMenuStrip, MouseButtons, NotifyIcon

            done = threading.Event()
            res = {"ok": False}

            def _create():
                try:
                    if self._wf_icon is None:
                        ni = NotifyIcon()
                        if self.icon_path and self.icon_path.exists():
                            ni.Icon = WFDrawingIcon(str(self.icon_path))
                        else:
                            ni.Icon = SystemIcons.Application
                        ni.Text = self.tooltip
                        menu = ContextMenuStrip()
                        item_show = menu.Items.Add("Quantum Proxy'yi Göster")
                        item_show.Click += lambda _s, _e: self.on_show()
                        item_tog = menu.Items.Add("Proxy Başlat / Durdur")
                        item_tog.Click += lambda _s, _e: self.on_toggle()
                        menu.Items.Add("-")
                        item_exit = menu.Items.Add("Çıkış")
                        item_exit.Click += lambda _s, _e: self.on_exit()
                        ni.ContextMenuStrip = menu
                        ni.MouseClick += lambda _s, e: self.on_show() if e.Button == MouseButtons.Left else None
                        ni.DoubleClick += lambda _s, _e: self.on_show()
                        self._wf_menu = menu
                        self._wf_icon = ni
                    self._wf_icon.Visible = True
                    res["ok"] = True
                except Exception:
                    res["ok"] = False
                finally:
                    done.set()

            form.Invoke(Action(_create))
            done.wait(timeout=2.0)
            return res["ok"]
        except Exception:
            return False

    def hide(self):
        self._active = False
        form = getattr(self._window, "native", None) if self._window else None
        if self._wf_icon is not None and form is not None:
            try:
                from System import Action

                def _hide():
                    try:
                        if self._wf_icon is not None:
                            self._wf_icon.Visible = False
                    except Exception:
                        pass

                form.Invoke(Action(_hide))
                return
            except Exception:
                pass
        if self._hwnd:
            try:
                ctypes.windll.user32.PostMessageW(self._hwnd, self.WM_DESTROY, 0, 0)
            except Exception:
                pass

    def notify(self, title: str, message: str, kind: str = "info") -> bool:
        """Windows sistem tepsisi üzerinden masaüstü bildirimi (balloon/toast) gösterir."""
        form = getattr(self._window, "native", None) if self._window else None
        if form is None:
            return False
        clean_title = str(title or "Quantum Proxy")[:60]
        clean_msg = str(message or "")[:220]
        if not clean_msg:
            return False
        try:
            import clr
            clr.AddReference("System.Windows.Forms")
            clr.AddReference("System.Drawing")
            from System import Action
            from System.Drawing import Icon as WFDrawingIcon, SystemIcons
            from System.Windows.Forms import NotifyIcon, ToolTipIcon

            done = threading.Event()
            res = {"ok": False}

            def _show_tip():
                try:
                    was_visible = bool(self._wf_icon is not None and self._wf_icon.Visible)
                    if self._wf_icon is None:
                        ni = NotifyIcon()
                        if self.icon_path and self.icon_path.exists():
                            ni.Icon = WFDrawingIcon(str(self.icon_path))
                        else:
                            ni.Icon = SystemIcons.Application
                        ni.Text = self.tooltip
                        ni.MouseClick += lambda _s, _e: self.on_show()
                        self._wf_icon = ni
                    if not was_visible:
                        self._wf_icon.Visible = True
                    ico = (
                        ToolTipIcon.Error if kind == "error"
                        else ToolTipIcon.Warning if kind == "warning"
                        else ToolTipIcon.Info
                    )
                    self._wf_icon.ShowBalloonTip(4000, clean_title, clean_msg, ico)
                    res["ok"] = True
                except Exception:
                    res["ok"] = False
                finally:
                    done.set()

            form.Invoke(Action(_show_tip))
            done.wait(timeout=2.0)
            return res["ok"]
        except Exception:
            return False

    def _load_hicon(self, user32):
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        if self.icon_path and self.icon_path.exists():
            hicon = user32.LoadImageW(None, str(self.icon_path), self.IMAGE_ICON, 16, 16, self.LR_LOADFROMFILE)
            if hicon:
                return hicon, True
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
        user32.LoadIconW.restype = wintypes.HANDLE
        return user32.LoadIconW(None, ctypes.cast(self.IDI_APPLICATION, wintypes.LPCWSTR)), False

    def _show_context_menu(self, hwnd):
        user32 = ctypes.windll.user32
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, 0, 1001, "Quantum Proxy'yi Göster")
        user32.AppendMenuW(menu, 0, 1002, "Proxy Başlat / Durdur")
        user32.AppendMenuW(menu, 0, 1003, "Çıkış")
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        user32.TrackPopupMenu(menu, 0x0020, pt.x, pt.y, 0, hwnd, None)
        user32.DestroyMenu(menu)

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        user32 = ctypes.windll.user32
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        if msg == self.WM_USER_TRAY:
            if lparam in (self.WM_LBUTTONUP, self.WM_LBUTTONDBLCLK):
                self.on_show()
            elif lparam == self.WM_RBUTTONUP:
                self._show_context_menu(hwnd)
            return 0
        if msg == self.WM_COMMAND:
            actions = {1001: self.on_show, 1002: self.on_toggle, 1003: self.on_exit}
            cb = actions.get(wparam & 0xFFFF)
            if cb:
                cb()
            return 0
        if msg == self.WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _run_loop(self, ready_evt: threading.Event, ok_holder: dict):
        user32, kernel32, shell32 = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.windll.shell32
        self._wndproc_ref = WNDPROC(self._wnd_proc)
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = f"QuantumProxyTray_{int(time.time() * 1000)}"

        wc = _WNDCLASSW(lpfnWndProc=self._wndproc_ref, hInstance=hinst, lpszClassName=cls_name)
        user32.RegisterClassW(ctypes.byref(wc))
        user32.CreateWindowExW.restype = wintypes.HWND
        hwnd = user32.CreateWindowExW(0, cls_name, cls_name, 0, 0, 0, 0, 0, 0, 0, hinst, None)
        self._hwnd = hwnd

        hicon, owned_icon = self._load_hicon(user32)
        nid = _NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(_NOTIFYICONDATAW),
            hWnd=hwnd,
            uID=1,
            uFlags=self.NIF_ALL,
            uCallbackMessage=self.WM_USER_TRAY,
            hIcon=hicon,
            szTip=self.tooltip,
        )
        ok_holder["ok"] = bool(hwnd) and bool(shell32.Shell_NotifyIconW(self.NIM_ADD, ctypes.byref(nid)))
        ready_evt.set()
        if not ok_holder["ok"]:
            return

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        shell32.Shell_NotifyIconW(self.NIM_DELETE, ctypes.byref(nid))
        if owned_icon and hicon:
            user32.DestroyIcon(hicon)
        user32.DestroyWindow(hwnd)
        user32.UnregisterClassW(cls_name, hinst)
        self._hwnd = None
        self._active = False
