"""Reusable widgets.

ParamForm      input form bound to the AssumptionStore: text colour = provenance
               (black user, blue AI, grey italic placeholder), unit-aware display, optional
               "AI suggest" button, every field is a navigation anchor "<group>.<name>".
StoreTable     grid of store-bound values (as-built grain measurements).
FigurePanel    tabbed matplotlib figures with zoom/pan/save toolbar.
KeyValueTable  result table with Imperial display conversion.
"""
from __future__ import annotations

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ..core.assumptions import SOURCE_COLORS
from ..core.units import units


def fmt(v) -> str:
    if isinstance(v, (float, np.floating)):
        v = float(v)
        if not np.isfinite(v):
            return "-"
        return f"{v:.5g}" if abs(v) < 1e5 else f"{v:.4e}"
    return str(v)


def label(text, obj_name=None, wrap=True):
    lab = QLabel(text)
    lab.setWordWrap(wrap)
    if obj_name:
        lab.setObjectName(obj_name)
    return lab


def flash(widget, times=6):
    """Highlight a widget (used by 'Take me there')."""
    base = widget.styleSheet()
    state = {"n": 0}

    def tick():
        state["n"] += 1
        widget.setStyleSheet(base + ("; background: #ffe27a; border: 2px solid #e0a800;" if state["n"] % 2 else ""))
        if state["n"] < times:
            QTimer.singleShot(250, tick)
        else:
            widget.setStyleSheet(base)
    tick()
    widget.setFocus()


def style_for(source):
    """Input values: normal text; only unconfirmed placeholders are grey italic."""
    return "color: #8a8f98; font-style: italic;" if source == "default" else ""


class FigurePanel(QTabWidget):
    def current_figures(self):
        return list(getattr(self, "_figs", []))

    def set_figures(self, figures, names=None):
        self._figs = list(figures)
        self.clear()
        for i, fig in enumerate(figures):
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(2, 2, 2, 2)
            canvas = FigureCanvasQTAgg(fig)
            lay.addWidget(NavigationToolbar2QT(canvas, w))
            lay.addWidget(canvas)
            self.addTab(w, (names[i] if names else f"View {i + 1}").replace("&", "and"))


class KeyValueTable(QTableWidget):
    def __init__(self, headers=("Quantity", "Value")):
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(list(headers))
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.horizontalHeader().setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeToContents)
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QTableWidget.NoEditTriggers)

    def set_dict(self, d: dict, colors: dict | None = None):
        self.setRowCount(0)
        for k, v in d.items():
            lab, val = units.convert_labelled(str(k).replace("_", " "), v)
            r = self.rowCount()
            self.insertRow(r)
            self.setItem(r, 0, QTableWidgetItem(lab))
            it = QTableWidgetItem(fmt(val))
            if colors and k in colors:
                it.setForeground(QColor(colors[k]))
            self.setItem(r, 1, it)


class ParamForm(QGroupBox):
    """Form bound to session.assumptions[group.*]. Call set_group() to rebind (e.g. per flight)."""
    changed = Signal()
    ai_requested = Signal(str, list)        # group, spec

    def __init__(self, title, group, spec, store_getter, ai_button=True):
        super().__init__(title)
        self.group, self.spec, self.store_getter = group, spec, store_getter
        self.fields = {}
        outer = QVBoxLayout(self)
        form = QFormLayout()
        outer.addLayout(form)
        self.labels = {}
        for name, lab, default, unit in spec:
            if name == "operating_point":
                w = QComboBox()
                w.addItems(["peak", "average"])
                w.currentTextChanged.connect(lambda _t, n=name: self._edited(n))
            else:
                w = QLineEdit()
                w.editingFinished.connect(lambda n=name: self._edited(n))
                w.textEdited.connect(lambda _t, ww=w: ww.setStyleSheet(style_for("user")))
            self.fields[name] = w
            ql = QLabel()
            self.labels[name] = (ql, lab, unit)
            form.addRow(ql, w)
        if ai_button:
            row = QHBoxLayout()
            row.addStretch()
            b = QPushButton("AI suggest...")
            b.setToolTip("Ask the AI to propose values; you review before anything changes")
            b.clicked.connect(lambda: self.ai_requested.emit(self.group, self.spec))
            row.addWidget(b)
            outer.addLayout(row)
        self.reload()

    @property
    def store(self):
        return self.store_getter()

    def set_group(self, group):
        self.group = group
        self.reload()

    def reload(self):
        store = self.store
        store.declare(self.group, self.spec)
        for name, lab, default, unit in self.spec:
            ql, _, _ = self.labels[name]
            ql.setText(lab + (f"  [{units.label(unit)}]" if unit else ""))
            a = store.items[f"{self.group}.{name}"]
            w = self.fields[name]
            w.blockSignals(True)
            if isinstance(w, QComboBox):
                w.setCurrentText(str(a.value))
            else:
                val, _u = units.to_display(a.value, unit) if isinstance(a.value, (int, float)) else (a.value, unit)
                w.setText(fmt(val))
            w.blockSignals(False)
            w.setStyleSheet(style_for(a.source))
            tip = f"Source: {a.source}" + (f"\n{a.rationale}" if a.rationale else "")
            w.setToolTip(tip)
            ql.setToolTip(tip)

    def _edited(self, name):
        spec = {s[0]: s for s in self.spec}[name]
        _, lab, default, unit = spec
        w = self.fields[name]
        text = w.currentText() if isinstance(w, QComboBox) else w.text().strip()
        key = f"{self.group}.{name}"
        old = self.store.items[key].value
        try:
            if isinstance(default, str):
                value = text
            else:
                value = units.from_display(float(text), unit)
                if isinstance(default, int) and not isinstance(default, bool):
                    value = int(round(value))
        except ValueError:
            self.reload()
            return
        if value != old and not (isinstance(old, float) and isinstance(value, float) and abs(value - old) <= 1e-12 * max(1, abs(old))):
            self.store.set(key, value, "user")
            self.changed.emit()
        self.reload()

    def values(self) -> dict:
        return {name: self.store.items[f"{self.group}.{name}"].value for name, *_ in self.spec}

    def anchors(self) -> dict:
        return {f"{self.group}.{name}": (self.fields[name], lab) for name, lab, _d, _u in self.spec}


class StoreTable(QTableWidget):
    """Rows x columns of store keys, e.g. as-built grain measurements: key = f"{prefix}{row+1}.{field}".
    Cells whose key does not exist (e.g. no core on an end burner) are shown as n/a and read-only."""

    def __init__(self, prefix, columns, store_getter):
        super().__init__(0, len(columns))
        self.prefix, self.columns, self.store_getter = prefix, columns, store_getter
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.itemChanged.connect(self._changed)
        self._loading = False

    def reload(self, n_rows):
        self._loading = True
        store = self.store_getter()
        self.setColumnCount(len(self.columns))
        self.setHorizontalHeaderLabels([f"{lab} [{units.label(u)}]" for _f, lab, u in self.columns])
        self.setRowCount(n_rows)
        self.setVerticalHeaderLabels([f"G{i + 1}" for i in range(n_rows)])
        for r in range(n_rows):
            for c, (f, _lab, u) in enumerate(self.columns):
                a = store.items.get(f"{self.prefix}{r + 1}.{f}")
                val = "n/a" if a is None else fmt(units.to_display(a.value, u)[0])
                it = QTableWidgetItem(val)
                if a is None:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                if a is not None:
                    if a.source == "default":
                        it.setForeground(QColor(SOURCE_COLORS["default"]))
                    f_ = it.font()
                    f_.setItalic(a.source == "default")
                    it.setFont(f_)
                    it.setToolTip(f"Source: {a.source}\n{a.rationale}")
                self.setItem(r, c, it)
        self._loading = False

    def _changed(self, item):
        if self._loading:
            return
        f, _lab, u = self.columns[item.column()]
        key = f"{self.prefix}{item.row() + 1}.{f}"
        try:
            v = units.from_display(float(item.text()), u)
        except ValueError:
            self.reload(self.rowCount())
            return
        self.store_getter().set(key, v, "user")
        self.reload(self.rowCount())
