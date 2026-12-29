"""Dark gaming theme for ExtremeAppPlayer (Qt stylesheet)."""


def stylesheet_for(accent: str = "#ff9100") -> str:
    """The theme with the user's chosen accent color applied."""
    accent = (accent or "#ff9100").strip()
    if not accent.startswith("#") or len(accent) != 7:
        accent = "#ff9100"
    return STYLESHEET.replace("#ff6a00", accent).replace("#ff9100", accent)

ACCENT = "#ff6a00"
ACCENT_2 = "#ffb03a"
BG = "#0b0e14"
PANEL = "#121826"
PANEL_2 = "#182034"
TEXT = "#e8edf7"
MUTED = "#8b96ad"

STYLESHEET = """
* { font-family: "Segoe UI", "Inter", sans-serif; color: #e8edf7; }
QMainWindow, QWidget#central { background: #0b0e14; }
QWidget#sidebar { background: #0d121e; border-right: 1px solid #1c2436; }
QWidget#card { background: #121826; border: 1px solid #1e293f; border-radius: 14px; }
QLabel#title { font-size: 20px; font-weight: 700; }
QLabel#subtitle { color: #8b96ad; font-size: 12px; }
QLabel#muted { color: #8b96ad; font-size: 12px; }
QLabel#statValue { font-size: 30px; font-weight: 800; color: #ffb03a; }
QLabel#statLabel { color: #8b96ad; font-size: 11px; text-transform: uppercase; }

QPushButton {
    background: #182034; border: 1px solid #263354; border-radius: 10px;
    padding: 9px 16px; font-size: 13px; font-weight: 600;
}
QPushButton:hover { background: #1f2a45; border-color: #35508a; }
QPushButton:pressed { background: #141d31; }
QPushButton:disabled { color: #5b657a; background: #121826; border-color: #1c2436; }
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #ff6a00, stop:1 #ff9100);
    border: none; color: #1a0e00; font-size: 14px; padding: 12px 22px;
}
QPushButton#primary:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 #ff7d1f, stop:1 #ffa02e); }
QPushButton#danger { background: #2a1620; border-color: #5a2434; color: #ff9db3; }
QPushButton#nav {
    text-align: left; background: transparent; border: none;
    border-radius: 10px; padding: 11px 14px; font-size: 14px; color: #aeb9cf;
}
QPushButton#nav:hover { background: #161f33; color: #e8edf7; }
QPushButton#nav:checked {
    background: #1b2740; color: #ffb03a;
    border-left: 3px solid #ff6a00;
}
QPushButton#statusPill {
    border-radius: 11px; padding: 5px 12px; font-size: 12px; font-weight: 700;
    background: #182034; border: 1px solid #263354; color: #8b96ad;
}

QComboBox, QSpinBox, QLineEdit, QDoubleSpinBox {
    background: #0e1422; border: 1px solid #263354; border-radius: 8px;
    padding: 7px 10px; font-size: 13px; selection-background-color: #ff6a00;
}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover { border-color: #35508a; }
QComboBox QAbstractItemView {
    background: #121826; border: 1px solid #263354; selection-background-color: #ff6a00;
    outline: none; padding: 4px;
}
QListWidget {
    background: #0e1422; border: 1px solid #1e293f; border-radius: 10px;
    padding: 6px; font-size: 13px; outline: none;
}
QListWidget::item { padding: 7px 9px; border-radius: 6px; }
QListWidget::item:selected { background: #1b2740; color: #ffb03a; }
QListWidget::item:hover { background: #182034; }
QTextEdit {
    background: #0a0e17; border: 1px solid #1e293f; border-radius: 10px;
    font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; color: #a9b6d3;
    padding: 8px;
}
QProgressBar {
    background: #0e1422; border: 1px solid #263354; border-radius: 8px;
    height: 18px; text-align: center; font-size: 11px; color: #aeb9cf;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff6a00, stop:1 #ffb03a);
    border-radius: 7px;
}
QSlider::groove:horizontal { height: 6px; background: #1b2740; border-radius: 3px; }
QSlider::handle:horizontal {
    width: 16px; height: 16px; margin: -5px 0; border-radius: 8px;
    background: #ff9100; border: 2px solid #0b0e14;
}
QSlider::sub-page:horizontal { background: #ff6a00; border-radius: 3px; }
QCheckBox { font-size: 13px; spacing: 8px; }
QCheckBox::indicator {
    width: 17px; height: 17px; border-radius: 5px; border: 1px solid #35508a;
    background: #0e1422;
}
QCheckBox::indicator:checked { background: #ff6a00; border-color: #ff6a00; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #263354; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #263354; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QGroupBox {
    border: 1px solid #1e293f; border-radius: 12px; margin-top: 14px;
    padding: 16px 12px 12px 12px; font-weight: 600; background: #101623;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #ffb03a; }
"""
