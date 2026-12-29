"""Visual keymapping editor (BlueStacks-style drag-and-bind).

The canvas shows a landscape phone screen. Controls are circles you
drag into place over where the matching on-screen buttons sit in your
game. Click a control, then "Bind key" and press a keyboard key (or
choose a mouse button) on the right-hand panel.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.core.keymap import (
    MOUSE_KEYS,
    Control,
    KeymapProfile,
    clamp01,
    new_id,
    normalize_key,
)
from app.core.keymap import KeymapStore
from app.core.macro import Macro, MacroRecorder, play_macro

ACCENT = QColor("#ff9100")
ACCENT_DIM = QColor(255, 145, 0, 90)
TEXT = QColor("#dfe7f5")
MUTED = QColor("#8b96ad")


def qt_key_to_name(key_code: int) -> str | None:
    """Map a Qt.Key_* value to our normalized key names."""
    from PySide6.QtCore import Qt as _Qt

    special = {
        _Qt.Key.Key_Space: "SPACE",
        _Qt.Key.Key_Tab: "TAB",
        _Qt.Key.Key_Escape: "ESCAPE",
        _Qt.Key.Key_Enter: "ENTER",
        _Qt.Key.Key_Return: "ENTER",
        _Qt.Key.Key_Backspace: "BACKSPACE",
        _Qt.Key.Key_Shift: "SHIFT",
        _Qt.Key.Key_Control: "CTRL",
        _Qt.Key.Key_Alt: "ALT",
        _Qt.Key.Key_CapsLock: "CAPSLOCK",
        _Qt.Key.Key_F1: "F1", _Qt.Key.Key_F2: "F2", _Qt.Key.Key_F3: "F3",
        _Qt.Key.Key_F4: "F4", _Qt.Key.Key_F5: "F5", _Qt.Key.Key_F6: "F6",
        _Qt.Key.Key_F7: "F7", _Qt.Key.Key_F8: "F8", _Qt.Key.Key_F9: "F9",
        _Qt.Key.Key_F10: "F10", _Qt.Key.Key_F11: "F11", _Qt.Key.Key_F12: "F12",
        _Qt.Key.Key_Up: "UP", _Qt.Key.Key_Down: "DOWN",
        _Qt.Key.Key_Left: "LEFT", _Qt.Key.Key_Right: "RIGHT",
        _Qt.Key.Key_Home: "HOME", _Qt.Key.Key_End: "END",
        _Qt.Key.Key_PageUp: "PAGEUP", _Qt.Key.Key_PageDown: "PAGEDOWN",
        _Qt.Key.Key_Insert: "INSERT", _Qt.Key.Key_Delete: "DELETE",
    }
    if key_code in special:
        return special[key_code]
    if _Qt.Key.Key_A <= key_code <= _Qt.Key.Key_Z:
        return chr(key_code)
    if _Qt.Key.Key_0 <= key_code <= _Qt.Key.Key_9:
        return chr(key_code)
    return None


class KeymapCanvas(QWidget):
    """Draggable control overlay. Coordinates stay normalized (0..1)."""

    selection_changed = Signal(object)  # Control | None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(560, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.profile: KeymapProfile | None = None
        self.selected_id: str | None = None
        self._dragging: Control | None = None
        self._drag_offset = QPointF(0, 0)

    def set_profile(self, profile: KeymapProfile | None) -> None:
        self.profile = profile
        self.selected_id = None
        self.update()

    # -- geometry -----------------------------------------------------------
    def _rect(self):
        # Letterbox a 16:9 screen inside the widget.
        w, h = self.width(), self.height()
        target = w / h
        aspect = 16 / 9
        if target > aspect:
            sw = int(h * aspect)
            return (w - sw) // 2, 6, sw, h - 12
        sh = int(w / aspect)
        return 6, (h - sh) // 2, w - 12, sh

    def _to_norm(self, point: QPointF) -> tuple[float, float]:
        x0, y0, sw, sh = self._rect()
        return clamp01((point.x() - x0) / max(1, sw)), clamp01((point.y() - y0) / max(1, sh))

    def _control_px(self, ctl: Control) -> tuple[float, float, float]:
        x0, y0, sw, sh = self._rect()
        radius = ctl.size * min(sw, sh) / 2.0
        return x0 + ctl.x * sw, y0 + ctl.y * sh, radius

    def _pick(self, point: QPointF) -> Control | None:
        if self.profile is None:
            return None
        best, best_dist = None, 1e18
        for ctl in self.profile.controls:
            cx, cy, r = self._control_px(ctl)
            dist = ((point.x() - cx) ** 2 + (point.y() - cy) ** 2) ** 0.5
            if dist <= max(r, 18) and dist < best_dist:
                best, best_dist = ctl, dist
        return best

    # -- painting -------------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x0, y0, sw, sh = self._rect()
        # Screen
        painter.setPen(QPen(QColor("#2a3a5c"), 2))
        painter.setBrush(QColor("#0e1626"))
        painter.drawRoundedRect(x0, y0, sw, sh, 14, 14)
        # Grid
        painter.setPen(QPen(QColor(61, 82, 125, 60), 1))
        for i in range(1, 10):
            gx = x0 + sw * i / 10
            painter.drawLine(int(gx), y0, int(gx), y0 + sh)
            gy = y0 + sh * i / 10
            painter.drawLine(x0, int(gy), x0 + sw, int(gy))
        painter.setPen(MUTED)
        painter.setFont(QFont("Segoe UI", 11))
        painter.drawText(x0 + 14, y0 + 24,
                         "Game screen - drag controls over your in-game buttons")
        if self.profile is None:
            painter.drawText(x0 + sw // 2 - 90, y0 + sh // 2, "No profile loaded")
            return
        for ctl in self.profile.controls:
            self._draw_control(painter, ctl)

    def _draw_control(self, painter: QPainter, ctl: Control) -> None:
        cx, cy, r = self._control_px(ctl)
        selected = ctl.id == self.selected_id
        if ctl.type == "aim":
            painter.setPen(QPen(QColor("#3ec6ff"), 2))
            painter.setBrush(QColor(62, 198, 255, 35))
            painter.drawEllipse(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
            label = "AIM"
            sub = "mouse"
        elif ctl.type == "joystick":
            painter.setPen(QPen(ACCENT if selected else QColor("#8b96ad"), 2))
            painter.setBrush(ACCENT_DIM if selected else QColor(80, 95, 130, 60))
            painter.drawEllipse(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
            painter.setBrush(ACCENT if selected else QColor("#5b6b8c"))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(int(cx - r * 0.42), int(cy - r * 0.42),
                                int(r * 0.84), int(r * 0.84))
            keys = ctl.keys or {}
            label = "MOVE"
            sub = "/".join(str(keys.get(k, "?")) for k in ("up", "left", "down", "right"))
        else:
            painter.setPen(QPen(ACCENT if selected else QColor("#8b96ad"), 2))
            painter.setBrush(ACCENT_DIM if selected else QColor(80, 95, 130, 60))
            painter.drawEllipse(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
            label = ctl.label.upper()[:18]
            sub = ctl.key or "no key"
        painter.setPen(TEXT)
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        metrics_w = painter.fontMetrics().horizontalAdvance(label)
        painter.drawText(int(cx - metrics_w / 2), int(cy - 1), label)
        painter.setPen(MUTED)
        painter.setFont(QFont("Segoe UI", 9))
        metrics_w = painter.fontMetrics().horizontalAdvance(str(sub))
        painter.drawText(int(cx - metrics_w / 2), int(cy + r * 0.45), str(sub))
        if selected:
            painter.setPen(QPen(ACCENT, 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(int(cx - r - 6), int(cy - r - 6), int(r * 2 + 12), int(r * 2 + 12))

    # -- mouse ------------------------------------------------------------------
    def mousePressEvent(self, event):  # noqa: N802
        self.setFocus()
        ctl = self._pick(event.position())
        self.selected_id = ctl.id if ctl else None
        self._dragging = ctl
        if ctl:
            nx, ny = self._to_norm(event.position())
            self._drag_offset = QPointF(nx - ctl.x, ny - ctl.y)
        self.selection_changed.emit(ctl)
        self.update()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._dragging is not None:
            nx, ny = self._to_norm(event.position())
            self._dragging.x = clamp01(nx - self._drag_offset.x())
            self._dragging.y = clamp01(ny - self._drag_offset.y())
            self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._dragging = None


class KeymapPage(QWidget):
    """Profile management + editor side panel."""

    profile_applied = Signal(object)  # KeymapProfile

    def __init__(self, store: KeymapStore, parent=None):
        super().__init__(parent)
        self.store = store
        self._profiles: list[KeymapProfile] = []
        self._current: KeymapProfile | None = None
        self._capturing = False
        self.engine_provider = None  # callable -> KeymapEngine | None (set by MainWindow)
        self._recorder: MacroRecorder | None = None
        self._macro: Macro | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        left = QVBoxLayout()
        self.canvas = KeymapCanvas()
        self.canvas.selection_changed.connect(self._on_selection)
        left.addWidget(self.canvas, 1)
        hint = QLabel(
            "How to play: click Start Android, launch your game, drag controls onto "
            "the game's own buttons, bind keys, Save, then play. Holding Fire (mouse) "
            "aims with the mouse - no Windows pointer acceleration is applied."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        left.addWidget(hint)
        layout.addLayout(left, 3)

        panel = QWidget()
        panel.setObjectName("card")
        panel.setMinimumWidth(300)
        panel.setMaximumWidth(340)
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(16, 16, 16, 16)
        pv.setSpacing(10)

        pv.addWidget(QLabel("Game profile", objectName="title"))
        self.profile_combo = QComboBox()
        self.profile_combo.currentIndexChanged.connect(self._on_profile_chosen)
        pv.addWidget(self.profile_combo)

        row = QHBoxLayout()
        self.btn_new = QPushButton("New (copy)")
        self.btn_new.clicked.connect(self._new_profile)
        self.btn_rename = QPushButton("Rename")
        self.btn_rename.clicked.connect(self._rename_profile)
        self.btn_import = QPushButton("Import .cfg")
        self.btn_import.clicked.connect(self._import_cfg)
        row.addWidget(self.btn_new)
        row.addWidget(self.btn_rename)
        row.addWidget(self.btn_import)
        pv.addLayout(row)

        self.package_edit = QComboBox()
        self.package_edit.setEditable(True)
        self.package_edit.setPlaceholderText("Android package (e.g. com.dts.freefiremax)")
        pv.addWidget(QLabel("Auto-apply when this game launches:"))
        pv.addWidget(self.package_edit)

        pv.addWidget(QLabel("Controls"))
        self.control_list = QListWidget()
        self.control_list.itemClicked.connect(self._on_list_click)
        pv.addWidget(self.control_list, 1)

        btn_row = QHBoxLayout()
        self.btn_add = QPushButton("+ Button")
        self.btn_add.clicked.connect(lambda: self._add_control("button"))
        self.btn_add_stick = QPushButton("+ Stick")
        self.btn_add_stick.clicked.connect(lambda: self._add_control("joystick"))
        self.btn_del = QPushButton("Delete")
        self.btn_del.clicked.connect(self._delete_selected)
        for b in (self.btn_add, self.btn_add_stick, self.btn_del):
            btn_row.addWidget(b)
        pv.addLayout(btn_row)

        self.selected_label = QLabel("No control selected")
        self.selected_label.setWordWrap(True)
        pv.addWidget(self.selected_label)

        self.btn_bind = QPushButton("Bind keyboard key...")
        self.btn_bind.clicked.connect(self._start_capture)
        pv.addWidget(self.btn_bind)

        self.mouse_combo = QComboBox()
        self.mouse_combo.addItems(sorted(MOUSE_KEYS))
        self.mouse_combo.setCurrentText("MOUSE_LEFT")
        self.btn_bind_mouse = QPushButton("Bind mouse button above")
        self.btn_bind_mouse.clicked.connect(self._bind_mouse)
        pv.addWidget(self.mouse_combo)
        pv.addWidget(self.btn_bind_mouse)

        pv.addWidget(QLabel("Control size"))
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(5, 40)
        self.size_slider.valueChanged.connect(self._on_size_changed)
        pv.addWidget(self.size_slider)

        pv.addWidget(QLabel("Mouse sensitivity (aim)"))
        self.sens_slider = QSlider(Qt.Orientation.Horizontal)
        self.sens_slider.setRange(10, 200)
        self.sens_slider.valueChanged.connect(self._on_sens_changed)
        pv.addWidget(self.sens_slider)
        self.sens_label = QLabel("")
        pv.addWidget(self.sens_label)

        pv.addWidget(QLabel("Aim mode"))
        self.aim_combo = QComboBox()
        self.aim_combo.addItems([
            "shoot (hold Fire / Scope to aim)",
            "drag (hold right mouse to look)",
            "always (mouse always looks)",
            "toggle (BlueStacks shooting: Ctrl on/off, P suspend)",
        ])
        self.aim_combo.currentTextChanged.connect(self._on_aim_mode_changed)
        pv.addWidget(self.aim_combo)

        macro_row = QHBoxLayout()
        self.btn_macro_rec = QPushButton("⏺ Record macro")
        self.btn_macro_rec.clicked.connect(self._toggle_macro_record)
        self.btn_macro_play = QPushButton("▶ Play macro")
        self.btn_macro_play.clicked.connect(self._play_macro)
        macro_row.addWidget(self.btn_macro_rec)
        macro_row.addWidget(self.btn_macro_play)
        pv.addLayout(macro_row)

        self.btn_save = QPushButton("Save profile", objectName="primary")
        self.btn_save.clicked.connect(self._save)
        pv.addWidget(self.btn_save)
        layout.addWidget(panel, 1)

        self.refresh_profiles()

    # -- profiles ---------------------------------------------------------------
    def refresh_profiles(self, select_name: str | None = None) -> None:
        self.store.seed_presets()
        self._profiles = self.store.load_all()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in self._profiles:
            self.profile_combo.addItem(p.name)
        self.profile_combo.blockSignals(False)
        idx = 0
        if select_name:
            for i, p in enumerate(self._profiles):
                if p.name == select_name:
                    idx = i
                    break
        elif self._profiles:
            pass
        if self._profiles:
            self.profile_combo.setCurrentIndex(idx)
            self._load(self._profiles[idx])
        else:
            self._current = None
            self.canvas.set_profile(None)

    def _on_profile_chosen(self, index: int) -> None:
        if 0 <= index < len(self._profiles):
            self._load(self._profiles[index])

    def _load(self, profile: KeymapProfile) -> None:
        self._current = profile
        self.canvas.set_profile(profile)
        self.package_edit.setCurrentText(profile.package or "")
        mode = str(profile.settings.get("aim_mode", "shoot"))
        aim_idx = {"shoot": 0, "drag": 1, "always": 2, "toggle": 3}.get(mode, 0)
        self.aim_combo.setCurrentIndex(aim_idx)
        sens = float(profile.settings.get("mouse_sensitivity", 6.0))
        self.sens_slider.setValue(int(sens * 10))
        self.sens_label.setText(f"{sens:.1f} device px per mouse count")
        self._refresh_control_list()
        self._on_selection(None)

    def _refresh_control_list(self) -> None:
        self.control_list.clear()
        if self._current is None:
            return
        for ctl in self._current.controls:
            binding = ctl.key or (
                "WASD" if ctl.type == "joystick" else ("mouse" if ctl.type == "aim" else "-")
            )
            item = QListWidgetItem(f"{ctl.label}  [{binding}]  ({ctl.type})")
            item.setData(Qt.ItemDataRole.UserRole, ctl.id)
            self.control_list.addItem(item)

    def set_packages(self, packages: list[str]) -> None:
        current = self.package_edit.currentText()
        self.package_edit.clear()
        self.package_edit.addItems([""] + packages)
        self.package_edit.setCurrentText(current)

    def current_profile(self) -> KeymapProfile | None:
        return self._current

    def select_for_package(self, package: str) -> None:
        for i, p in enumerate(self._profiles):
            if p.package == package:
                self.profile_combo.setCurrentIndex(i)
                return

    # -- editing ---------------------------------------------------------------
    def _selected_control(self) -> Control | None:
        if self._current is None or not self.canvas.selected_id:
            return None
        return self._current.control(self.canvas.selected_id)

    def _on_selection(self, ctl) -> None:
        if ctl is None:
            self.selected_label.setText("No control selected - click a control on the screen.")
            return
        binding = ctl.key or ("mouse aim" if ctl.type == "aim" else "")
        self.selected_label.setText(f"Selected: {ctl.label} ({ctl.type}) {binding}")
        self.size_slider.setValue(int(ctl.size * 100))
        # Highlight in list
        for i in range(self.control_list.count()):
            if self.control_list.item(i).data(Qt.ItemDataRole.UserRole) == ctl.id:
                self.control_list.setCurrentRow(i)
                break

    def _on_list_click(self, item: QListWidgetItem) -> None:
        if self._current is None:
            return
        ctl = self._current.control(str(item.data(Qt.ItemDataRole.UserRole)))
        self.canvas.selected_id = ctl.id if ctl else None
        self._on_selection(ctl)
        self.canvas.update()

    def _add_control(self, ctype: str) -> None:
        if self._current is None:
            return
        if ctype == "joystick":
            ctl = Control(id=new_id("stick"), type="joystick", label="Move (WASD)",
                          x=0.16, y=0.70, size=0.20,
                          keys={"up": "W", "down": "S", "left": "A", "right": "D"})
        else:
            name, ok = QInputDialog.getText(self, "New button", "Button label:")
            if not ok or not name.strip():
                return
            ctl = Control(id=new_id("btn"), type="button", label=name.strip(),
                          key=None, x=0.5, y=0.5, size=0.12)
        self._current.controls.append(ctl)
        self.canvas.selected_id = ctl.id
        self._refresh_control_list()
        self._on_selection(ctl)
        self.canvas.update()

    def _delete_selected(self) -> None:
        ctl = self._selected_control()
        if ctl is None or self._current is None:
            return
        self._current.controls.remove(ctl)
        self.canvas.selected_id = None
        self._refresh_control_list()
        self._on_selection(None)
        self.canvas.update()

    def _start_capture(self) -> None:
        ctl = self._selected_control()
        if ctl is None:
            QMessageBox.information(self, "Select a control",
                                    "Click a button on the screen first, then bind a key.")
            return
        if ctl.type == "joystick":
            QMessageBox.information(
                self, "Movement stick",
                "The stick uses WASD by default. To change it, bind keys one by one "
                "after selecting the stick: press Bind, then pick Up/Down/Left/Right "
                "in the dialog that follows (v1 keeps WASD for the stick).",
            )
            return
        self._capturing = True
        self.btn_bind.setText("Press a key now... (Esc to cancel)")
        self.setFocus()
        self.canvas.setFocus()

    def keyPressEvent(self, event):  # noqa: N802
        if self._capturing:
            self._capturing = False
            self.btn_bind.setText("Bind keyboard key...")
            if event.key() != Qt.Key.Key_Escape:
                name = qt_key_to_name(event.key())
                ctl = self._selected_control()
                if name and ctl is not None and ctl.type == "button":
                    ctl.key = normalize_key(name)
                    self._refresh_control_list()
                    self._on_selection(ctl)
                    self.canvas.update()
            event.accept()
            return
        super().keyPressEvent(event)

    def _bind_mouse(self) -> None:
        ctl = self._selected_control()
        if ctl is None or ctl.type != "button":
            QMessageBox.information(self, "Select a button",
                                    "Click a button control first, then bind a mouse button.")
            return
        ctl.key = normalize_key(self.mouse_combo.currentText())
        self._refresh_control_list()
        self._on_selection(ctl)
        self.canvas.update()

    def _on_size_changed(self, value: int) -> None:
        ctl = self._selected_control()
        if ctl is not None:
            ctl.size = value / 100.0
            self.canvas.update()

    def _on_sens_changed(self, value: int) -> None:
        sens = value / 10.0
        self.sens_label.setText(f"{sens:.1f} device px per mouse count")
        if self._current is not None:
            self._current.settings["mouse_sensitivity"] = sens

    def _on_aim_mode_changed(self, text: str) -> None:
        if self._current is None:
            return
        if text.startswith("toggle"):
            mode = "toggle"
        elif text.startswith("drag"):
            mode = "drag"
        elif text.startswith("always"):
            mode = "always"
        else:
            mode = "shoot"
        self._current.settings["aim_mode"] = mode

    def _import_cfg(self) -> None:
        """Import a BlueStacks/MSI .cfg keymapping file (like nov.cfg)."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Import keymapping (.cfg)", "",
            "BlueStacks/MSI keymapping (*.cfg);;All files (*)")
        if not path:
            return
        from app.core import bluestacks_import

        try:
            profile, report = bluestacks_import.import_cfg_file(path, self.store)
        except Exception as exc:
            QMessageBox.critical(self, "Import failed", str(exc))
            return
        self.refresh_profiles(select_name=profile.name)
        self.profile_applied.emit(profile)
        QMessageBox.information(
            self, "Imported",
            f"Imported '{report.get('scheme_name')}'\n\n"
            f"Controls: {report['controls']} "
            f"({report['buttons']} buttons, {report['joystick']} stick, "
            f"{report['aim']} shooting/aim)\n"
            f"Skipped duplicates: {report['duplicate_keys_skipped']}\n"
            f"Scripts imported as taps: {report['scripts_as_taps']}\n"
            f"Gamepad alternates ignored: {report['gamepad_alts_ignored']}\n\n"
            "Aim uses BlueStacks shooting mode (Ctrl toggle, P suspend). "
            "Drag controls onto your game buttons if your layout differs, then Save."
        )

    def _new_profile(self) -> None:
        if self._current is None:
            return
        name, ok = QInputDialog.getText(self, "New profile", "Name for the copy:")
        if not ok or not name.strip():
            return
        import copy

        clone = copy.deepcopy(self._current)
        clone.name = name.strip()
        clone.package = ""
        self.store.save(clone)
        self.refresh_profiles(select_name=clone.name)

    def _rename_profile(self) -> None:
        if self._current is None:
            return
        name, ok = QInputDialog.getText(self, "Rename profile", "New name:",
                                        text=self._current.name)
        if not ok or not name.strip():
            return
        old = self._current
        old.name = name.strip()
        path = self.store.save(old)
        # Remove the old file if the name changed its filename.
        self.refresh_profiles(select_name=old.name)
        _ = path

    def _toggle_macro_record(self) -> None:
        engine = self.engine_provider() if self.engine_provider else None
        if self._recorder is not None and self._recorder.recording:
            macro = self._recorder.stop(name=self._current.name if self._current else "macro")
            self._macro = macro
            if engine is not None and engine.observer is self._recorder:
                engine.observer = None
            self._recorder = None
            self.btn_macro_rec.setText("⏺ Record macro")
            QMessageBox.information(
                self, "Macro recorded",
                f"Captured {len(macro.events)} events "
                f"({macro.duration_ms} ms). Press Play macro while your "
                "game is running to replay it.")
            return
        if engine is None:
            QMessageBox.information(
                self, "Start Android first",
                "Macros record the live engine input. Start Android, "
                "launch your game, then record.")
            return
        self._recorder = MacroRecorder()
        self._recorder.start()
        engine.observer = self._recorder
        self.btn_macro_rec.setText("⏹ Stop recording")

    def _play_macro(self) -> None:
        engine = self.engine_provider() if self.engine_provider else None
        if engine is None:
            QMessageBox.information(self, "Start Android first",
                                    "Start Android and launch your game first.")
            return
        if self._macro is None:
            QMessageBox.information(self, "No macro",
                                    "Record a macro first (Record macro button), "
                                    "play your moves, then Stop recording.")
            return
        import threading

        threading.Thread(
            target=lambda: play_macro(self._macro, engine),
            daemon=True, name="ExtremeAppPlayer-MacroPlayback",
        ).start()

    def _save(self) -> None:
        if self._current is None:
            return
        self._current.package = self.package_edit.currentText().strip()
        problems = self._current.validate()
        self.store.save(self._current)
        self.profile_applied.emit(self._current)
        if problems:
            QMessageBox.warning(self, "Saved with warnings",
                                "Profile saved. Check:\n- " + "\n- ".join(problems))
        else:
            QMessageBox.information(self, "Saved",
                                    f"Profile '{self._current.name}' saved and applied "
                                    "to the running emulator (if any).")
