"""pywebview bridge for network choices and support diagnostics."""
from pathlib import Path
from system.app_routes import choices, executable


def _resp(ok: bool, mesaj: str = "", veri=None) -> dict:
    return {"ok": bool(ok), "mesaj": str(mesaj), "veri": veri}


class NetworkAPI:
    def running_apps(self):
        import psutil
        names=set()
        for proc in psutil.process_iter(["name","exe"]):
            try:
                if proc.info.get("exe"):
                    names.add(executable(proc.info.get("name")))
            except (ValueError,psutil.Error):
                continue
        return sorted(names)

    def pick_application(self):
        import webview
        if not self._window:
            return _resp(False,"Pencere hazır değil.")
        mode = webview.FileDialog.OPEN if hasattr(webview,"FileDialog") else webview.OPEN_DIALOG
        selected=self._window.create_file_dialog(mode,allow_multiple=False,file_types=("Windows uygulaması (*.exe)",))
        if not selected:
            return _resp(True)
        path=Path(selected[0] if isinstance(selected,(tuple,list)) else selected)
        try:
            if not path.is_file():
                raise ValueError("Uygulama bulunamadı.")
            return _resp(True,"",executable(path.name))
        except (ValueError,OSError):
            return _resp(False,"Geçerli bir .exe dosyası seçin.")

    def save_app_profiles(self, profiles):
        from system.app_routes import expand_profiles
        if self.app_routes.control or not self._route_lock.acquire(blocking=False):
            return _resp(False, "Önce yönlendirmeyi durdurun.")
        old=self.engine.app_profiles
        try:
            selected=expand_profiles(profiles)
            self.engine.app_profiles=selected
            self.engine.save_settings()
            self.app_routes.profiles=selected
            return _resp(True,"Uygulama seçimleri kaydedildi.",self.snapshot())
        except (OSError,ValueError) as exc:
            self.engine.app_profiles=old
            return _resp(False,str(exc))
        finally:
            self._route_lock.release()

    def external_checks(self):
        from core.diagnostics import external_checks
        return external_checks()

    def recent_vpn_quality(self):
        from core.diagnostics import vpn_history
        return vpn_history(self.vpn_store.history)

    def export_diagnostics(self):
        import json
        import webview
        if not self._window:
            return _resp(False, "Pencere hazır değil.")
        mode = webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG
        dest = self._window.create_file_dialog(mode, save_filename="quantum-tanilama.json",
                                               file_types=("JSON (*.json)",))
        if not dest:
            return _resp(True, "İptal edildi.")
        path = Path(dest[0] if isinstance(dest, (tuple, list)) else dest)
        if path.suffix.lower() != ".json":
            return _resp(False, "JSON dosyası seçin.")
        from core.diagnostics import report
        try:
            path.write_text(json.dumps(report(self.snapshot()), indent=2), encoding="utf8")
        except OSError:
            return _resp(False, "Rapor kaydedilemedi.")
        return _resp(True, "Tanılama raporu kaydedildi.")

    def _restore_after_routes(self):
        if not self._stop_evt.is_set():
            ok, message = self.sync_local_pc_adblock()
            if not ok:
                self._push_notice(message,"warning")

    def stop_app_routes(self):
        if self.app_routes.control:
            self.app_routes.stop()
            self._restore_after_routes()
        return _resp(True, "Windows yönlendirmesi geri alındı.", self.snapshot())

    def start_app_routes(self, profiles):
        if not self._route_lock.acquire(blocking=False):
            return _resp(False, "Başlatma işlemi devam ediyor.")
        try:
            return self._start_app_routes(profiles)
        finally:
            self._route_lock.release()

    def _start_app_routes(self, profiles):
        if self.app_routes.control:
            return _resp(False, "Önce mevcut oturumu durdurun.")
        try:
            selected = choices(profiles)
            self.engine.router.refresh()
            if (self.engine.router.virtual or self.vpn.adapter_ok or self.vpn.state != "Kesildi"
                    or self.smart_vpn.busy or self._vpn_user_connected):
                return _resp(False, "VPN etkinken fiziksel çıkış seçilemez.")
            self.app_routes.start(selected, self.engine.router.names)
            if self._stop_evt.is_set() or self.vpn.adapter_ok or self.vpn.state != "Kesildi":
                self.app_routes.stop()
                return _resp(False, "Bağlantı durumu değişti.")
            restored, message = self.sync_local_pc_adblock()
            if not restored:
                raise ValueError(message)
            self.engine.app_profiles = selected
            self.engine.save_settings()
            return _resp(True, "Yeni TCP ve UDP bağlantıları için etkin.", self.snapshot())
        except (OSError, ValueError, TimeoutError) as exc:
            if self.app_routes.control:
                self.app_routes.stop()
                self._restore_after_routes()
            return _resp(False, str(exc))

    def network_scan(self):
        self.engine.router.refresh()
        return dict(self.engine.router.snapshot(), native=self.app_routes.snapshot())

    def network_save(self, config):
        from core.routing import validate
        router = self.engine.router
        old = router.config
        try:
            cfg = validate(config)
            if cfg["mode"] != "off":
                router.refresh()
            router.config = cfg
            self.engine.save_settings()
        except (ValueError, OSError) as exc:
            router.config = old
            return _resp(False, str(exc))
        return _resp(True, "Yeni bağlantılar için kaydedildi.", self.snapshot())

    def verify_update(self):
        import webview
        from system.updates import verify_installer
        if not self._window:
            return _resp(False, "Pencere hazır değil.")
        mode = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        sel = self._window.create_file_dialog(mode, allow_multiple=False, file_types=("Quantum Proxy (*.exe)",))
        if not sel:
            return _resp(True, "İptal edildi.")
        return _resp(*verify_installer(Path(sel[0] if isinstance(sel,(list,tuple)) else sel)))
