# -*- coding: utf-8 -*-
"""Easing'li (~16 ms) renk, sayı ve gradyan geçişleri + pencere küçültülünce otomatik duraklatma."""

STEP_MS = 16
_PAUSED = False


def set_animations_paused(paused: bool):
    """Pencere simge durumuna küçültüldüğünde animasyonları duraklatarak CPU kullanımını keser."""
    global _PAUSED
    _PAUSED = paused


def animations_paused() -> bool:
    return _PAUSED


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    r, g, b = (max(0, min(255, int(round(v)))) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def lerp_color(start_hex: str, end_hex: str, progress: float) -> str:
    t = max(0.0, min(1.0, progress))
    r1, g1, b1 = hex_to_rgb(start_hex)
    r2, g2, b2 = hex_to_rgb(end_hex)
    return rgb_to_hex((r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t))


def sample_gradient(stops: tuple[tuple[float, str], ...], ratio: float) -> str:
    """Çok duraklı dikey gradyanda ratio (0.0-1.0) konumunun hex rengini hesaplar."""
    r = max(0.0, min(1.0, ratio))
    for idx in range(len(stops) - 1):
        p0, c0 = stops[idx]
        p1, c1 = stops[idx + 1]
        if r <= p1:
            span = max(1e-6, p1 - p0)
            return lerp_color(c0, c1, (r - p0) / span)
    return stops[-1][1]


def lerp_gradient(stops_a, stops_b, progress: float, ratio: float) -> str:
    """İki gradyan tanımı arasında progress oranında renk interpolasyonu yapar."""
    return lerp_color(sample_gradient(stops_a, ratio), sample_gradient(stops_b, ratio), progress)


def ease_out_cubic(t: float) -> float:
    inv = 1.0 - max(0.0, min(1.0, t))
    return 1.0 - inv * inv * inv


class AnimationHandle:
    """Tek bir after() animasyon döngüsünü güvenli biçimde yönetir ve iptal eder."""

    def __init__(self, widget):
        self._widget = widget
        self._after_id: str | None = None

    def cancel(self):
        if self._after_id is not None:
            try:
                self._widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def schedule(self, delay_ms: int, callback):
        self.cancel()
        try:
            self._after_id = self._widget.after(delay_ms, callback)
        except Exception:
            self._after_id = None


def animate_float(
    widget,
    start_val: float,
    end_val: float,
    on_step,
    duration_ms: int = 160,
    handle: AnimationHandle | None = None,
    on_done=None,
) -> AnimationHandle:
    """İki sayı arasında ease-out cubic eğrisi ve 16 ms adımlarla yumuşak geçiş yapar."""
    anim = handle or AnimationHandle(widget)
    anim.cancel()
    if _PAUSED or duration_ms <= 0:
        on_step(end_val)
        if on_done:
            on_done()
        return anim

    steps = max(1, duration_ms // STEP_MS)
    state = {"idx": 0}

    def _tick():
        if not widget.winfo_exists():
            return
        if _PAUSED:
            on_step(end_val)
            if on_done:
                on_done()
            return
        state["idx"] += 1
        t = ease_out_cubic(state["idx"] / steps)
        on_step(start_val + (end_val - start_val) * t)
        if state["idx"] < steps:
            anim.schedule(STEP_MS, _tick)
        elif on_done:
            on_done()

    anim.schedule(STEP_MS, _tick)
    return anim


def animate_color(
    widget,
    start_hex: str,
    end_hex: str,
    on_step,
    duration_ms: int = 160,
    handle: AnimationHandle | None = None,
    on_done=None,
) -> AnimationHandle:
    """İki hex renk arasında ease-out cubic eğrisiyle 16 ms adımlı geçiş yapar."""
    return animate_float(
        widget, 0.0, 1.0,
        lambda t: on_step(lerp_color(start_hex, end_hex, t)),
        duration_ms=duration_ms, handle=handle, on_done=on_done,
    )
