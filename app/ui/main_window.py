"""ExtremeAppPlayer main window: Dashboard / Performance / Keymapping /
Games / Setup, plus the runtime wiring (emulator, ADB, FPS, input)."""
from __future__ import annotations

import threading
import time
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.core import avd_manager, custom_image, performance, sdk_manager, system_check
from app.core.adb import AdbClient, PersistentShell
from app.core.config import AppConfig
from app.core.emulator_runner import EmulatorRunner
from app.core.fps_monitor import FpsMonitor
from app.core.input_engine import KeymapEngine, SendeventInjector, discover_touch_device
from app.core.instances import InstanceStore, clone_avd, delete_avd
from app.core.keymap import KeymapStore
from app.core.paths import AppPaths, is_windows
from app.ui.keymap_editor import KeymapPage, qt_key_to_name
from app.ui.workers import CallableWorker, FpsPoller

from .theme import STYLESHEET, stylesheet_for

SCREENSHOT_FALLBACK = (1080, 1920)


def _card(title: str | None = None) -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    w.setObjectName("card")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(16, 14, 16, 16)
    lay.setSpacing(8)
    if title:
        t = QLabel(title)
        t.setObjectName("title")
        t.setStyleSheet("font-size: 15px;")
        lay.addWidget(t)
    return w, lay


class MainWindow(QWidget):
    def __init__(self, paths: AppPaths):
        super().__init__()
        self.paths = paths
        self.paths.ensure()
        self.config = AppConfig.load(paths.config_file)
        self.store = KeymapStore(paths.keymaps_dir)
        self.store.seed_presets()

        self.adb = AdbClient(paths.adb_exe())
        self.runner = EmulatorRunner(paths)
        self.fps_monitor = FpsMonitor(self.adb)

        self._worker: CallableWorker | None = None
        self._fps_poller: FpsPoller | None = None
        self._shell: PersistentShell | None = None
        self._injector = None
        self._engine: KeymapEngine | None = None
        self._raw_thread = None
        self._display_size: tuple[int, int] = SCREENSHOT_FALLBACK
        self._device_online = False
        self._booting = False
        self._anchor: tuple[int, int] | None = None
        self._last_toggle_ms = 0.0
        self._keymap_on = self.config.keymapping_enabled
        self._tray = None
        self._quick_tiles: dict = {}
        self.instance_store = InstanceStore.load(paths.root)
        self._extra_runners: dict[str, EmulatorRunner] = {}
        self._gamepad_thread = None
        self._overlay = None

        self.setWindowTitle("ExtremeAppPlayer")
        self.resize(1180, 760)
        self.setStyleSheet(STYLESHEET)

        self._build_ui()
        self._load_perf_widgets()
        self.setStyleSheet(stylesheet_for(self.config.accent_color))
        self._setup_tray()
        self._refresh_status()
        self._refresh_checks()
        self._log("ExtremeAppPlayer ready. "
                  + ("Android is installed - press Start Android."
                     if self._android_ready() else
                     "First run: go to Setup and download Android (one time)."))

        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._tick)
        self._tick_timer.setInterval(8)
        self._display_timer = QTimer(self)
        self._display_timer.timeout.connect(self._refresh_display_async)
        self._display_timer.setInterval(3000)
        self._overlay_timer = QTimer(self)
        self._overlay_timer.timeout.connect(self._position_overlay)
        self._overlay_timer.setInterval(600)

    # ----------------------------------------------------------------------
    # UI construction
    # ----------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(218)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(14, 18, 14, 14)
        sb.setSpacing(6)
        logo = QLabel("⚡ ExtremeAppPlayer")
        logo.setStyleSheet("font-size: 17px; font-weight: 800; color: #ffb03a;")
        sb.addWidget(logo)
        sub = QLabel(f"Windows Android player v{__version__}")
        sub.setObjectName("muted")
        sb.addWidget(sub)
        sb.addSpacing(14)

        self._nav_buttons: list[QPushButton] = []
        self.stack = QStackedWidget()
        pages = [
            ("🎮  Game Center", self._build_dashboard()),
            ("⚙️  Performance & Customize", self._build_performance()),
            ("🎮  Keymapping", self._build_keymapping()),
            ("📦  Games & APKs", self._build_games()),
            ("🗂  Instances", self._build_instances()),
            ("🛠  Setup & System", self._build_setup()),
        ]
        for label, page in pages:
            btn = QPushButton(label)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, i=len(self._nav_buttons): self._go(i))
            self._nav_buttons.append(btn)
            sb.addWidget(btn)
            self.stack.addWidget(page)
        if self._nav_buttons:
            self._nav_buttons[0].setChecked(True)
        sb.addStretch(1)
        sb.addWidget(QLabel("Engine: Android Emulator\nWHPX + host GPU rendering", objectName="muted"))
        root.addWidget(sidebar)

        # Content column
        content = QWidget()
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        topbar = QWidget()
        tb = QHBoxLayout(topbar)
        tb.setContentsMargins(18, 12, 18, 10)
        self.pill = QPushButton("● Not installed", objectName="statusPill")
        self.pill.setEnabled(False)
        tb.addStretch(1)
        tb.addWidget(self.pill)
        cv.addWidget(topbar)
        cv.addWidget(self.stack, 1)
        root.addWidget(content, 1)

    def _go(self, index: int) -> None:
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)
        self.stack.setCurrentIndex(index)
        # NOTE: the keymapping page is intentionally NOT reloaded here -
        # reloading would discard unsaved drag/bind edits when switching tabs.

    # -- pages ---------------------------------------------------------------
    def _build_dashboard(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 6, 18, 18)
        lay.setSpacing(12)

        hero, hero_lay = _card()
        hrow = QHBoxLayout()
        hcol = QVBoxLayout()
        title = QLabel("Play Android games on Windows")
        title.setObjectName("title")
        title.setStyleSheet("font-size: 22px;")
        hcol.addWidget(title)
        self.status_text = QLabel("Android not downloaded yet.")
        self.status_text.setObjectName("muted")
        self.status_text.setWordWrap(True)
        hcol.addWidget(self.status_text)
        hrow.addLayout(hcol, 1)
        self.btn_start = QPushButton("▶  Start Android", objectName="primary")
        self.btn_start.clicked.connect(self._toggle_emulator)
        hrow.addWidget(self.btn_start)
        hero_lay.addLayout(hrow)
        lay.addWidget(hero)

        # Quick Play: one tap from launcher to game - no stock Android
        # home screen, no hunting through a VM manager. This is the
        # Game Center landing surface (like MSI/BlueStacks game library).
        qp_card, qp_lay = _card("Quick play")
        qp_row = QHBoxLayout()
        self._quick_games = [
            ("🔥  Free Fire MAX", "com.dts.freefiremax"),
            ("🪖  PUBG Mobile", "com.tencent.ig"),
            ("🎯  COD Mobile", "com.activision.callofduty.shooter"),
            ("↩  Continue last game", ""),
        ]
        for label, pkg in self._quick_games:
            tile = QPushButton(label)
            tile.setMinimumHeight(52)
            tile.clicked.connect(lambda _=False, p=pkg: self._quick_play(p))
            self._quick_tiles[pkg] = tile
            qp_row.addWidget(tile)
        qp_lay.addLayout(qp_row)
        qp_note = QLabel(
            "Start Android once, then these tiles launch games directly, "
            "focus the game window and apply that game's keymapping profile."
        )
        qp_note.setObjectName("muted")
        qp_note.setWordWrap(True)
        qp_lay.addWidget(qp_note)
        lay.addWidget(qp_card)

        stats_card, stats_lay = _card("Live performance (running game)")
        srow = QHBoxLayout()
        self.lbl_fps = self._stat(srow, "FPS", "—")
        self.lbl_frame = self._stat(srow, "Frame time", "—")
        self.lbl_long = self._stat(srow, "Long frames", "—")
        self.lbl_profile = self._stat(srow, "Preset", "—")
        stats_lay.addLayout(srow)
        note = QLabel(
            "FPS is measured from the game's own frame timestamps (dumpsys gfxinfo), "
            "not invented. Launch a game from Games & APKs so ExtremeAppPlayer can "
            "track it and auto-apply its keymapping profile."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        stats_lay.addWidget(note)
        lay.addWidget(stats_card)

        quick_card, quick_lay = _card("Quick actions")
        qrow = QHBoxLayout()
        b1 = QPushButton("📦 Install APK...")
        b1.clicked.connect(lambda: (self._go(3), self._pick_apk()))
        b2 = QPushButton("🎮 Open keymapping")
        b2.clicked.connect(lambda: self._go(2))
        b3 = QPushButton("⬇  Download Android (first run)")
        b3.clicked.connect(lambda: self._go(5))
        self.btn_playstore = QPushButton("🛒 Open Play Store (in Android)")
        self.btn_playstore.clicked.connect(self._open_play_store)
        self.btn_rotate = QPushButton("⟳ Rotate screen")
        self.btn_rotate.clicked.connect(self._rotate_screen)
        for b in (b1, b2, b3, self.btn_playstore, self.btn_rotate):
            qrow.addWidget(b)
        quick_lay.addLayout(qrow)
        lay.addWidget(quick_card)

        log_card, log_lay = _card("Activity")
        self.dash_log = self._make_log()
        log_lay.addWidget(self.dash_log, 1)
        lay.addWidget(log_card, 1)
        return page

    def _stat(self, row: QHBoxLayout, label: str, value: str) -> QLabel:
        col = QVBoxLayout()
        val = QLabel(value)
        val.setObjectName("statValue")
        lab = QLabel(label)
        lab.setObjectName("statLabel")
        col.addWidget(val)
        col.addWidget(lab)
        box = QWidget()
        box.setLayout(col)
        row.addWidget(box)
        row.addStretch(1)
        return val

    def _build_performance(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 6, 18, 18)
        lay.setSpacing(12)

        card, cl = _card("Performance preset")
        self.perf_preset = QComboBox()
        for key in performance.PRESET_NAMES:
            p = performance.get_preset(key)
            self.perf_preset.addItem(p.label, key)
        self.perf_preset.currentIndexChanged.connect(self._on_preset_chosen)
        cl.addWidget(self.perf_preset)
        self.preset_desc = QLabel("")
        self.preset_desc.setObjectName("muted")
        self.preset_desc.setWordWrap(True)
        cl.addWidget(self.preset_desc)
        lay.addWidget(card)

        tuning, tl = _card("Tuning (restart Android after changing)")
        grid = QVBoxLayout()
        grid.setSpacing(10)

        def row(label: str, widget: QWidget) -> None:
            r = QHBoxLayout()
            lab = QLabel(label)
            lab.setFixedWidth(190)
            r.addWidget(lab)
            r.addWidget(widget, 1)
            grid.addLayout(r)

        self.perf_resolution = QComboBox()
        for key, res in performance.RESOLUTIONS.items():
            self.perf_resolution.addItem(f"{res.label}  ({res.width}x{res.height})", key)
        row("Display resolution", self.perf_resolution)

        self.perf_dpi = QSpinBox()
        self.perf_dpi.setRange(120, 640)
        self.perf_dpi.setSingleStep(10)
        row("Display density (DPI)", self.perf_dpi)

        ram_row = QHBoxLayout()
        self.perf_ram_auto = QCheckBox("Auto (recommended for this PC)")
        self.perf_ram_auto.setChecked(True)
        self.perf_ram = QSpinBox()
        self.perf_ram.setRange(1024, 16384)
        self.perf_ram.setSingleStep(512)
        self.perf_ram.setSuffix(" MB")
        self.perf_ram.setEnabled(False)
        self.perf_ram_auto.toggled.connect(lambda on: self.perf_ram.setEnabled(not on))
        ram_row.addWidget(self.perf_ram_auto)
        ram_row.addWidget(self.perf_ram, 1)
        r = QHBoxLayout()
        lab = QLabel("Android RAM")
        lab.setFixedWidth(190)
        r.addWidget(lab)
        r.addLayout(ram_row, 1)
        grid.addLayout(r)

        cores_row = QHBoxLayout()
        self.perf_cores_auto = QCheckBox("Auto (half your CPU threads)")
        self.perf_cores_auto.setChecked(True)
        self.perf_cores = QSpinBox()
        self.perf_cores.setRange(1, 32)
        self.perf_cores.setEnabled(False)
        self.perf_cores_auto.toggled.connect(lambda on: self.perf_cores.setEnabled(not on))
        cores_row.addWidget(self.perf_cores_auto)
        cores_row.addWidget(self.perf_cores, 1)
        r = QHBoxLayout()
        lab = QLabel("CPU cores")
        lab.setFixedWidth(190)
        r.addWidget(lab)
        r.addLayout(cores_row, 1)
        grid.addLayout(r)

        self.perf_gpu = QComboBox()
        for key, label in performance.GPU_MODES.items():
            self.perf_gpu.addItem(label, key)
        row("Graphics rendering", self.perf_gpu)

        self.perf_fps = QComboBox()
        for fps in performance.FPS_OPTIONS:
            self.perf_fps.addItem(f"{fps} Hz guest target", fps)
        row("Display refresh target", self.perf_fps)

        self.perf_accel = QComboBox()
        self.perf_accel.addItems(["auto", "on", "off"])
        row("Hardware acceleration (-accel)", self.perf_accel)

        self.perf_engine = QComboBox()
        for key, label in performance.ENGINE_MODES.items():
            self.perf_engine.addItem(label, key)
        row("CPU engine", self.perf_engine)

        self.perf_netfast = QCheckBox("Fastest networking (-netfast: no fake latency)")
        self.perf_fastboot = QCheckBox("Fast boot (snapshot): start in seconds after first boot")
        self.perf_keymap = QCheckBox("Enable keymapping while playing")
        grid.addWidget(self.perf_netfast)
        grid.addWidget(self.perf_fastboot)
        grid.addWidget(self.perf_keymap)
        tl.addLayout(grid)
        lay.addWidget(tuning)

        # --- Customize: make it feel like YOUR emulator, not a stock VM ---
        cust, cust_lay = _card("Customize your emulator")
        cust_lay.addWidget(QLabel(
            "ExtremeAppPlayer boots into a gaming shell - no stock Android "
            "home screen, no VM-manager chores. Tune that shell here.",
            objectName="muted"))
        self.cust_home = QCheckBox(
            "Extreme Game Center home screen inside Android "
            "(replaces the stock Android launcher)")
        self.cust_hide_stock = QCheckBox(
            "Hide stock Google apps in Android (Gmail, Maps, YouTube, Photos...)")
        self.cust_boot_game = QCheckBox(
            "Boot straight into my last game (skip the Android home screen)")
        self.cust_gamepad = QCheckBox(
            "Controller support (Xbox/XInput gamepad: sticks aim/move, "
            "buttons bind like keys - your .cfg Gamepad binds work)")
        self.cust_overlay = QCheckBox(
            "Show FPS overlay in the game window corner")
        self.cust_autofocus = QCheckBox(
            "Auto-focus the game window when I press Play")
        self.cust_minimize = QCheckBox(
            "Minimize launcher to tray while playing "
            "(double-click the tray icon to bring it back)")
        for w in (self.cust_home, self.cust_hide_stock, self.cust_boot_game,
                  self.cust_gamepad, self.cust_overlay,
                  self.cust_autofocus, self.cust_minimize):
            cust_lay.addWidget(w)

        win_row = QHBoxLayout()
        win_row.addWidget(QLabel("Game window size:"))
        self.cust_window_fit = QComboBox()
        self.cust_window_fit.addItem("Fit my screen", "fit")
        self.cust_window_fit.addItem("Leave emulator default size", "default")
        self.cust_window_fit.addItem("Compact (70% of screen height)", "70")
        self.cust_window_fit.addItem("Large (90% of screen height)", "90")
        win_row.addWidget(self.cust_window_fit, 1)
        cust_lay.addLayout(win_row)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Accent color:"))
        self.btn_accent = QPushButton("Choose color...")
        self.btn_accent.clicked.connect(self._choose_accent)
        self.accent_preview = QLabel("⬛")
        color_row.addWidget(self.btn_accent)
        color_row.addWidget(self.accent_preview)
        color_row.addStretch(1)
        cust_lay.addLayout(color_row)

        img_row = QHBoxLayout()
        img_row.addWidget(QLabel("Our own Android image:"))
        self.btn_custom_image = QPushButton("Pick folder...")
        self.btn_custom_image.clicked.connect(self._pick_custom_image)
        self.btn_clear_image = QPushButton("Use stock image")
        self.btn_clear_image.clicked.connect(self._clear_custom_image)
        img_row.addWidget(self.btn_custom_image)
        img_row.addWidget(self.btn_clear_image)
        img_row.addStretch(1)
        cust_lay.addLayout(img_row)
        self.custom_image_label = QLabel("Stock Google image (default)")
        self.custom_image_label.setObjectName("muted")
        self.custom_image_label.setWordWrap(True)
        cust_lay.addWidget(self.custom_image_label)
        lay.addWidget(cust)

        btn_row = QHBoxLayout()
        self.btn_perf_reco = QPushButton("Recommend for this PC")
        self.btn_perf_reco.clicked.connect(self._recommend_preset)
        self.btn_perf_save = QPushButton("Save performance settings", objectName="primary")
        self.btn_perf_save.clicked.connect(self._save_performance)
        btn_row.addWidget(self.btn_perf_reco)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_perf_save)
        lay.addLayout(btn_row)
        lay.addStretch(1)
        return page

    def _build_keymapping(self) -> QWidget:
        self.keymap_page = KeymapPage(self.store)
        self.keymap_page.profile_applied.connect(self._apply_profile)
        self.keymap_page.engine_provider = lambda: self._engine
        return self.keymap_page

    def _build_games(self) -> QWidget:
        page = QWidget()
        page.setAcceptDrops(True)
        self._games_page = page
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 6, 18, 18)
        lay.setSpacing(12)

        card, cl = _card("Install games & apps")
        hint = QLabel(
            "Drag an .apk file anywhere onto this page, or use the button. "
            "You can also install from the Play Store inside Android."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        cl.addWidget(hint)
        brow = QHBoxLayout()
        self.btn_apk = QPushButton("📦 Install APK file...", objectName="primary")
        self.btn_apk.clicked.connect(self._pick_apk)
        self.btn_refresh_pkgs = QPushButton("↻ Refresh installed apps")
        self.btn_refresh_pkgs.clicked.connect(self._refresh_packages)
        brow.addWidget(self.btn_apk)
        brow.addWidget(self.btn_refresh_pkgs)
        brow.addStretch(1)
        cl.addLayout(brow)
        lay.addWidget(card)

        self.pkg_filter = QLineEdit()
        self.pkg_filter.setPlaceholderText("Filter installed apps...")
        self.pkg_filter.textChanged.connect(self._filter_packages)
        lay.addWidget(self.pkg_filter)

        self.pkg_list = QListWidget()
        self.pkg_list.itemDoubleClicked.connect(lambda _item: self._launch_selected())
        lay.addWidget(self.pkg_list, 1)

        brow2 = QHBoxLayout()
        self.btn_launch = QPushButton("▶ Launch selected")
        self.btn_launch.clicked.connect(self._launch_selected)
        self.btn_uninstall = QPushButton("Uninstall selected", objectName="danger")
        self.btn_uninstall.clicked.connect(self._uninstall_selected)
        brow2.addWidget(self.btn_launch)
        brow2.addWidget(self.btn_uninstall)
        brow2.addStretch(1)
        lay.addLayout(brow2)
        return page

    def _build_setup(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 6, 18, 18)
        lay.setSpacing(12)

        card, cl = _card("System check")
        self.check_list = QListWidget()
        self.check_list.setMinimumHeight(150)
        cl.addWidget(self.check_list)
        brow = QHBoxLayout()
        self.btn_checks = QPushButton("↻ Re-run checks")
        self.btn_checks.clicked.connect(self._refresh_checks)
        self.btn_dism = QPushButton("⚠ Enable virtualization features (admin)")
        self.btn_dism.clicked.connect(self._enable_hypervisor)
        self.btn_driver = QPushButton("🔧 Check Extreme driver (experimental)")
        self.btn_driver.clicked.connect(self._check_driver)
        brow.addWidget(self.btn_checks)
        brow.addWidget(self.btn_dism)
        brow.addWidget(self.btn_driver)
        brow.addStretch(1)
        cl.addLayout(brow)
        lay.addWidget(card)

        dl, dl_lay = _card("Android download (one time, ~6 GB)")
        dl_lay.addWidget(QLabel(
            "Downloads the official Android SDK, a Play Store system image and "
            "creates your ExtremeAppPlayer device. Close other apps if disk/RAM is tight.",
            objectName="muted"))
        self.setup_step = QLabel("Not started.")
        dl_lay.addWidget(self.setup_step)
        self.setup_progress = QProgressBar()
        self.setup_progress.setRange(0, 100)
        self.setup_progress.setValue(0)
        dl_lay.addWidget(self.setup_progress)
        brow2 = QHBoxLayout()
        self.btn_install_android = QPushButton("⬇ Download & install Android", objectName="primary")
        self.btn_install_android.clicked.connect(self._start_install)
        self.btn_cancel_install = QPushButton("Cancel")
        self.btn_cancel_install.setEnabled(False)
        self.btn_cancel_install.clicked.connect(self._cancel_worker)
        brow2.addWidget(self.btn_install_android)
        brow2.addWidget(self.btn_cancel_install)
        brow2.addStretch(1)
        dl_lay.addLayout(brow2)
        lay.addWidget(dl)

        log_card, log_lay = _card("Setup log")
        self.setup_log = self._make_log()
        log_lay.addWidget(self.setup_log, 1)
        lay.addWidget(log_card, 1)

        brow3 = QHBoxLayout()
        self.btn_open_folder = QPushButton("Open ExtremeAppPlayer folder")
        self.btn_open_folder.clicked.connect(self._open_data_folder)
        self.btn_delete_data = QPushButton("Delete Android data (reset)", objectName="danger")
        self.btn_delete_data.clicked.connect(self._delete_android_data)
        brow3.addWidget(self.btn_open_folder)
        brow3.addStretch(1)
        brow3.addWidget(self.btn_delete_data)
        lay.addLayout(brow3)
        return page

    # ----------------------------------------------------------------------
    # Small helpers
    # ----------------------------------------------------------------------
    def _make_log(self):
        from PySide6.QtWidgets import QTextEdit

        edit = QTextEdit()
        edit.setReadOnly(True)
        return edit

    def _log(self, message: str) -> None:
        for widget in (getattr(self, "dash_log", None), getattr(self, "setup_log", None)):
            if widget is not None:
                widget.append(str(message))
                widget.verticalScrollBar().setValue(widget.verticalScrollBar().maximum())

    def _toast_log(self, message: str) -> None:
        self._log(message)

    def _selected_package(self) -> str:
        item = self.pkg_list.currentItem()
        if item is None:
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    def _save_config(self) -> None:
        self.config.save(self.paths.config_file)

    # ----------------------------------------------------------------------
    # Status / checks
    # ----------------------------------------------------------------------
    def _android_ready(self) -> bool:
        return custom_image.device_ready(self.paths, self.config.custom_image_dir)

    def _refresh_custom_image_label(self) -> None:
        if not hasattr(self, "custom_image_label"):
            return
        chosen = self.config.custom_image_dir
        if not chosen:
            self.custom_image_label.setText("Stock Google image (default)")
            return
        ok, problems, resolved = custom_image.validate_custom_image(chosen)
        if ok:
            self.custom_image_label.setText(
                f"Custom Extreme image: {resolved}"
                + (f"  (warnings: {'; '.join(problems)})" if problems else ""))
        else:
            self.custom_image_label.setText(
                "Custom image INVALID: " + "; ".join(problems))

    def _pick_custom_image(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Pick your compiled Android image folder "
                  "(contains system.img - see android-custom/README.md)",
            str(Path.home()))
        if not folder:
            return
        ok, problems, resolved = custom_image.validate_custom_image(folder)
        if not ok:
            QMessageBox.critical(self, "Not an Android image folder",
                                 "\n".join(problems))
            return
        self.config.custom_image_dir = str(resolved)
        self._save_config()
        self._refresh_custom_image_label()
        self._refresh_status()
        self._log(f"Custom Extreme Android image selected: {resolved}. "
                  "Re-run Download & install Android (Setup page) to register it, "
                  "or reboot the emulator if it was already registered.")
        if problems:
            QMessageBox.warning(self, "Image warnings", "\n".join(problems))

    def _clear_custom_image(self) -> None:
        self.config.custom_image_dir = ""
        self._save_config()
        self._refresh_custom_image_label()
        self._refresh_status()
        self._log("Back to the stock Google image. Re-run the Android download "
                  "on the Setup page if the stock image is not installed yet.")

    def _refresh_status(self) -> None:
        if self._booting:
            self.pill.setText("● Starting Android...")
            self.pill.setStyleSheet("color:#ffb03a;")
            self.status_text.setText("Android is booting - first boot can take a few minutes.")
            self.btn_start.setText("Starting...")
            self.btn_start.setEnabled(False)
        elif self.runner.running:
            self.pill.setText("● Android running")
            self.pill.setStyleSheet("color:#5ee08a;")
            self.status_text.setText(
                "Android is running. Launch a game from Games & APKs (or inside "
                "Android), then play with your keymapping profile."
            )
            self.btn_start.setText("■  Stop Android")
            self.btn_start.setEnabled(True)
        elif self._android_ready():
            self.pill.setText("● Android ready")
            self.pill.setStyleSheet("color:#3ec6ff;")
            self.status_text.setText(
                "Android is installed and ready. Press Start Android, then launch "
                "your game. Tip: use the Extreme preset for max FPS on strong PCs."
            )
            self.btn_start.setText("▶  Start Android")
            self.btn_start.setEnabled(True)
        else:
            self.pill.setText("● Not installed")
            self.pill.setStyleSheet("color:#8b96ad;")
            self.status_text.setText(
                "Android is not downloaded yet. Go to Setup & System and press "
                "'Download & install Android' (needs ~12 GB free disk, one time)."
            )
            self.btn_start.setText("▶  Start Android")
            self.btn_start.setEnabled(False)
        self.lbl_profile.setText(self.config.preset_spec().label.split(" ")[0])

    def _refresh_checks(self) -> None:
        if not hasattr(self, "check_list"):
            return
        self.check_list.clear()
        for result in system_check.run_all_checks(self.paths.root):
            icon = {"ok": "✅", "warn": "⚠️", "fail": "❌"}.get(result.status, "❔")
            text = f"{icon} {result.label}: {result.detail}"
            item = QListWidgetItem(text)
            if result.hint:
                item.setToolTip(result.hint)
            self.check_list.addItem(item)
        self._refresh_status()

    # ----------------------------------------------------------------------
    # First-run install
    # ----------------------------------------------------------------------
    def _start_install(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        avd_name = "ExtremeAppPlayer"
        paths = self.paths

        def work(progress, log, cancelled):
            def on_progress(msg, frac):
                progress(msg, frac)

            self._read_perf_widgets()
            image = sdk_manager.run_first_install(
                paths, avd_name,
                on_progress=on_progress,
                on_log=lambda line: log(line),
                cancelled=cancelled,
                custom_image_dir=self.config.custom_image_dir,
            )
            return image

        self._worker = CallableWorker(work, self)
        self._worker.progress.connect(self._on_install_progress)
        self._worker.log_line.connect(self._log)
        self._worker.succeeded.connect(self._on_install_done)
        self._worker.failed.connect(self._on_install_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self.btn_install_android.setEnabled(False)
        self.btn_cancel_install.setEnabled(True)
        self._worker.start()
        self._log("Starting Android download (one time)...")

    def _on_install_progress(self, message: str, fraction: float) -> None:
        self.setup_step.setText(message)
        self.setup_progress.setValue(int(fraction * 100))

    def _on_install_done(self, image) -> None:
        self.config.first_run_done = True
        self._save_config()
        self._apply_avd_tuning()
        self.setup_step.setText(f"Done. System image: {image}")
        self.setup_progress.setValue(100)
        self._log("Android installed successfully. Press Start Android on the Dashboard.")
        self._refresh_status()
        self._refresh_packages()
        QMessageBox.information(self, "Android ready",
                                "ExtremeAppPlayer's Android is installed.\n"
                                "Press Start Android on the Dashboard to play.")

    def _on_install_failed(self, message: str) -> None:
        self.setup_step.setText("Installation stopped.")
        self._log("Installation failed: " + message)
        QMessageBox.critical(
            self, "Installation failed",
            message + "\n\nCheck the Setup log and your internet connection, "
                      "then try again. Nothing is deleted by retrying.",
        )
        self._refresh_status()

    def _on_worker_finished(self) -> None:
        self.btn_install_android.setEnabled(True)
        self.btn_cancel_install.setEnabled(False)
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    def _cancel_worker(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self._log("Cancelling...")

    def _enable_hypervisor(self) -> None:
        result = QMessageBox.question(
            self, "Enable Windows features?",
            "This opens an elevated PowerShell running DISM to enable "
            "'Windows Hypervisor Platform' and 'VirtualMachinePlatform'.\n\n"
            "Windows will ask for administrator permission and you must "
            "RESTART the PC afterwards.\n\nContinue?",
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        try:
            import subprocess

            subprocess.Popen(system_check.dism_enable_hypervisor_command())
            self._log("Requested DISM feature enable (approve the UAC prompt, then restart Windows).")
        except Exception as exc:
            QMessageBox.critical(self, "Could not launch", str(exc))

    def _open_data_folder(self) -> None:
        try:
            import subprocess

            if is_windows():
                subprocess.Popen(["explorer.exe", str(self.paths.root)])
            else:
                webbrowser.open("file://" + str(self.paths.root))
        except Exception as exc:
            QMessageBox.critical(self, "Could not open folder", str(exc))

    def _delete_android_data(self) -> None:
        answer = QMessageBox.warning(
            self, "Delete Android data?",
            "This deletes the downloaded Android SDK, system image and your "
            "device (apps/games inside Android included). Your keymapping "
            "profiles are kept.\n\nReally delete?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.runner.running:
            self._stop_engine()
            self.runner.stop(self.adb)
        import shutil

        for folder in (self.paths.sdk_root, self.paths.avd_home):
            shutil.rmtree(folder, ignore_errors=True)
        self.config.first_run_done = False
        self._save_config()
        self._log("Android data deleted. Re-run the download on this page to reinstall.")
        self._refresh_status()

    # ----------------------------------------------------------------------
    # Performance page wiring
    # ----------------------------------------------------------------------
    def _load_perf_widgets(self) -> None:
        cfg = self.config
        idx = self.perf_preset.findData(cfg.preset)
        if idx >= 0:
            self.perf_preset.setCurrentIndex(idx)
        self._sync_preset_widgets()
        ridx = self.perf_resolution.findData(cfg.resolution)
        if ridx >= 0:
            self.perf_resolution.setCurrentIndex(ridx)
        self.perf_dpi.setValue(cfg.dpi)
        self.perf_ram_auto.setChecked(cfg.ram_mb <= 0)
        self.perf_ram.setValue(cfg.ram_mb if cfg.ram_mb > 0 else 4096)
        self.perf_cores_auto.setChecked(cfg.cores <= 0)
        self.perf_cores.setValue(cfg.cores if cfg.cores > 0 else 4)
        gidx = self.perf_gpu.findData(cfg.gpu_mode)
        if gidx >= 0:
            self.perf_gpu.setCurrentIndex(gidx)
        fidx = self.perf_fps.findData(cfg.fps_target)
        if fidx >= 0:
            self.perf_fps.setCurrentIndex(fidx)
        aidx = self.perf_accel.findText(cfg.accel)
        if aidx >= 0:
            self.perf_accel.setCurrentIndex(aidx)
        self.perf_netfast.setChecked(cfg.netfast)
        self.perf_fastboot.setChecked(cfg.fast_boot)
        self.perf_keymap.setChecked(cfg.keymapping_enabled)
        self.accent_preview.setStyleSheet(f"color: {cfg.accent_color}; font-size: 20px;")
        self.cust_home.setChecked(cfg.extreme_home_enabled)
        self.cust_hide_stock.setChecked(cfg.hide_stock_apps)
        self.cust_boot_game.setChecked(cfg.boot_into_last_game)
        self.cust_gamepad.setChecked(cfg.gamepad_enabled)
        self.cust_overlay.setChecked(cfg.show_fps_overlay)
        self.cust_autofocus.setChecked(cfg.auto_focus_game)
        self.cust_minimize.setChecked(cfg.minimize_on_play)
        widx = self.cust_window_fit.findData(cfg.window_fit)
        if widx >= 0:
            self.cust_window_fit.setCurrentIndex(widx)
        eidx = self.perf_engine.findData(cfg.engine_mode)
        if eidx >= 0:
            self.perf_engine.setCurrentIndex(eidx)
        self._refresh_custom_image_label()

    def _sync_preset_widgets(self) -> None:
        preset = performance.get_preset(self.perf_preset.currentData() or "balanced")
        self.preset_desc.setText(preset.description)
        ridx = self.perf_resolution.findData(preset.resolution)
        if ridx >= 0:
            self.perf_resolution.setCurrentIndex(ridx)
        self.perf_dpi.setValue(preset.dpi)
        gidx = self.perf_gpu.findData(preset.gpu_mode)
        if gidx >= 0:
            self.perf_gpu.setCurrentIndex(gidx)
        fidx = self.perf_fps.findData(preset.fps_target)
        if fidx >= 0:
            self.perf_fps.setCurrentIndex(fidx)
        if preset.accel in ("auto", "on", "off"):
            self.perf_accel.setCurrentText(preset.accel)
        self.perf_netfast.setChecked(preset.netfast)
        engine = "tcg" if preset.name == "lowpc" else "whpx"
        eidx = self.perf_engine.findData(engine)
        if eidx >= 0:
            self.perf_engine.setCurrentIndex(eidx)

    def _on_preset_chosen(self, _idx: int) -> None:
        self._sync_preset_widgets()

    def _recommend_preset(self) -> None:
        total = system_check.total_ram_mb()
        cores = system_check.logical_cores()
        if total >= 12288 and cores >= 8:
            name = "extreme"
        elif total >= 8192:
            name = "performance"
        elif total >= 6144:
            name = "balanced"
        else:
            name = "low"
        idx = self.perf_preset.findData(name)
        if idx >= 0:
            self.perf_preset.setCurrentIndex(idx)
        self.perf_ram_auto.setChecked(True)
        self.perf_cores_auto.setChecked(True)
        self._log(
            f"Recommended preset for this PC ({total // 1024} GB RAM, {cores} threads): "
            f"{performance.get_preset(name).label}. Press Save to apply."
        )

    def _read_perf_widgets(self) -> None:
        cfg = self.config
        cfg.preset = str(self.perf_preset.currentData() or "balanced")
        cfg.resolution = str(self.perf_resolution.currentData() or "1080p")
        cfg.dpi = int(self.perf_dpi.value())
        cfg.ram_mb = 0 if self.perf_ram_auto.isChecked() else int(self.perf_ram.value())
        cfg.cores = 0 if self.perf_cores_auto.isChecked() else int(self.perf_cores.value())
        cfg.gpu_mode = str(self.perf_gpu.currentData() or "host")
        cfg.fps_target = int(self.perf_fps.currentData() or 90)
        cfg.accel = self.perf_accel.currentText()
        cfg.engine_mode = str(self.perf_engine.currentData() or "whpx")
        cfg.netfast = self.perf_netfast.isChecked()
        cfg.fast_boot = self.perf_fastboot.isChecked()
        cfg.keymapping_enabled = self.perf_keymap.isChecked()
        cfg.extreme_home_enabled = self.cust_home.isChecked()
        cfg.hide_stock_apps = self.cust_hide_stock.isChecked()
        cfg.boot_into_last_game = self.cust_boot_game.isChecked()
        cfg.gamepad_enabled = self.cust_gamepad.isChecked()
        cfg.show_fps_overlay = self.cust_overlay.isChecked()
        cfg.auto_focus_game = self.cust_autofocus.isChecked()
        cfg.minimize_on_play = self.cust_minimize.isChecked()
        cfg.window_fit = str(self.cust_window_fit.currentData() or "fit")
        self._keymap_on = cfg.keymapping_enabled
        if self._engine is not None:
            self._engine.set_enabled(self._keymap_on)

    def _save_performance(self) -> None:
        self._read_perf_widgets()
        self._save_config()
        self.setStyleSheet(stylesheet_for(self.config.accent_color))
        applied = self._apply_avd_tuning()
        if self.runner.running:
            self._log("Performance saved. Restart Android (Stop, then Start) to apply "
                      "RAM / cores / resolution changes.")
        elif applied:
            self._log("Performance saved and written to the device config.")
        else:
            self._log("Performance saved (device config will be written when Android is installed).")
        self._refresh_status()

    def _apply_avd_tuning(self) -> bool:
        ram = self.config.effective_ram_mb(system_check.total_ram_mb())
        cores = self.config.effective_cores(system_check.logical_cores())
        return avd_manager.update_avd_config(
            self.paths, "ExtremeAppPlayer",
            resolution_key=self.config.resolution, dpi=self.config.dpi,
            ram_mb=ram, cores=cores, gpu_mode=self.config.gpu_mode,
        )

    # ----------------------------------------------------------------------
    # Emulator lifecycle
    # ----------------------------------------------------------------------
    def _toggle_emulator(self) -> None:
        if self.runner.running or self._booting:
            self._stop_emulator()
        else:
            self._start_emulator()

    def _effective(self) -> tuple[int, int]:
        return (
            self.config.effective_ram_mb(system_check.total_ram_mb()),
            self.config.effective_cores(system_check.logical_cores()),
        )

    def _start_emulator(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if not self._android_ready():
            self._go(5)
            return
        self._read_perf_widgets()
        self._save_config()
        self._apply_avd_tuning()
        ram, cores = self._effective()
        accel = performance.launch_accel_for(self.config.engine_mode,
                                             self.config.accel)
        if self.config.engine_mode == "tcg":
            self._log("No-hypervisor mode (TCG software CPU): Android will boot "
                      "without Hyper-V, but expect much lower FPS. "
                      "WHPX with Memory Integrity OFF is faster if your PC allows it.")
        cmd = self.runner.build_command(
            "ExtremeAppPlayer", ram_mb=ram, cores=cores,
            gpu_mode=self.config.gpu_mode, accel=accel,
            netfast=self.config.netfast, fast_boot=self.config.fast_boot,
        )
        adb = self.adb
        runner = self.runner

        def work(progress, log, _cancelled):
            log("Launching Android emulator: " + " ".join(cmd[1:]))
            proc = runner.start(cmd, on_log=log)
            if proc.poll() is not None:
                raise RuntimeError(
                    "The emulator exited immediately. If virtualization/WHPX is "
                    "disabled, fix it on the Setup page, then try again."
                )
            progress("Waiting for Android to boot...", 0.4)
            ok = adb.wait_boot_completed(timeout_s=360,
                                         on_progress=lambda m: progress(m, 0.5))
            if not ok:
                raise RuntimeError(
                    "Android did not finish booting in time. Try the Low preset "
                    "or a different Graphics mode on the Performance page."
                )
            progress("Applying performance tweaks...", 0.8)
            runner.apply_guest_tweaks(adb, self.config.fps_target, on_log=log)

            # --- Gaming shell (v1.1): hide the stock Android underneath ---
            progress("Setting up your gaming device...", 0.85)
            try:
                from app.core import gaming_profile

                gaming_profile.apply_gaming_profile(
                    adb, hide_stock=self.config.hide_stock_apps, on_log=log)
            except Exception as exc:
                log(f"Gaming profile skipped: {exc}")

            if self.config.extreme_home_enabled:
                try:
                    from app.core import home_launcher, sdk_manager as _sdk

                    java_home = home_launcher.java_home_for(self.paths)
                    if java_home is None:
                        raise RuntimeError("no JDK 17+ found")
                    # Upgraders from v1.0 won't have build-tools yet - fetch
                    # them now (first boot only, then it's instant).
                    if home_launcher.latest_build_tools(self.paths.sdk_root) is None:
                        log("Downloading tools for the Extreme Game Center home screen...")
                        _sdk.ensure_build_tools(self.paths, java_home, on_log=log)
                    if not home_launcher.is_installed(adb):
                        apk = home_launcher.ensure_home_apk(
                            self.paths, java_home, on_log=log)
                        home_launcher.install_and_set_home(adb, apk, on_log=log)
                    else:
                        home_launcher.set_default_home(adb, on_log=log)
                except Exception as exc:
                    # Cosmetic layer only - never block playing a game.
                    log(f"Extreme Game Center home skipped ({exc}). "
                        "You can retry from Customize settings; your games still work.")

            if self.config.boot_into_last_game and self.config.last_package:
                progress("Launching your last game...", 0.92)
                try:
                    adb.launch_package(self.config.last_package)
                    log(f"Boot straight into {self.config.last_package} "
                        "(no stock Android home screen).")
                except Exception as exc:
                    log(f"Could not auto-launch last game: {exc}")

            size = adb.wm_size()
            touch = discover_touch_device(adb)
            log(f"Display size: {size[0]}x{size[1]}")
            return {
                "display": size,
                "touch": (touch.path, touch.max_x, touch.max_y, touch.name) if touch else None,
            }

        self._booting = True
        self._refresh_status()
        self._worker = CallableWorker(work, self)
        self._worker.progress.connect(lambda m, _f: self._log(m))
        self._worker.log_line.connect(self._log)
        self._worker.succeeded.connect(self._on_boot_done)
        self._worker.failed.connect(self._on_boot_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_boot_done(self, result: dict) -> None:
        self._booting = False
        size = result.get("display") or SCREENSHOT_FALLBACK
        self._display_size = (int(size[0]), int(size[1]))
        self._device_online = True

        touch_info = result.get("touch")
        if touch_info:
            from app.core.input_engine import TouchDevice

            device = TouchDevice(path=touch_info[0], max_x=int(touch_info[1]),
                                 max_y=int(touch_info[2]), name=str(touch_info[3]))
            self._shell = PersistentShell(self.paths.adb_exe(), self.adb.serial)
            self._injector = SendeventInjector(self._shell, device)
            self._log(f"Keymapping touch device: {device.path} ({device.name})")
        else:
            self._injector = None
            self._log("WARNING: could not find the touchscreen device for keymapping. "
                      "Game controls will use the emulator window mouse/keyboard only.")

        if self._injector is not None:
            package = self.config.last_package
            profile = self.store.get_for_package(package) if package else self.store.get_for_package("")
            self._engine = KeymapEngine(profile, self._injector,
                                        lambda: self._display_size)
            self._engine.set_enabled(self._keymap_on and profile.enabled)
            self._start_raw_input()
            self._start_gamepad()
            if self.config.show_fps_overlay:
                self._overlay_timer.start()
                QTimer.singleShot(400, self._position_overlay)
            self._tick_timer.start()
            self._display_timer.start()
            self._log(f"Keymapping active with profile '{profile.name}' "
                      f"(toggle key {self.config.toggle_key}).")
        else:
            self._engine = None

        if self._fps_poller is None or not self._fps_poller.isRunning():
            self._fps_poller = FpsPoller(self.fps_monitor,
                                         lambda: self.config.last_package, self)
            self._fps_poller.fps_updated.connect(self._on_fps)
            self._fps_poller.start()
        self.lbl_fps.setText("—")
        self._refresh_status()
        self._refresh_packages()  # populate Quick Play tiles + profile packages
        self._log("Android is up. Pick a game in Quick Play - no need to touch "
                  "the stock Android home screen.")
        if self.config.auto_focus_game:
            QTimer.singleShot(800, self._focus_game_window)

    def _on_boot_failed(self, message: str) -> None:
        self._booting = False
        self._log("Start failed: " + message)
        self._refresh_status()
        QMessageBox.critical(self, "Could not start Android",
                             message + "\n\nSee Setup & System for the checks.")

    def _stop_emulator(self) -> None:
        self._stop_engine()
        self._log("Stopping Android...")

        def work(_progress, log, _cancelled):
            self.runner.stop(self.adb, timeout_s=20)
            log("Android stopped.")

        self._worker = CallableWorker(work, self)
        self._worker.log_line.connect(self._log)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.finished.connect(self._refresh_status)
        self._worker.start()
        self._refresh_status()

    def _stop_engine(self) -> None:
        self._tick_timer.stop()
        self._display_timer.stop()
        if self._engine is not None:
            self._engine.release_all()
            self._engine = None
        if self._gamepad_thread is not None:
            try:
                self._gamepad_thread.stop()
            except Exception:
                pass
            self._gamepad_thread = None
        self._overlay_timer.stop()
        if self._overlay is not None:
            self._overlay.hide_overlay()
        if self._raw_thread is not None:
            try:
                self._raw_thread.stop()
            except Exception:
                pass
            self._raw_thread = None
        if self._fps_poller is not None:
            self._fps_poller.stop()
            self._fps_poller = None
        if self._shell is not None:
            self._shell.close()
            self._shell = None
        self._injector = None
        self._anchor = None
        self._device_online = False
        self.lbl_fps.setText("—")
        self.lbl_frame.setText("—")
        self.lbl_long.setText("—")

    def _on_fps(self, stats: dict) -> None:
        if self.config.show_fps_overlay and self._overlay is not None:
            self._overlay.set_stats(stats.get("fps", "—"), stats.get("frame_ms", "—"))
        self.lbl_fps.setText(str(stats.get("fps", "—")))
        self.lbl_frame.setText(f"{stats.get('frame_ms', '—')} ms")
        self.lbl_long.setText(f"{stats.get('long_frame_pct', '—')} %")

    # ----------------------------------------------------------------------
    # Input pipeline
    # ----------------------------------------------------------------------
    # -- gamepad / overlay / rotation / driver -------------------------------
    def _start_gamepad(self) -> None:
        self._gamepad_thread = None
        if not is_windows() or self._engine is None or not self.config.gamepad_enabled:
            return
        from app.core.xinput_gamepad import XInputThread

        engine = self._engine
        thread = XInputThread(
            on_left_stick=lambda x, y: engine.on_gamepad_left_stick(x, y),
            on_right_stick=lambda x, y: engine.on_gamepad_right_stick(x, y),
            on_button=lambda name, pressed: engine.on_gamepad_button(name, pressed),
        )
        thread.start()
        self._gamepad_thread = thread
        self._log("Controller support on (Xbox/XInput). Bind GAMEPAD_* "
                  "buttons in Keymapping profiles.")

    def _ensure_overlay(self):
        if self._overlay is None:
            from app.ui.fps_overlay import FpsOverlay

            self._overlay = FpsOverlay()
        return self._overlay

    def _position_overlay(self) -> None:
        if not self.config.show_fps_overlay or not self.runner.running:
            if self._overlay is not None:
                self._overlay.hide_overlay()
            return
        try:
            from app.ui.win32_window import find_emulator_window, get_window_rect

            hwnd = find_emulator_window(self.paths.emulator_exe())
            rect = get_window_rect(hwnd) if hwnd else None
            overlay = self._ensure_overlay()
            if rect is None:
                overlay.hide_overlay()
            else:
                overlay.place_over(rect)
        except Exception:
            pass

    def _rotate_screen(self) -> None:
        if not self.runner.running:
            self._log("Start Android first, then rotate.")
            return
        try:
            self.adb.run("emu", "rotate", timeout=20, check=False)
            self._log("Screen rotated (landscape/portrait). "
                      "Keymapping coordinates follow automatically.")
            self._refresh_display_async()
        except Exception as exc:
            self._log(f"Rotate failed: {exc}")

    def _check_driver(self) -> None:
        from app.core import driver_probe

        status = driver_probe.query_driver()
        report = status.report()
        self._log(report)
        QMessageBox.information(self, "ExtremeHypervisor driver (M0 probe)", report)

    # -- Instances page -------------------------------------------------------
    def _build_instances(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 6, 18, 18)
        lay.setSpacing(12)
        card, cl = _card("Android instances (multi-instance)")
        cl.addWidget(QLabel(
            "Run several Androids at once (each gets its own port/data). "
            "The Main instance (port 5554) is the fully-featured one with "
            "keymapping + FPS + gamepad; extras boot/play in their own "
            "windows - click a window to play it. Switching which window "
            "has focus is how every emulator routes your keyboard.",
            objectName="muted"))
        self.instance_list = QListWidget()
        self.instance_list.itemSelectionChanged.connect(self._refresh_instance_buttons)
        cl.addWidget(self.instance_list, 1)
        brow = QHBoxLayout()
        self.btn_inst_new = QPushButton("➕ New instance")
        self.btn_inst_new.clicked.connect(self._create_instance)
        self.btn_inst_clone = QPushButton("⧉ Clone selected")
        self.btn_inst_clone.clicked.connect(self._clone_instance)
        self.btn_inst_start = QPushButton("▶ Start selected")
        self.btn_inst_start.clicked.connect(self._start_selected_instance)
        self.btn_inst_stop = QPushButton("■ Stop selected")
        self.btn_inst_stop.clicked.connect(self._stop_selected_instance)
        self.btn_inst_delete = QPushButton("🗑 Delete selected", objectName="danger")
        self.btn_inst_delete.clicked.connect(self._delete_instance)
        for b in (self.btn_inst_new, self.btn_inst_clone, self.btn_inst_start,
                  self.btn_inst_stop, self.btn_inst_delete):
            brow.addWidget(b)
        cl.addLayout(brow)
        lay.addWidget(card, 1)
        self._refresh_instance_list()
        return page

    def _instance_running(self, inst) -> bool:
        if inst.port == 5554:
            return self.runner.running
        runner = self._extra_runners.get(inst.name)
        return bool(runner and runner.running)

    def _refresh_instance_list(self) -> None:
        if not hasattr(self, "instance_list"):
            return
        current = self._selected_instance_name()
        self.instance_list.clear()
        for inst in self.instance_store.instances:
            state = "running" if self._instance_running(inst) else "stopped"
            label = "★ " if inst.port == 5554 else "· "
            item = QListWidgetItem(
                f"{label}{inst.name}  —  {inst.avd_name}  •  port {inst.port}  •  {state}")
            item.setData(Qt.ItemDataRole.UserRole, inst.name)
            self.instance_list.addItem(item)
            if inst.name == current:
                self.instance_list.setCurrentItem(item)

    def _selected_instance_name(self) -> str:
        item = self.instance_list.currentItem() if hasattr(self, "instance_list") else None
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else ""

    def _refresh_instance_buttons(self) -> None:
        pass  # buttons always available; actions validate selection

    def _create_instance(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "New instance", "Instance name:")
        if not ok or not name.strip():
            return
        if not self._android_ready() and not self.paths.android_ready():
            QMessageBox.warning(self, "Android not installed",
                                "Download Android first (Setup page), then create instances.")
            self._go(5)
            return
        inst = self.instance_store.add(name.strip())
        self._log(f"Creating instance '{inst.name}' ({inst.avd_name}, port {inst.port})...")
        paths = self.paths
        ram, cores = self._effective()

        def work(_progress, log, _cancelled):
            image = paths.installed_system_image()
            if self.config.custom_image_dir:
                ok_img, _p, resolved = custom_image.validate_custom_image(
                    self.config.custom_image_dir)
                if ok_img and resolved is not None:
                    custom_image.create_custom_avd(
                        paths, resolved, inst.avd_name,
                        resolution_key=self.config.resolution, dpi=self.config.dpi,
                        ram_mb=ram, cores=cores, gpu_mode=self.config.gpu_mode)
                    log(f"Instance {inst.name} created from your custom image.")
                    return inst.name
            if not image:
                raise RuntimeError("No system image available - run the Android download first.")
            java_home = None
            from app.core.home_launcher import java_home_for

            java_home = java_home_for(paths)
            avd_manager.create_avd(paths, inst.avd_name, image, java_home, on_log=log)
            avd_manager.update_avd_config(
                paths, inst.avd_name, resolution_key=self.config.resolution,
                dpi=self.config.dpi, ram_mb=ram, cores=cores,
                gpu_mode=self.config.gpu_mode)
            log(f"Instance {inst.name} ready on port {inst.port}.")
            return inst.name

        self._worker = CallableWorker(work, self)
        self._worker.log_line.connect(self._log)
        self._worker.succeeded.connect(lambda _r: self._refresh_instance_list())
        self._worker.failed.connect(lambda m: QMessageBox.critical(self, "Create failed", m))
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _clone_instance(self) -> None:
        name = self._selected_instance_name()
        inst = self.instance_store.get(name) if name else None
        if inst is None:
            return
        new_inst = self.instance_store.add(f"{inst.name} copy")
        try:
            clone_avd(self.paths, inst.avd_name, new_inst.avd_name, on_log=self._log)
        except Exception as exc:
            self.instance_store.remove(new_inst.name)
            QMessageBox.critical(self, "Clone failed", str(exc))
            return
        self._refresh_instance_list()
        self._log(f"Cloned '{inst.name}' -> '{new_inst.name}' (port {new_inst.port}).")

    def _start_selected_instance(self) -> None:
        name = self._selected_instance_name()
        inst = self.instance_store.get(name) if name else None
        if inst is None:
            return
        if inst.port == 5554:
            self._go(0)
            self._start_emulator()
            return
        if inst.name in self._extra_runners and self._extra_runners[inst.name].running:
            return
        ram, cores = self._effective()
        accel = performance.launch_accel_for(self.config.engine_mode, self.config.accel)
        runner = EmulatorRunner(self.paths, serial=inst.serial)
        self._extra_runners[inst.name] = runner
        cmd = runner.build_command(
            inst.avd_name, ram_mb=ram, cores=cores, gpu_mode=self.config.gpu_mode,
            accel=accel, netfast=self.config.netfast, fast_boot=self.config.fast_boot)
        adb = AdbClient(self.paths.adb_exe(), serial=inst.serial)

        def work(_progress, log, _cancelled):
            log(f"Starting instance {inst.name} on port {inst.port}...")
            runner.start(cmd, on_log=log)
            ok = adb.wait_boot_completed(timeout_s=360)
            if not ok:
                raise RuntimeError(f"Instance {inst.name} did not finish booting.")
            log(f"Instance {inst.name} is up ({inst.serial}).")
            return inst.name

        self._worker = CallableWorker(work, self)
        self._worker.log_line.connect(self._log)
        self._worker.succeeded.connect(lambda _r: self._refresh_instance_list())
        self._worker.failed.connect(lambda m: self._log(f"Instance start failed: {m}"))
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _stop_selected_instance(self) -> None:
        name = self._selected_instance_name()
        inst = self.instance_store.get(name) if name else None
        if inst is None:
            return
        if inst.port == 5554:
            self._stop_emulator()
            return
        runner = self._extra_runners.get(inst.name)
        if runner is not None:
            adb = AdbClient(self.paths.adb_exe(), serial=inst.serial)
            threading.Thread(target=lambda: runner.stop(adb), daemon=True).start()
            self._log(f"Stopping instance {inst.name}...")
        QTimer.singleShot(1200, self._refresh_instance_list)

    def _delete_instance(self) -> None:
        name = self._selected_instance_name()
        inst = self.instance_store.get(name) if name else None
        if inst is None:
            return
        if inst.port == 5554:
            QMessageBox.information(self, "Main instance",
                                    "The Main instance (port 5554) can't be deleted. "
                                    "Use Setup -> Delete Android data to reset everything.")
            return
        answer = QMessageBox.question(
            self, "Delete instance?",
            f"Delete instance '{inst.name}' and ALL its Android data (games/saves inside it)?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self._instance_running(inst):
            self._stop_selected_instance()
        removed = self.instance_store.remove(inst.name)
        if removed is not None:
            delete_avd(self.paths, inst.avd_name)
            self._extra_runners.pop(inst.name, None)
            self._log(f"Instance {inst.name} deleted.")
        self._refresh_instance_list()

    def _start_raw_input(self) -> None:
        self._raw_thread = None
        if not is_windows() or self._engine is None:
            return
        from app.core.raw_input_windows import RawInputThread

        def on_key(name, pressed):
            # Suspend/resume hotkey (debounced against key repeat).
            if name == self.config.toggle_key and pressed:
                now = time.monotonic() * 1000
                if now - self._last_toggle_ms > 350:
                    self._last_toggle_ms = now
                    self._keymap_on = not self._keymap_on
                    if self._engine is not None:
                        self._engine.set_enabled(self._keymap_on)
                    QTimer.singleShot(0, lambda: self._log(
                        f"Keymapping {'ON' if self._keymap_on else 'OFF'} "
                        f"(press {self.config.toggle_key} to toggle)."))
                return
            if self._engine is not None:
                self._engine.on_key(name, pressed)

        def on_mouse_button(name, pressed):
            if self._engine is not None:
                self._engine.on_mouse_button(name, pressed)

        def on_mouse_move(dx, dy):
            if self._engine is not None:
                self._engine.on_mouse_move(dx, dy)

        def on_wheel(direction):
            if self._engine is not None:
                self._engine.on_wheel(direction)

        thread = RawInputThread(on_key=on_key, on_mouse_button=on_mouse_button,
                                on_mouse_move=on_mouse_move, on_wheel=on_wheel)
        thread.start()
        self._raw_thread = thread

    def _tick(self) -> None:
        if self._engine is None:
            return
        self._engine.tick()
        if is_windows() and self._engine.mouse_captured():
            try:
                from app.core.raw_input_windows import get_cursor_pos, set_cursor_pos

                if self._anchor is None:
                    self._anchor = get_cursor_pos()
                set_cursor_pos(self._anchor[0], self._anchor[1])
            except Exception:
                pass
        elif self._engine.mouse_captured() is False:
            self._anchor = None

    def _refresh_display_async(self) -> None:
        if not self.runner.running:
            return

        def fetch():
            try:
                self._display_size = self.adb.wm_size()
            except Exception:
                pass

        threading.Thread(target=fetch, daemon=True).start()

    def keyPressEvent(self, event):  # noqa: N802 - Qt fallback (non-Windows / raw failed)
        if self._engine is not None and not is_windows():
            name = qt_key_to_name(event.key())
            if name:
                self._engine.on_key(name, not event.isAutoRepeat())
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):  # noqa: N802
        if self._engine is not None and not is_windows():
            name = qt_key_to_name(event.key())
            if name:
                self._engine.on_key(name, False)
        super().keyReleaseEvent(event)

    def _apply_profile(self, profile) -> None:
        if self._engine is not None:
            self._engine.set_profile(profile)
            self._engine.set_enabled(self._keymap_on and profile.enabled)
            self._log(f"Keymapping profile '{profile.name}' applied live.")
        # Keep global settings in sync for next boot.
        self.config.mouse_sensitivity = float(profile.settings.get("mouse_sensitivity", 6.0))
        self.config.aim_mode = str(profile.settings.get("aim_mode", "shoot"))
        self._save_config()

    # ----------------------------------------------------------------------
    # Games / APKs
    # ----------------------------------------------------------------------
    def eventFilter(self, watched, event):  # noqa: N802 - app-wide APK drag&drop
        from PySide6.QtCore import QEvent

        if event.type() in (QEvent.Type.DragEnter, QEvent.Type.Drop):
            urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
            apks = [u.toLocalFile() for u in urls if u.toLocalFile().lower().endswith(".apk")]
            if apks:
                if event.type() == QEvent.Type.DragEnter:
                    event.acceptProposedAction()
                else:
                    self._go(3)
                    self._install_apk(Path(apks[0]))
                    event.acceptProposedAction()
                return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event):  # noqa: N802
        if event.mimeData().hasUrls() and any(
            u.toLocalFile().lower().endswith(".apk") for u in event.mimeData().urls()
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):  # noqa: N802
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".apk"):
                self._install_apk(Path(path))
                break
        event.acceptProposedAction()

    def _pick_apk(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose an APK", str(Path.home()), "Android packages (*.apk)"
        )
        if path:
            self._install_apk(Path(path))

    def _install_apk(self, apk_path: Path) -> None:
        if not self.runner.running:
            QMessageBox.warning(self, "Android is not running",
                                "Start Android first, then install APKs.")
            return

        def work(_progress, log, _cancelled):
            log(f"Installing {apk_path.name}...")
            self.adb.install_apk(apk_path)
            log(f"Installed {apk_path.name}.")

        self._worker = CallableWorker(work, self)
        self._worker.log_line.connect(self._log)
        self._worker.succeeded.connect(lambda _r: self._refresh_packages())
        self._worker.failed.connect(lambda m: QMessageBox.critical(self, "Install failed", m))
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _refresh_packages(self) -> None:
        if not self.runner.running:
            return

        def work(_progress, _log, _cancelled):
            return self.adb.list_packages()

        self._worker = CallableWorker(work, self)
        self._worker.succeeded.connect(self._on_packages)
        self._worker.failed.connect(lambda _m: None)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_packages(self, packages: list[str]) -> None:
        self._all_packages = packages
        self.pkg_list.clear()
        for pkg in packages:
            item = QListWidgetItem(pkg)
            item.setData(Qt.ItemDataRole.UserRole, pkg)
            self.pkg_list.addItem(item)
        self.keymap_page.set_packages(packages)

    def _filter_packages(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self.pkg_list.count()):
            item = self.pkg_list.item(i)
            item.setHidden(needle not in str(item.data(Qt.ItemDataRole.UserRole)).lower())

    def _launch_selected(self) -> None:
        self._launch_package(self._selected_package())

    def _launch_package(self, package: str) -> None:
        """Play like a real emulator: launch game -> focus game window ->
        (optionally) launcher steps aside to the tray. No stock Android
        screens in between."""
        if not package or not self.runner.running:
            return

        def work(_progress, log, _cancelled):
            log(f"Launching {package}...")
            self.adb.launch_package(package)

        self._worker = CallableWorker(work, self)
        self._worker.log_line.connect(self._log)
        self._worker.failed.connect(lambda m: self._log("Launch failed: " + m))
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

        self.config.last_package = package
        self._save_config()
        # Every game gets its OWN customizable profile (auto-created once,
        # like MSI/BlueStacks), never a one-size-fits-all layout.
        profile = self.store.ensure_profile_for_package(package)
        self.keymap_page.refresh_profiles(select_name=profile.name)
        self._apply_profile(profile)
        self._log(f"Tracking FPS for {package}; profile '{profile.name}' is active. "
                  "Open Keymapping and drag controls onto this game's buttons if needed.")
        self._refresh_quick_tiles()
        if self.config.auto_focus_game:
            QTimer.singleShot(900, self._focus_game_window)
        if self.config.minimize_on_play:
            QTimer.singleShot(1400, self._minimize_to_tray)

    # -- Game Center helpers ---------------------------------------------------
    def _quick_play(self, package_key: str) -> None:
        if not self.runner.running:
            self._log("Starting Android first - your game will launch right after.")
            self._start_emulator()
            return
        package = package_key or self.config.last_package or ""
        if not package:
            self._log("No last game yet - install one from Games & APKs or the Play Store.")
            self._go(3)
            return
        installed = getattr(self, "_installed_packages", set())
        if package not in installed:
            # Not installed yet: send the player to the right store page.
            self._log(f"{package} is not installed yet - opening its Play Store page...")
            try:
                self.adb.shell(
                    f"am start -a android.intent.action.VIEW -d market://details?id={package}",
                    timeout=30)
            except Exception:
                self._open_play_store()
            return
        self._launch_package(package)

    def _refresh_quick_tiles(self) -> None:
        installed = getattr(self, "_installed_packages", set())
        if not installed and self.runner.running:
            return
        labels_by_pkg = {pkg: label for label, pkg in getattr(self, "_quick_games", [])}
        for _label, pkg in getattr(self, "_quick_games", []):
            tile = self._quick_tiles.get(pkg)
            if tile is None:
                continue
            base = labels_by_pkg.get(pkg, "")
            if pkg == "":
                tile.setText(f"{base} ({self.config.last_package.rsplit('.', 1)[-1]})"
                             if self.config.last_package else base)
            elif pkg in installed:
                tile.setText(f"▶  Play {base.split('  ', 1)[-1]}")
            elif self.runner.running:
                tile.setText(f"⬇  Install {base.split('  ', 1)[-1]}")
            else:
                tile.setText(base)

    def _focus_game_window(self) -> None:
        try:
            from app.ui.win32_window import focus_emulator_window

            ok = focus_emulator_window(self.paths.emulator_exe(),
                                       fit_mode=self.config.window_fit)
            if ok:
                self._log("Game window focused" +
                          ("" if self.config.window_fit == "default"
                           else " and fitted to your screen") + ".")
            else:
                self._log("Game window not found yet - click the Android window to play.")
        except Exception as exc:
            self._log(f"Could not focus game window: {exc}")

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = self.windowIcon()
        if icon.isNull():
            from PySide6.QtGui import QIcon

            candidate = Path(__file__).resolve().parents[2] / "assets" / "extreme.ico"
            if candidate.is_file():
                icon = QIcon(str(candidate))
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip("ExtremeAppPlayer - double-click to open")
        menu = QMenu()
        show_action = menu.addAction("Open ExtremeAppPlayer")
        show_action.triggered.connect(self._restore_from_tray)
        play_action = menu.addAction("Start / Stop Android")
        play_action.triggered.connect(self._toggle_emulator)
        menu.addSeparator()
        quit_action = menu.addAction("Quit ExtremeAppPlayer")
        quit_action.triggered.connect(self.close)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(
            lambda reason: self._restore_from_tray()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)
        self._tray.show()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _minimize_to_tray(self) -> None:
        self._log("Launcher minimized - you're playing. Double-click the "
                  "ExtremeAppPlayer tray icon (bottom-right) to return. "
                  f"Press {self.config.toggle_key} any time in-game to "
                  "suspend/resume keymapping.")
        if self._tray is not None:
            self._tray.showMessage(
                "Now playing", "ExtremeAppPlayer is running in the tray.",
                QSystemTrayIcon.MessageIcon.Information, 2500)
        self.showMinimized()

    def _choose_accent(self) -> None:
        from PySide6.QtGui import QColor

        current = QColor(self.config.accent_color)
        chosen = QColorDialog.getColor(current, self, "Choose accent color")
        if chosen.isValid():
            self.config.accent_color = chosen.name()
            self.accent_preview.setStyleSheet(
                f"color: {self.config.accent_color}; font-size: 20px;")
            self._save_config()
            self.setStyleSheet(stylesheet_for(self.config.accent_color))
            self._log(f"Accent color set to {self.config.accent_color}.")

    def _uninstall_selected(self) -> None:
        package = self._selected_package()
        if not package or not self.runner.running:
            return
        answer = QMessageBox.question(self, "Uninstall", f"Uninstall {package} from Android?")
        if answer != QMessageBox.StandardButton.Yes:
            return

        def work(_progress, log, _cancelled):
            self.adb.uninstall_package(package)
            log(f"Uninstalled {package}.")

        self._worker = CallableWorker(work, self)
        self._worker.log_line.connect(self._log)
        self._worker.succeeded.connect(lambda _r: self._refresh_packages())
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _open_play_store(self) -> None:
        if not self.runner.running:
            QMessageBox.warning(self, "Android is not running",
                                "Start Android first, then open the Play Store.")
            self._go(0)
            return
        self.adb.launch_package("com.android.vending")
        self._log("Play Store launching inside Android...")

    # ----------------------------------------------------------------------
    # Shutdown
    # ----------------------------------------------------------------------
    def closeEvent(self, event):  # noqa: N802
        try:
            self._stop_engine()
            if self._worker is not None and self._worker.isRunning():
                self._worker.cancel()
            if self.runner.running:
                threading.Thread(target=lambda: self.runner.stop(self.adb),
                                 daemon=True).start()
            self._save_config()
        except Exception:
            pass
        super().closeEvent(event)
