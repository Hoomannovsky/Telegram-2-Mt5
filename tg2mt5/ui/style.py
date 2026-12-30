"""Dark theme for the whole app."""

BG = "#141a24"
PANEL = "#1d2533"
FIELD = "#252f40"
BORDER = "#33405a"
TEXT = "#e6ebf2"
MUTED = "#8b97ab"
ACCENT = "#2bb3a3"
ACCENT_HOVER = "#36c9b8"
OK = "#4cc38a"
WARN = "#e8b54a"
ERROR = "#e5675c"
SIGNAL = "#5fa8ff"

STYLESHEET = f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#panel {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; }}
QLabel#title {{ font-size: 15pt; font-weight: 600; }}
QLabel#subtitle {{ color: {MUTED}; }}
QLabel#section {{ font-weight: 600; color: {TEXT}; margin-top: 6px; }}
QLabel#hint {{ color: {MUTED}; font-size: 9pt; }}
QLabel[status="ok"] {{ color: {OK}; font-weight: 600; }}
QLabel[status="warn"] {{ color: {WARN}; font-weight: 600; }}
QLabel[status="error"] {{ color: {ERROR}; font-weight: 600; }}
QPushButton {{ background: {FIELD}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: #0b1a18; font-weight: 600; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: {BORDER}; color: {MUTED}; }}
QPushButton#link {{ background: transparent; border: none; color: {ACCENT}; padding: 2px 0; text-align: left; }}
QPushButton#link:hover {{ color: {ACCENT_HOVER}; text-decoration: underline; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTableWidget {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 6px; padding: 4px;
    selection-background-color: {ACCENT}; selection-color: #0b1a18; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {FIELD}; border: 1px solid {BORDER}; }}
QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled, QCheckBox:disabled, QLabel:disabled {{ color: {MUTED}; }}
QListWidget::item {{ padding: 5px; }}
QListWidget::item:selected {{ background: #23443f; color: {TEXT}; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER}; padding: 6px; }}
QTableWidget {{ gridline-color: {BORDER}; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 6px; top: -1px; background: {PANEL}; }}
QTabBar::tab {{ background: {BG}; border: 1px solid {BORDER}; padding: 7px 16px; margin-right: 2px;
    border-top-left-radius: 6px; border-top-right-radius: 6px; color: {MUTED}; }}
QTabBar::tab:selected {{ background: {PANEL}; color: {TEXT}; border-bottom-color: {PANEL}; }}
QCheckBox::indicator, QListWidget::indicator {{ width: 16px; height: 16px; }}
QCheckBox::indicator {{ background: {FIELD}; border: 2px solid {MUTED}; border-radius: 4px; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox::indicator:disabled {{ border-color: {BORDER}; }}
QCheckBox::indicator:checked:disabled {{ background: {BORDER}; }}
QScrollArea {{ border: none; background: {PANEL}; }}
QWidget#scrollInner {{ background: {PANEL}; }}
QScrollBar:vertical {{ background: {PANEL}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QMessageBox {{ background: {PANEL}; }}
"""
