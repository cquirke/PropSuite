"""Light and dark themes for Qt widgets and matplotlib figures."""
import matplotlib as mpl

ACCENT = "#1f5fa8"

_BASE = """
QMainWindow, QWidget {{ background: {bg}; color: {fg}; font-family: 'Segoe UI'; font-size: 10pt; }}
QListWidget#nav {{ background: {nav}; color: #d7e0ea; border: none; font-size: 10.5pt; padding-top: 6px; }}
QListWidget#nav::item {{ padding: 7px 12px; }}
QListWidget#nav::item:selected {{ background: {accent}; color: white; }}
QListWidget#nav::item:disabled {{ color: #7f93a8; font-size: 8.5pt; font-weight: bold; padding-top: 12px; }}
QGroupBox {{ background: {panel}; border: 1px solid {border}; border-radius: 6px; margin-top: 14px; padding: 8px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {title}; }}
QPushButton {{ background: {panel}; color: {fg}; border: 1px solid {btnborder}; border-radius: 4px; padding: 5px 12px; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton#primary {{ background: {accent}; color: white; border: none; font-weight: 600; }}
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox {{ background: {input}; color: {fg}; border: 1px solid {btnborder}; border-radius: 3px; padding: 3px; }}
QComboBox QAbstractItemView {{ background: {input}; color: {fg}; selection-background-color: {accent}; }}
QTableWidget, QListWidget, QTextBrowser, QTextEdit {{ background: {panel}; color: {fg}; gridline-color: {grid}; border: 1px solid {border}; }}
QHeaderView::section {{ background: {header}; color: {fg}; border: none; padding: 4px; font-weight: 600; }}
QTableCornerButton::section {{ background: {header}; border: none; }}
QTabWidget::pane {{ border: 1px solid {border}; background: {panel}; }}
QTabBar::tab {{ padding: 6px 14px; background: {header}; color: {fg}; }}
QTabBar::tab:selected {{ background: {panel}; color: {title}; font-weight: 600; }}
QLabel#title {{ font-size: 17pt; font-weight: 700; color: {title}; }}
QLabel#subtitle {{ color: {muted}; }}
QLabel#card {{ background: {panel}; border: 1px solid {border}; border-radius: 6px; padding: 10px; }}
QStatusBar {{ background: {header}; color: {fg}; }}
QWidget#navbox {{ background: {nav}; }}
QPushButton#navtoggle {{ background: {nav}; color: #9fb3c8; border: none; text-align: left; padding: 8px 12px; }}
QPushButton#navtoggle:hover {{ color: white; }}
QMenuBar {{ background: {panel}; color: {fg}; border-bottom: 1px solid {border}; }}
QMenuBar::item {{ padding: 5px 12px; background: transparent; }}
QMenuBar::item:selected {{ background: {header}; }}
QMenu {{ background: {panel}; color: {fg}; border: 1px solid {border}; }}
QMenu::item:selected {{ background: {accent}; color: white; }}
QDockWidget {{ color: white; }}
QDockWidget::title {{ background: {accent}; color: white; padding: 5px; }}
QScrollArea {{ border: none; }}
QToolTip {{ background: {panel}; color: {fg}; border: 1px solid {border}; }}
QCheckBox, QRadioButton {{ color: {fg}; }}
QProgressDialog {{ background: {bg}; }}
"""

THEMES = {
    "light": dict(bg="#f4f6f9", fg="#1c2430", nav="#17212f", panel="#ffffff", border="#d5dce5", title="#12355b",
                  btnborder="#b9c4d2", input="#ffffff", grid="#e3e8ee", header="#e9eef4", muted="#5b6b7d", accent=ACCENT),
    "dark": dict(bg="#1b2129", fg="#e8edf3", nav="#11161d", panel="#242c36", border="#36414f", title="#8cc0ff",
                 btnborder="#46536384", input="#2c3541", grid="#36414f", header="#2c3541", muted="#9aa8b8", accent="#2f74c8"),
}


def stylesheet(theme="light"):
    return _BASE.format(**THEMES.get(theme, THEMES["light"]))


STYLESHEET = stylesheet("light")

MPL_LIGHT = {"figure.facecolor": "white", "axes.facecolor": "white", "axes.edgecolor": "black",
             "axes.labelcolor": "black", "text.color": "black", "xtick.color": "black", "ytick.color": "black",
             "grid.color": "#b0b0b0", "legend.facecolor": "white", "legend.edgecolor": "#cccccc",
             "savefig.facecolor": "white"}
MPL_DARK = {"figure.facecolor": "#242c36", "axes.facecolor": "#1e252e", "axes.edgecolor": "#9aa8b8",
            "axes.labelcolor": "#e8edf3", "text.color": "#e8edf3", "xtick.color": "#c9d3de", "ytick.color": "#c9d3de",
            "grid.color": "#4a5666", "legend.facecolor": "#2c3541", "legend.edgecolor": "#46536a",
            "savefig.facecolor": "#242c36"}


def apply_mpl_theme(theme="light"):
    mpl.rcParams.update(MPL_DARK if theme == "dark" else MPL_LIGHT)
