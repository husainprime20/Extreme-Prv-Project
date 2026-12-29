"""In-game FPS overlay: a small click-through window pinned to the
emulator window's corner, showing real measured FPS (from gfxinfo).

Placed with overlay_rect_for(), a pure function, so it is tested without
Qt. Qt is imported lazily so off-Windows/off-Qt environments can still
import the geometry helper (this module must never crash the app on
non-Windows machines).
"""


def overlay_rect_for(win_x: int, win_y: int, win_w: int, win_h: int,
                     overlay_w: int = 230, overlay_h: int = 56) -> tuple[int, int, int, int]:
    """Top-left (x, y, w, h) of the overlay inside an emulator window."""
    w = min(overlay_w, max(0, win_w - 24))
    h = min(overlay_h, max(0, win_h - 24))
    if w <= 0 or h <= 0 or win_w <= 0 or win_h <= 0:
        return (0, 0, 0, 0)
    return (win_x + 12, win_y + 12, w, h)


class FpsOverlay:
    """Click-through always-on-top widget. Constructed lazily on Windows."""

    def __init__(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

        self._widget = QWidget(None,
                                        Qt.WindowType.FramelessWindowHint
                                        | Qt.WindowType.WindowStaysOnTopHint
                                        | Qt.WindowType.Tool)
        self._widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        lay = QVBoxLayout(self._widget)
        lay.setContentsMargins(10, 6, 10, 6)
        self._lbl = QLabel("— FPS", self._widget)
        self._lbl.setStyleSheet(
            "color:#7CFC98;font-size:15px;font-weight:bold;"
            "background:rgba(10,10,14,170);border-radius:8px;padding:6px 10px;")
        lay.addWidget(self._lbl)

    def set_stats(self, fps, frame_ms) -> None:
        self._lbl.setText(f"{fps} FPS  •  {frame_ms} ms")

    def place_over(self, win_rect) -> None:
        x, y, w, h = overlay_rect_for(*win_rect)
        if w <= 0:
            self.hide_overlay()
            return
        self._widget.resize(w, h)
        self._widget.move(x, y)
        self._widget.show()

    def hide_overlay(self) -> None:
        self._widget.hide()
