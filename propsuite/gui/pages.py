"""Application pages (plugins: @register("gui_page", name, title=, group=, order=, abbr=)).

Page contract
-------------
__init__(app)        app = MainWindow (app.session, app.assistant, app.status(), app.navigate())
run()                what Ctrl+R does on this page
load_session()       re-read everything from app.session (after New / Open)
anchors() -> dict    {anchor: (widget, label[, callback])} used by "Take me there"
refresh()            optional, called when the page is shown
"""
from __future__ import annotations

import math
import os

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QScrollArea, QSplitter,
                               QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

from .. import __version__
from ..core import register, registry
from ..core.assumptions import SOURCE_COLORS
from ..core.context import VEHICLE_SPEC, ModelResult
from ..core.project import bytes_to_temp, flight_file_bytes
from ..core.units import units
from ..flight import analyze, detect_importer, import_flight
from ..flight import assessment_plots as ap
from ..flight import plots as fplots
from ..flight.assessment import ASBUILT_SPEC, CRITERIA_SPEC, GRAIN_FIELDS, ab_group, assess, declare_grain_assumptions
from ..gui_figures import fault_figure, motor_figure, trajectory_figure
from ..motor import Motor, Nozzle, Propellant, PropellantTab, SimConfig, load_ric, m1845_motor, simulate_transient
from ..motor.grains import GRAIN_TYPES, Grain
from ..motor.motor import OM_CONFIG_DEFAULTS
from ..motor.ric import _scalar, save_ric
from ..motor.thermochem import FORMULATIONS, cea_available, cea_properties
from ..vehicle import rocketpy_available, simulate_1dof, simulate_rocketpy
from .chat import ChatWidget
from .notes import NotesPanel
from .paths import remember_dir, start_dir
from .widgets import FigurePanel, KeyValueTable, ParamForm, StoreTable, flash, fmt, label

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))



def busy(fn):
    def wrapper(self, *a, **k):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return fn(self, *a, **k)
        except Exception as exc:
            if os.environ.get("PROPSUITE_RAISE"):
                raise
            QMessageBox.warning(self, "PropSuite", f"{type(exc).__name__}: {exc}")
        finally:
            QApplication.restoreOverrideCursor()
    wrapper.__name__ = fn.__name__
    return wrapper


def page_header(title, subtitle):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 6)
    lay.addWidget(label(title, "title"))
    lay.addWidget(label(subtitle, "subtitle"))
    return w


def scroll(widget, width=460):
    sa = QScrollArea()
    sa.setWidget(widget)
    sa.setWidgetResizable(True)
    sa.setMinimumWidth(width)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return sa


def assumptions_html(store, group):
    rows = []
    for a in store.in_group(group):
        sty = "color:#8a8f98;font-style:italic;" if a.source == "default" else ""
        v, u = units.to_display(a.value, a.unit) if isinstance(a.value, (int, float)) else (a.value, a.unit)
        rows.append(f"<tr><td style='{sty}'>{a.label}</td><td style='{sty}'>{fmt(v)} {units.label(u)}</td>"
                    f"<td style='{sty}'>{a.source}</td></tr>")
    return ("<b>Inputs used</b> (source column; <i style='color:#8a8f98'>grey = placeholder to confirm</i>)"
            "<table cellpadding=2>" + "".join(rows) + "</table>")


class Page(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app

    def store(self):
        return self.app.session.assumptions

    def form(self, title, group, spec, ai=True):
        f = ParamForm(title, group, spec, self.store, ai_button=ai)
        f.ai_requested.connect(self.app.ai_suggest)
        f.changed.connect(self.app.mark_dirty)
        return f

    def run(self):
        pass

    def load_session(self):
        pass

    def anchors(self):
        return {}

    def notes_panel(self, name):
        self.notes = NotesPanel(self.app, name)
        return self.notes

    def page_context(self):
        """Data the AI sees when asked to review this page."""
        from ..assistant.context import session_context
        return session_context(self.app.session)

    def page_figures(self):
        figs = getattr(self, "figs", None)
        return figs.current_figures() if figs is not None else []


# =====================================================================================================
@register("gui_page", "home", title="Home", group="Project", order=1, abbr="HOME")
class HomePage(Page):
    def __init__(self, app):
        super().__init__(app)
        lay = QVBoxLayout(self)
        lay.addWidget(page_header(f"PropSuite  -  Team Propulsion Workbench",
                                  "Predict the motor, fly it, and measure how close the flight came to the prediction."))
        banner = QLabel(f"<b>Version 0 prototype (build {__version__})</b> - rough concept for team review. Results are "
                        "not validated; grey inputs are placeholders. Feedback: GitHub issues or the Teams thread.")
        banner.setWordWrap(True)
        banner.setStyleSheet("background:#fff4d6; color:#5c4400; border:1px solid #e6c36a; border-radius:4px; padding:6px;")
        lay.addWidget(banner)
        row = QHBoxLayout()
        demo = QPushButton("Open demo project: M2500T + Exodus + FLIGHT02")
        demo.setObjectName("primary")
        demo.clicked.connect(self.load_demo)
        row.addWidget(demo)
        for text, page in (("Motor design", "motor"), ("Flight log", "flightlog"), ("Propulsion assessment", "assessment")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, p=page: self.app.goto(p))
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.verdict = label("", "verdict")
        lay.addWidget(self.verdict)
        self.cards = QGridLayout()
        lay.addLayout(self.cards)
        lay.addWidget(label("<b>Workflow:</b> 1 Motor design (import your openMotor .ric) - 2 Flight logs (one or more) - "
                            "3 Trajectory &amp; vehicle (import your OpenRocket .ork) - 4 Propulsion assessment (pass/fail per flight) "
                            "- 5 Models. <b>Ctrl+R</b> runs the page, <b>Ctrl+Shift+R</b> runs everything, <b>File &gt; Save</b> keeps "
                            "it all in one .psproj file. Notes: black = you, <span style='color:#1a5fd0'>blue = AI</span>; "
                            "<i style='color:#8a8f98'>grey italic inputs are placeholders to confirm</i>."))
        lay.addStretch()
        self.refresh()

    def card(self, r, c, title, body):
        self.cards.addWidget(label(f"<b>{title}</b><br>{body}", "card"), r, c)

    def refresh(self):
        while self.cards.count():
            w = self.cards.takeAt(0).widget()
            w.setParent(None)
            w.deleteLater()
        s = self.app.session
        a = s.assessment
        if a is not None:
            col = {"PASS": "#2e8b57", "FAIL": "#c0392b"}.get(a.verdict, "#b07d12")
            self.verdict.setText(f"<span style='font-size:20pt;font-weight:700;color:{col}'>{s.flight_record().label}: {a.verdict}</span>"
                                 + ("  <i style='color:#8a8f98'>(provisional - placeholders remain)</i>"
                                    if any("placeholder" in n for n in a.notes) else ""))
        else:
            self.verdict.setText("")
        self.card(0, 0, "Project", os.path.basename(s.path) if s.path else "unsaved project")
        self.card(0, 1, "Motor", f"{s.motor.name}: {s.sim.designation}, {s.sim.impulse:.0f} N s, Isp {s.sim.isp:.1f} s"
                  if s.sim is not None else "not simulated")
        fl = "<br>".join(f"{r.label}: " + (r.assessment.verdict if r.assessment else ("analysed" if r.analysis else "not analysed"))
                         for r in s.flights) or "no flight logs"
        self.card(0, 2, f"Flights ({len(s.flights)})", fl)
        c = s.assumptions.counts()
        n_ai = sum(1 for n in s.notes if n["source"] == "ai")
        self.card(1, 0, "Inputs and notes", f"{c.get('user', 0)} user / {c.get('ai', 0)} AI-proposed inputs, "
                  f"<i style='color:#8a8f98'>{c.get('default', 0)} placeholders</i><br>{len(s.notes) - n_ai} team notes, "
                  f"<span style='color:#1a5fd0'>{n_ai} AI notes</span>")
        n_models = len([k for k in s.model_results if not k.startswith('_')])
        self.card(1, 1, "Models and vehicle", f"{n_models} of {len(registry.entries('model'))} models run; {len(s.fault_cases)} fault case(s)"
                  + (f"<br>OpenRocket: {s.ork_name} / {s.ork_sim.strip()}" if s.ork is not None else ""))
        self.card(1, 2, "AI assistant", self.app.assistant.status())

    @busy
    def load_demo(self, *_):
        self.app.load_demo()


# =====================================================================================================
PROP_SPEC = [("name", "Propellant name", "propellant", ""), ("density", "Density", 1700.0, "kg/m^3")]
NOZ_SPEC = [("throat", "Throat diameter", 20.0, "mm"), ("exit", "Exit diameter", 40.0, "mm"),
            ("efficiency", "Nozzle efficiency", 0.95, ""), ("div_angle", "Divergence half-angle", 15.0, "deg"),
            ("conv_angle", "Convergence half-angle", 45.0, "deg"), ("throat_length", "Throat length", 0.0, "mm"),
            ("slag_coeff", "Slag buildup coefficient", 0.0, "(m Pa)/s"), ("erosion_coeff", "Throat erosion coefficient", 0.0, "m/(s Pa)")]
SIM_SPEC = [("timestep", "Time step", 0.03, "s"), ("amb_Pa", "Ambient pressure", 101325.0, "Pa"),
            ("max_pressure_MPa", "Max allowed pressure", 10.3425, "MPa"), ("max_mass_flux", "Max allowed mass flux", 1406.47, "kg/(m^2 s)"),
            ("max_mach", "Max allowed core Mach number", 0.7, ""), ("min_port_throat", "Min allowed port/throat ratio", 2.0, ""),
            ("flow_sep_warn", "Flow separation warning threshold", 0.05, ""), ("sep_ratio", "Separation pressure ratio", 0.4, ""),
            ("burnout_web_mm", "Web burnout threshold", 0.0254, "mm"), ("burnout_thrust_pct", "Thrust burnout threshold", 0.1, "%"),
            ("map_dim", "Grain map dimension (FMM grains)", 750, ""),
            ("igniter_MPa", "Igniter pressure (native / transient solvers)", 1.5, "MPa"),
            ("eta_cstar", "Transient model c* efficiency", 1.0, "")]
CORE_KEYS = ("coreDiameter",)
SHOWN_KEYS = {"diameter", "length", "inhibitedEnds", "coreDiameter"}


def motor_to_store(store, m: Motor, source="user", rationale="", overrides=None):
    c = m.config
    ex = {**OM_CONFIG_DEFAULTS, **c.extra}
    vals = {"motor.propellant.name": m.propellant.name, "motor.propellant.density": m.propellant.density,
            "motor.nozzle.throat": m.nozzle.throat * 1000, "motor.nozzle.exit": m.nozzle.exit * 1000,
            "motor.nozzle.efficiency": m.nozzle.efficiency, "motor.nozzle.div_angle": m.nozzle.div_angle,
            "motor.nozzle.conv_angle": m.nozzle.conv_angle, "motor.nozzle.throat_length": m.nozzle.throat_length * 1000,
            "motor.nozzle.slag_coeff": m.nozzle.slag_coeff, "motor.nozzle.erosion_coeff": m.nozzle.erosion_coeff,
            "motor.sim.timestep": c.timestep, "motor.sim.amb_Pa": c.amb_pressure, "motor.sim.max_pressure_MPa": c.max_pressure / 1e6,
            "motor.sim.max_mass_flux": c.max_mass_flux, "motor.sim.max_mach": ex["maxMachNumber"],
            "motor.sim.min_port_throat": c.min_port_throat, "motor.sim.flow_sep_warn": ex["flowSeparationWarnPercent"],
            "motor.sim.sep_ratio": ex["sepPressureRatio"], "motor.sim.burnout_web_mm": c.burnout_web_thres * 1000,
            "motor.sim.burnout_thrust_pct": c.burnout_thrust_thres, "motor.sim.map_dim": int(ex["mapDim"]),
            "motor.sim.igniter_MPa": c.igniter_pressure / 1e6}
    for k, v in vals.items():
        src_, why = (overrides or {}).get(k, (source, rationale))
        store.set(k, round(v, 9) if isinstance(v, float) else v, src_, why)


@register("gui_page", "motor", title="Motor design & simulation", group="Propulsion", order=10, abbr="MOT")
class MotorPage(Page):
    TAB_COLS = ["Pmin MPa", "Pmax MPa", "a m/s/MPa^n", "n", "k", "T K", "M g/mol"]
    GRAIN_COLS = ["Type", "OD mm", "Len mm", "Core mm", "Inhibited", "Other (SI)"]

    def __init__(self, app):
        super().__init__(app)
        outer = QHBoxLayout(self)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(page_header("Motor design", "openMotor 0.6.2 engine: every grain type, tabular propellants, full .ric"))
        b = QHBoxLayout()
        for text, fn in (("Import .ric...", self.load_ric_dialog), ("Export .ric...", self.export_ric_dialog),
                         ("M1845 example", self.load_example)):
            btn = QPushButton(text)
            btn.clicked.connect(fn)
            b.addWidget(btn)
        ll.addLayout(b)
        self.prop = self.form("Propellant", "motor.propellant", PROP_SPEC)
        ll.addWidget(self.prop)
        tbox = QGroupBox("Propellant pressure tabs (combustion properties by pressure range)")
        tl = QVBoxLayout(tbox)
        self.tabs = QTableWidget(0, len(self.TAB_COLS))
        self.tabs.setHorizontalHeaderLabels(self.TAB_COLS)
        self.tabs.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tabs.horizontalHeader().setStretchLastSection(True)
        self.tabs.setMinimumHeight(90)
        tl.addWidget(self.tabs)
        tb = QHBoxLayout()
        for text, fn in (("+ tab", lambda: self.add_tab(PropellantTab(1e-5, 0.4, 1.2, 3000, 25, 0, 7e7))),
                         ("- tab", lambda: self.tabs.removeRow(self.tabs.rowCount() - 1))):
            bb = QPushButton(text)
            bb.clicked.connect(fn)
            tb.addWidget(bb)
        self.cea_combo = QComboBox()
        self.cea_combo.addItems(list(FORMULATIONS))
        cea_btn = QPushButton("CEA: fill k, T, M")
        cea_btn.clicked.connect(self.fill_cea)
        cea_btn.setEnabled(cea_available())
        tb.addWidget(self.cea_combo, 1)
        tb.addWidget(cea_btn)
        tl.addLayout(tb)
        ll.addWidget(tbox)
        gbox = QGroupBox("Grains (forward to aft)")
        gl = QVBoxLayout(gbox)
        self.grains = QTableWidget(0, len(self.GRAIN_COLS))
        self.grains.setHorizontalHeaderLabels(self.GRAIN_COLS)
        self.grains.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.grains.horizontalHeader().setStretchLastSection(True)
        self.grains.setMinimumHeight(130)
        gl.addWidget(self.grains)
        gb = QHBoxLayout()
        add = QPushButton("+ grain")
        add.clicked.connect(lambda: self.add_grain(Grain("BATES", {"diameter": 0.085, "length": 0.15, "coreDiameter": 0.03})))
        rem = QPushButton("- grain")
        rem.clicked.connect(lambda: self.grains.removeRow(self.grains.rowCount() - 1))
        gb.addWidget(add)
        gb.addWidget(rem)
        gl.addLayout(gb)
        ll.addWidget(gbox)
        self.noz = self.form("Nozzle", "motor.nozzle", NOZ_SPEC)
        ll.addWidget(self.noz)
        self.cfg = self.form("Simulation and limits (openMotor config)", "motor.sim", SIM_SPEC, ai=False)
        ll.addWidget(self.cfg)
        run = QPushButton("Run (openMotor engine + transient)   Ctrl+R")
        run.setObjectName("primary")
        run.clicked.connect(self.run)
        ll.addWidget(run)
        ll.addWidget(self.notes_panel("motor"))
        ll.addStretch()
        right = QWidget()
        rl = QVBoxLayout(right)
        self.figs = FigurePanel()
        rl.addWidget(self.figs, 3)
        bottom = QHBoxLayout()
        self.table = KeyValueTable()
        self.alerts = QTextBrowser()
        bottom.addWidget(self.table, 2)
        bottom.addWidget(self.alerts, 1)
        rl.addLayout(bottom, 1)
        split = QSplitter()
        split.addWidget(scroll(left, 520))
        split.addWidget(right)
        split.setSizes([540, 1060])
        outer.addWidget(split)

    def anchors(self):
        d = {}
        for f in (self.prop, self.noz, self.cfg):
            d.update(f.anchors())
        for col, (key, lab) in enumerate((("type", "Grain type"), ("od", "Grain outer diameter"), ("length", "Grain length"),
                                          ("core", "Grain core diameter"), ("inhibited", "Inhibited grain ends"),
                                          ("other", "Other grain properties"))):
            d[f"motor.grains.{key}"] = (self.grains, lab, lambda c=col: self.grains.selectColumn(c))
        d["motor.propellant.tabs"] = (self.tabs, "Propellant burn-rate and combustion tabs (a, n, k, T, M)")
        return d

    # ---- tables ----------------------------------------------------------------------------
    def add_tab(self, t):
        r = self.tabs.rowCount()
        self.tabs.insertRow(r)
        vals = [t.min_pressure / 1e6, t.max_pressure / 1e6, t.a * 1e6 ** t.n, t.n, t.k, t.t, t.m]
        for c, v in enumerate(vals):
            self.tabs.setItem(r, c, QTableWidgetItem(fmt(v)))

    def read_tabs(self):
        tabs = []
        for r in range(self.tabs.rowCount()):
            v = [float(self.tabs.item(r, c).text()) for c in range(7)]
            tabs.append(PropellantTab(a=v[2] / 1e6 ** v[3], n=v[3], k=v[4], t=v[5], m=v[6], min_pressure=v[0] * 1e6,
                                      max_pressure=v[1] * 1e6))
        return tabs

    def add_grain(self, g: Grain):
        r = self.grains.rowCount()
        self.grains.insertRow(r)
        tc = QComboBox()
        tc.addItems(GRAIN_TYPES)
        tc.setCurrentText(g.type)
        self.grains.setCellWidget(r, 0, tc)
        props = g.properties
        self.grains.setItem(r, 1, QTableWidgetItem(fmt(props["diameter"] * 1000)))
        self.grains.setItem(r, 2, QTableWidgetItem(fmt(props["length"] * 1000)))
        core = props.get("coreDiameter")
        self.grains.setItem(r, 3, QTableWidgetItem(fmt(core * 1000) if core is not None else "n/a"))
        ic = QComboBox()
        ic.addItems(["Neither", "Top", "Bottom", "Both"])
        ic.setCurrentText(props.get("inhibitedEnds", "Both"))
        self.grains.setCellWidget(r, 4, ic)
        other = "; ".join(f"{k}={v}" for k, v in props.items() if k not in SHOWN_KEYS)
        self.grains.setItem(r, 5, QTableWidgetItem(other))

    def read_grains(self):
        grains = []
        for r in range(self.grains.rowCount()):
            gtype = self.grains.cellWidget(r, 0).currentText()
            props = {"diameter": float(self.grains.item(r, 1).text()) / 1000,
                     "length": float(self.grains.item(r, 2).text()) / 1000,
                     "inhibitedEnds": self.grains.cellWidget(r, 4).currentText()}
            core = self.grains.item(r, 3).text().strip()
            if core and core != "n/a":
                props["coreDiameter"] = float(core) / 1000
            for part in (self.grains.item(r, 5).text() if self.grains.item(r, 5) else "").split(";"):
                if "=" in part:
                    k, v = (x.strip() for x in part.split("=", 1))
                    props[k] = _scalar(v)
            grains.append(Grain(gtype, props))
        return grains

    # ---- load / build ------------------------------------------------------------------------
    def load_motor(self, m, source="user", rationale="", overrides=None):
        motor_to_store(self.store(), m, source, rationale, overrides)
        self.app.session.motor = m
        self.app.session.sim = None
        self.set_tables(m)
        self.load_session()

    def set_tables(self, m):
        self.tabs.setRowCount(0)
        for t in m.propellant.tabs:
            self.add_tab(t)
        self.grains.setRowCount(0)
        for g in m.grains:
            self.add_grain(g)

    def load_session(self):
        for f in (self.prop, self.noz, self.cfg):
            f.reload()
        s = self.app.session
        if s.motor is not None and (self.grains.rowCount() != len(s.motor.grains) or self.tabs.rowCount() == 0):
            self.set_tables(s.motor)
        self.notes.reload()
        if s.sim is not None:
            self.show_results()
        else:
            self.figs.clear()

    def build_motor(self) -> Motor:
        g = self.store().group
        p, n, c = g("motor.propellant"), g("motor.nozzle"), g("motor.sim")
        prop = Propellant(p["name"], p["density"], self.read_tabs())
        nozzle = Nozzle(throat=n["throat"] / 1000, exit=n["exit"] / 1000, efficiency=n["efficiency"],
                        div_angle=n["div_angle"], conv_angle=n["conv_angle"], throat_length=n["throat_length"] / 1000,
                        slag_coeff=n["slag_coeff"], erosion_coeff=n["erosion_coeff"])
        extra = {"maxMachNumber": c["max_mach"], "flowSeparationWarnPercent": c["flow_sep_warn"],
                 "sepPressureRatio": c["sep_ratio"], "mapDim": int(c["map_dim"])}
        cfg = SimConfig(timestep=c["timestep"], amb_pressure=c["amb_Pa"], igniter_pressure=c["igniter_MPa"] * 1e6,
                        burnout_web_thres=c["burnout_web_mm"] / 1000, burnout_thrust_thres=c["burnout_thrust_pct"],
                        max_pressure=c["max_pressure_MPa"] * 1e6, max_mass_flux=c["max_mass_flux"],
                        min_port_throat=c["min_port_throat"], extra=extra)
        name = self.app.session.motor.name if self.app.session.motor is not None else "motor"
        return Motor(prop, self.read_grains(), nozzle, cfg, name=name)

    @busy
    def fill_cea(self, *_):
        pc = float(np.mean(self.app.session.sim.pressure)) / 1e6 if self.app.session.sim is not None else 5.0
        c = cea_properties(self.cea_combo.currentText(), pc)
        for r in range(self.tabs.rowCount()):
            for col, v in ((4, c["k"]), (5, c["T_K"]), (6, c["M_g_mol"])):
                self.tabs.setItem(r, col, QTableWidgetItem(fmt(v)))
        self.app.status(f"CEA ({self.cea_combo.currentText()}, {pc:.2f} MPa): T = {c['T_K']:.0f} K, M = {c['M_g_mol']:.2f}, "
                        f"k = {c['k']:.3f}, c* = {c['cstar_m_s']:.0f} m/s")

    @busy
    def load_ric_dialog(self, *_):
        path, _ = QFileDialog.getOpenFileName(self, "openMotor file", start_dir(), "openMotor (*.ric)")
        if path:
            remember_dir(path)
            self.load_ric(path)

    @busy
    def export_ric_dialog(self, *_):
        path, _ = QFileDialog.getSaveFileName(self, "Export openMotor file", os.path.join(ROOT, "exports", f"{self.build_motor().name}.ric"),
                                              "openMotor (*.ric)")
        if path:
            save_ric(self.build_motor(), path)
            self.app.status(f"Saved {path} (open it in openMotor 0.6)")

    def load_ric(self, path):
        self.load_motor(load_ric(path), "user", f"from {os.path.basename(path)}")
        self.run()

    def load_example(self, *_):
        self.app.load_m1845(self)
        self.run()

    @busy
    def run(self, *_):
        s = self.app.session
        s.motor = self.build_motor()
        s.sim = s.motor.simulate()
        try:
            s.sim_transient = simulate_transient(self.build_motor(), eta_cstar=self.store().get("motor.sim.eta_cstar", 1.0))
        except Exception as exc:
            s.sim_transient = None
            self.app.status(f"Transient model skipped: {exc}")
        self.app.mark_dirty()
        self.show_results()

    def show_results(self):
        s = self.app.session
        self.figs.set_figures([motor_figure(s)], ["Performance"])
        summ = s.sim.summary()
        if s.sim_transient is not None:
            summ["transient impulse (N s)"] = s.sim_transient.impulse
            summ["transient burn time (s)"] = s.sim_transient.burn_time
        self.table.set_dict(summ)
        self.alerts.setHtml(f"<b>Alerts ({s.sim.label})</b><br>" + ("<br>".join(s.sim.alerts) or "none"))
        self.app.status(f"Simulated {s.motor.name}: {s.sim.designation}, {s.sim.impulse:.0f} N s")

    def page_context(self):
        s = self.app.session
        return {"motor": s.motor.name if s.motor else None, "summary": s.sim.summary() if s.sim else None,
                "alerts": s.sim.alerts if s.sim else None, "grains": [g.to_dict() for g in s.motor.grains] if s.motor else None,
                "transient": s.sim_transient.summary() if s.sim_transient else None}


# =====================================================================================================
@register("gui_page", "faults", title="Fault what-if", group="Propulsion", order=20, abbr="FLT")
class FaultPage(Page):
    def __init__(self, app):
        super().__init__(app)
        lay = QHBoxLayout(self)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(page_header("Fault what-if", "Inject a physical anomaly, re-simulate and compare signatures"))
        self.combo = QComboBox()
        self.entries = registry.entries("fault")
        self.combo.addItems([e.meta.get("title", e.name) for e in self.entries])
        self.combo.currentIndexChanged.connect(self.build_form)
        ll.addWidget(self.combo)
        self.form_holder = QVBoxLayout()
        ll.addLayout(self.form_holder)
        run = QPushButton("Run fault case   Ctrl+R")
        run.setObjectName("primary")
        run.clicked.connect(self.run)
        ll.addWidget(run)
        self.table = KeyValueTable(("Quantity", "Nominal -> fault"))
        ll.addWidget(self.table)
        ll.addWidget(label("Compare the fault signature (burn time, thrust shape, pressure) with the Propulsion assessment "
                           "page to rank likely causes of a deviation."))
        ll.addWidget(self.notes_panel("faults"))
        ll.addStretch()
        self.figs = FigurePanel()
        split = QSplitter()
        split.addWidget(scroll(left, 420))
        split.addWidget(self.figs)
        split.setSizes([420, 1100])
        lay.addWidget(split)
        self.pform = None
        self.build_form(0)

    def build_form(self, i):
        if self.pform is not None:
            self.pform.setParent(None)
        e = self.entries[i]
        self.pform = self.form("Parameters", f"fault.{e.name}", e.meta.get("params", []))
        self.form_holder.addWidget(self.pform)

    def load_session(self):
        self.build_form(self.combo.currentIndex())
        self.figs.clear()
        self.table.setRowCount(0)
        self.notes.reload()

    def run_case(self, entry, params):
        s = self.app.session
        faulty = entry.obj(s.motor, **params).simulate()
        name = entry.meta.get("title", entry.name)
        s.model_results.setdefault("_faults", {})[name] = (None, faulty, params)
        s.fault_cases = [c for c in s.fault_cases if c["name"] != entry.name] + [{"name": entry.name, "params": params}]
        return name, faulty

    @busy
    def run(self, *_):
        s = self.app.session
        if s.sim is None:
            raise RuntimeError("Simulate a motor first (Motor design page).")
        e = self.entries[self.combo.currentIndex()]
        name, faulty = self.run_case(e, self.pform.values())
        traj_n, traj_f = simulate_1dof(s.sim, s.rocket), simulate_1dof(faulty, s.rocket)
        self.figs.set_figures([fault_figure(s.sim, faulty, name)], ["Nominal vs fault"])
        self.table.set_dict({
            "Total impulse (N s)": f"{s.sim.impulse:.0f} -> {faulty.impulse:.0f}",
            "Burn time (s)": f"{s.sim.burn_time:.2f} -> {faulty.burn_time:.2f}",
            "Peak Pc (MPa)": f"{s.sim.pressure.max() / 1e6:.2f} -> {faulty.pressure.max() / 1e6:.2f}",
            "Peak thrust (N)": f"{s.sim.force.max():.0f} -> {faulty.force.max():.0f}",
            "Predicted apogee, 1-DOF (m)": f"{traj_n.apogee:.0f} -> {traj_f.apogee:.0f}",
            "Alerts": "; ".join(faulty.alerts) or "none"})
        self.app.mark_dirty()

    def anchors(self):
        return {"faults": (self.combo, "Fault what-if selector")}


# =====================================================================================================
FLIGHTLOG_SPEC = [("sample_rate_hz", "Sample rate when the log has no time column", 4.0, "Hz")]


@register("gui_page", "flightlog", title="Flight logs & data quality", group="Flight", order=30, abbr="LOG")
class FlightLogPage(Page):
    def __init__(self, app):
        super().__init__(app)
        lay = QHBoxLayout(self)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(page_header("Flight logs", "Several flights per project; each keeps its own file, importer and analysis"))
        box = QGroupBox("Flights in this project")
        bl = QVBoxLayout(box)
        self.list = QListWidget()
        self.list.setMinimumHeight(110)
        self.list.currentRowChanged.connect(self.select)
        bl.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in (("Add log...", self.add_dialog), ("Remove", self.remove), ("Analyse all", self.run_all_flights)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        bl.addLayout(row)
        ll.addWidget(box)
        f = QGroupBox("Selected flight")
        fl = QFormLayout(f)
        self.label_edit = QLineEdit()
        self.label_edit.editingFinished.connect(self.rename)
        fl.addRow("Label", self.label_edit)
        self.importer = QComboBox()
        self.imp_entries = registry.entries("importer")
        self.importer.addItems(["auto-detect"] + [e.meta.get("title", e.name) for e in self.imp_entries])
        fl.addRow("Importer", self.importer)
        ll.addWidget(f)
        self.opts = self.form("Import assumptions", "flightlog.none", FLIGHTLOG_SPEC)
        ll.addWidget(self.opts)
        go = QPushButton("Analyse selected flight   Ctrl+R")
        go.setObjectName("primary")
        go.clicked.connect(self.run)
        ll.addWidget(go)
        ll.addWidget(label("Next: <b>Propulsion assessment</b> compares each flight with the predicted motor."))
        ll.addWidget(self.notes_panel("flightlog"))
        ll.addStretch()
        right = QSplitter(Qt.Vertical)
        self.figs = FigurePanel()
        right.addWidget(self.figs)
        bottom = QWidget()
        bl2 = QHBoxLayout(bottom)
        bl2.setContentsMargins(0, 0, 0, 0)
        self.table = KeyValueTable()
        self.events = KeyValueTable(("Event", "Time (s)"))
        self.warn = QTextBrowser()
        bl2.addWidget(self.table, 3)
        bl2.addWidget(self.events, 2)
        bl2.addWidget(self.warn, 3)
        right.addWidget(bottom)
        right.setSizes([640, 260])
        split = QSplitter()
        split.addWidget(scroll(left, 440))
        split.addWidget(right)
        split.setSizes([450, 1100])
        lay.addWidget(split)

    def anchors(self):
        d = self.opts.anchors()
        d["flightlog.list"] = (self.list, "Flight logs in the project")
        d["flightlog.importer"] = (self.importer, "Flight log importer")
        return d

    def refresh_list(self):
        s = self.app.session
        self.list.blockSignals(True)
        self.list.clear()
        for r in s.flights:
            state = r.assessment.verdict if r.assessment else ("analysed" if r.analysis else "not analysed")
            self.list.addItem(f"{r.label}   [{state}]")
        ids = [r.id for r in s.flights]
        if s.active_flight in ids:
            self.list.setCurrentRow(ids.index(s.active_flight))
        self.list.blockSignals(False)

    def select(self, row):
        s = self.app.session
        if 0 <= row < len(s.flights):
            rec = s.flights[row]
            s.active_flight = rec.id
            self.label_edit.setText(rec.label)
            names = [e.name for e in self.imp_entries]
            self.importer.setCurrentIndex(names.index(rec.importer) + 1 if rec.importer in names else 0)
            self.opts.set_group(f"flightlog.{rec.id}")
            if rec.analysis is not None:
                self.display()
            else:
                self.figs.clear()

    def rename(self):
        rec = self.app.session.flight_record()
        if rec is not None and self.label_edit.text().strip():
            rec.label = self.label_edit.text().strip()
            self.refresh_list()
            self.app.mark_dirty()

    def add_dialog(self, *_):
        paths, _ = QFileDialog.getOpenFileNames(self, "Flight logs", start_dir(), "Logs (*.csv *.xlsx *.txt)")
        if paths:
            remember_dir(paths[0])
        for path in paths:
            self.add_path(path, run=True)

    def add_path(self, path, run=True):
        s = self.app.session
        rec = s.add_flight(os.path.basename(path), flight_file_bytes(path), source_path=path)
        s.assumptions.declare(f"flightlog.{rec.id}", FLIGHTLOG_SPEC)
        self.refresh_list()
        self.select(len(s.flights) - 1)
        if run:
            self.run()
        self.app.mark_dirty()
        return rec

    def remove(self, *_):
        s = self.app.session
        if s.active_flight:
            s.remove_flight(s.active_flight)
            self.refresh_list()
            if s.flights:
                self.select(len(s.flights) - 1)
            else:
                self.figs.clear()
            self.app.mark_dirty()

    def load_session(self):
        self.refresh_list()
        self.notes.reload()
        s = self.app.session
        if s.flights:
            ids = [r.id for r in s.flights]
            self.select(ids.index(s.active_flight) if s.active_flight in ids else 0)
        else:
            self.figs.clear()

    def analyse(self, rec):
        s = self.app.session
        path = bytes_to_temp(rec.name, rec.data)
        if not rec.importer or self.importer.currentIndex() > 0 and rec.id == s.active_flight:
            i = self.importer.currentIndex()
            rec.importer = detect_importer(path) if i == 0 else self.imp_entries[i - 1].name
        s.assumptions.declare(f"flightlog.{rec.id}", FLIGHTLOG_SPEC)
        rec.kwargs = ({"sample_rate_hz": float(s.assumptions.get(f"flightlog.{rec.id}.sample_rate_hz"))}
                      if rec.importer == "bno055_telemetry" else {})
        rec.log = import_flight(path, rec.importer, **rec.kwargs)
        rec.analysis = analyze(rec.log, s.rocket, s.sim)

    @busy
    def run(self, *_):
        rec = self.app.session.flight_record()
        if rec is None:
            raise RuntimeError("Add a flight log first (Add log... or File > Import > Flight log).")
        self.analyse(rec)
        self.app.mark_dirty()
        self.refresh_list()
        self.display()
        self.app.status(f"Analysed {rec.label} with importer '{rec.importer}'")

    @busy
    def run_all_flights(self, *_):
        for rec in self.app.session.flights:
            self.analyse(rec)
        self.refresh_list()
        self.display()

    def display(self):
        s = self.app.session
        an = s.analysis
        if an is None:
            return
        keep = ("apogee_m", "apogee_ft", "time_to_apogee_s", "max_vertical_velocity_m_s", "max_mach_vertical_est",
                "burn_time_from_log_s", "sample_rate_hz", "max_axial_accel_g_measured", "tilt_at_burnout_deg",
                "max_roll_rate_deg_s", "gps_drift_m", "ballistic_CdA_over_m_m2_kg_median")
        self.table.set_dict({k: v for k, v in an.numbers.items() if k in keep or k.startswith("descent")})
        self.events.set_dict(an.events)
        self.warn.setHtml("<b>Data quality</b><ul>" + "".join(f"<li>{w}</li>" for w in an.warnings) + "</ul>")
        figs, names = [fplots.overview(s.flight, an), fplots.attitude(s.flight, an)], ["Overview", "Attitude and rates"]
        if s.flight.lat is not None:
            figs.append(fplots.ground_track(s.flight, an))
            names.append("GPS track")
        analysed = [r for r in s.flights if r.analysis is not None]
        if len(analysed) > 1:
            figs.append(fplots.compare_logs(analysed))
            names.append("All flights")
        self.figs.set_figures(figs, names)

    def page_context(self):
        s = self.app.session
        return {"flight": s.flight_record().meta() if s.flight_record() else None,
                "numbers": s.analysis.numbers if s.analysis else None, "events": s.analysis.events if s.analysis else None,
                "warnings": s.analysis.warnings if s.analysis else None}


# =====================================================================================================
SOURCES = [("design", "Motor design (.ric) corrected for as-built data"), ("eng", "Certified thrust curve (.eng)"),
           ("openrocket", "OpenRocket simulation (motor curve + trajectory)")]


@register("gui_page", "assessment", title="Propulsion assessment", group="Flight", order=35, abbr="ASM")
class AssessmentPage(Page):
    def __init__(self, app):
        super().__init__(app)
        self.prediction = None
        lay = QHBoxLayout(self)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(page_header("Propulsion assessment", "How close did each flown motor come to the prediction?"))
        src = QGroupBox("Flight and prediction source")
        sl = QFormLayout(src)
        self.flight_combo = QComboBox()
        self.flight_combo.currentIndexChanged.connect(self.flight_changed)
        sl.addRow("Flight", self.flight_combo)
        row = QHBoxLayout()
        self.source = QComboBox()
        self.source.addItems([t for _, t in SOURCES])
        eng = QPushButton("Load .eng...")
        eng.clicked.connect(self.load_eng_dialog)
        row.addWidget(self.source, 1)
        row.addWidget(eng)
        sl.addRow("Prediction", row)
        ll.addWidget(src)
        self.cond = self.form("Launch conditions and as-built data (this flight)", "asbuilt.none", ASBUILT_SPEC)
        ll.addWidget(self.cond)
        gbox = QGroupBox("Measured grains (as-built, this flight)")
        gl = QVBoxLayout(gbox)
        self.grains = StoreTable("asbuilt.none.grain", GRAIN_FIELDS, self.store)
        self.grains.setMinimumHeight(140)
        gl.addWidget(self.grains)
        ll.addWidget(gbox)
        self.crit = self.form("Pass / fail criteria (team-wide)", "criteria", CRITERIA_SPEC)
        ll.addWidget(self.crit)
        row2 = QHBoxLayout()
        run = QPushButton("Assess selected flight   Ctrl+R")
        run.setObjectName("primary")
        run.clicked.connect(self.run)
        allb = QPushButton("Assess all flights")
        allb.clicked.connect(self.run_all_flights)
        row2.addWidget(run)
        row2.addWidget(allb)
        ll.addLayout(row2)
        ll.addWidget(self.notes_panel("assessment"))
        ll.addStretch()
        right = QWidget()
        rl = QVBoxLayout(right)
        self.verdict = QLabel()
        rl.addWidget(self.verdict)
        self.figs = FigurePanel()
        rl.addWidget(self.figs, 3)
        bottom = QHBoxLayout()
        self.metrics = QTableWidget(0, 6)
        self.metrics.setHorizontalHeaderLabels(["Metric", "Predicted", "Measured", "Deviation", "Tolerance", "Status"])
        self.metrics.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.metrics.verticalHeader().setVisible(False)
        self.anotes = QTextBrowser()
        bottom.addWidget(self.metrics, 3)
        bottom.addWidget(self.anotes, 2)
        rl.addLayout(bottom, 1)
        split = QSplitter()
        split.addWidget(scroll(left, 480))
        split.addWidget(right)
        split.setSizes([490, 1100])
        lay.addWidget(split)

    def anchors(self):
        d = {**self.cond.anchors(), **self.crit.anchors()}
        for col, (f, lab, _u) in enumerate(GRAIN_FIELDS):
            d[f"asbuilt.grains.{f}"] = (self.grains, f"Measured grain {lab}", lambda c=col: self.grains.selectColumn(c))
        d["assessment.source"] = (self.source, "Prediction source (.ric, certified .eng or OpenRocket)")
        d["assessment.flight"] = (self.flight_combo, "Flight being assessed")
        return d

    def _rebind(self):
        s = self.app.session
        rec = s.flight_record()
        fid = rec.id if rec else "none"
        s.assumptions.declare(ab_group(fid), ASBUILT_SPEC)
        self.cond.set_group(ab_group(fid))
        self.grains.prefix = f"{ab_group(fid)}.grain"
        if s.motor is not None:
            declare_grain_assumptions(self.store(), s.motor, fid)
            self.grains.reload(len(s.motor.grains))
        self.crit.reload()

    def refresh_flights(self):
        s = self.app.session
        self.flight_combo.blockSignals(True)
        self.flight_combo.clear()
        self.flight_combo.addItems([r.label for r in s.flights])
        ids = [r.id for r in s.flights]
        if s.active_flight in ids:
            self.flight_combo.setCurrentIndex(ids.index(s.active_flight))
        self.flight_combo.blockSignals(False)

    def flight_changed(self, i):
        s = self.app.session
        if 0 <= i < len(s.flights):
            s.active_flight = s.flights[i].id
            self._rebind()
            if s.assessment is not None:
                self.display()
            else:
                self.figs.clear()
                self.verdict.setText("")

    def load_session(self):
        self.refresh_flights()
        self._rebind()
        self.notes.reload()
        if self.app.session.assessment is not None:
            self.display()
        else:
            self.figs.clear()
            self.verdict.setText("")

    def refresh(self):
        self.refresh_flights()
        self._rebind()

    @busy
    def load_eng_dialog(self, *_):
        path, _ = QFileDialog.getOpenFileName(self, "Thrust curve", start_dir(), "RASP (*.eng)")
        if path:
            remember_dir(path)
            self.load_eng(path)

    def load_eng(self, path):
        from ..motor.eng import load_eng
        self.prediction = load_eng(path)
        self.source.setCurrentIndex(1)
        self.app.status(f"Certified curve loaded: {os.path.basename(path)}")

    def _source(self):
        return SOURCES[self.source.currentIndex()][0]

    def assess_one(self, fid):
        s = self.app.session
        if s.motor is None:
            raise RuntimeError("Define and simulate the motor first (Motor design page).")
        if s.sim is None:
            s.sim = s.motor.simulate()
        src = self._source()
        if src == "eng" and self.prediction is None:
            raise RuntimeError("Load a certified .eng thrust curve first.")
        if src == "openrocket" and s.ork is None:
            raise RuntimeError("Import an OpenRocket file first (Trajectory & vehicle page).")
        return assess(s, self.prediction, fid, src)

    @busy
    def run(self, *_):
        rec = self.app.session.flight_record()
        self.assess_one(rec.id if rec else None)
        self.app.mark_dirty()
        self.display()

    @busy
    def run_all_flights(self, *_):
        for rec in self.app.session.flights:
            self.assess_one(rec.id)
        self.display()

    def display(self):
        s = self.app.session
        a = s.assessment
        if a is None:
            return
        self._rebind()
        col = {"PASS": "#2e8b57", "FAIL": "#c0392b"}.get(a.verdict, "#b07d12")
        prov = any("placeholder" in n for n in a.notes)
        others = "   ".join(f"{r.id}: {r.assessment.verdict}" for r in s.flights if r.assessment is not None)
        self.verdict.setText(f"<span style='font-size:18pt;font-weight:700;color:{col}'>{s.flight_record().label}: {a.verdict}</span>"
                             + ("   <i style='color:#8a8f98'>provisional - placeholders in use</i>" if prov else "")
                             + (f"<br><span style='color:#8a8f98'>All flights - {others}</span>" if len(s.flights) > 1 else ""))
        figs = [ap.scorecard(a), ap.thrust_compare(a), ap.trajectory_compare(a, s.analysis), ap.as_built(a)]
        names = ["Scorecard", "Thrust", "Trajectory", "As-built corrections"]
        if sum(1 for r in s.flights if r.assessment is not None) > 1:
            figs.append(ap.compare_flights(s.flights))
            names.append("Compare flights")
        self.figs.set_figures(figs, names)
        self.metrics.setRowCount(0)
        for m in a.metrics:
            r = self.metrics.rowCount()
            self.metrics.insertRow(r)
            pv, _ = units.to_display(m.predicted, m.unit)
            mv, _ = units.to_display(m.measured, m.unit)
            vals = [f"{m.name} ({units.label(m.unit)})", fmt(pv), fmt(mv),
                    "-" if not np.isfinite(m.deviation_pct) else f"{m.deviation_pct:+.1f}%", f"+/-{m.tolerance_pct:g}%", m.status]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 5:
                    it.setForeground(QColor({"PASS": "#2e8b57", "FAIL": "#c0392b"}.get(v, "#666")))
                self.metrics.setItem(r, c, it)
        self.anotes.setHtml("<b>Assessment notes</b><ul>" + "".join(f"<li>{n}</li>" for n in a.notes) + "</ul>")

    def page_context(self):
        s = self.app.session
        a = s.assessment
        return {"flight": s.flight_record().label if s.flight_record() else None, "source": self._source(),
                "verdict": a.verdict if a else None, "metrics": a.table() if a else None, "notes": a.notes if a else None,
                "as_built": {k: v for k, v in a.as_built_info.items() if k != "grains"} if a else None}


# =====================================================================================================
@register("gui_page", "trajectory", title="Trajectory & vehicle", group="Flight", order=40, abbr="TRJ")
class TrajectoryPage(Page):
    def __init__(self, app):
        super().__init__(app)
        lay = QHBoxLayout(self)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(page_header("Trajectory & vehicle", "OpenRocket import, vehicle inputs, motor-vehicle coupling"))
        obox = QGroupBox("OpenRocket")
        ol = QFormLayout(obox)
        row = QHBoxLayout()
        self.ork_label = QLabel("no .ork imported")
        imp = QPushButton("Import .ork...")
        imp.clicked.connect(self.import_dialog)
        row.addWidget(self.ork_label, 1)
        row.addWidget(imp)
        ol.addRow("File", row)
        self.sim_combo = QComboBox()
        self.sim_combo.currentIndexChanged.connect(self.sim_changed)
        ol.addRow("Simulation", self.sim_combo)
        apply_b = QPushButton("Apply this simulation to vehicle inputs")
        apply_b.clicked.connect(self.apply_sim)
        ol.addRow("", apply_b)
        ll.addWidget(obox)
        self.veh = self.form("Vehicle", "vehicle", VEHICLE_SPEC)
        ll.addWidget(self.veh)
        for text, fn, primary in (("Run 1-DOF + RocketPy   Ctrl+R", self.run, True),
                                  ("Calibrate dry mass to measured apogee", self.calibrate, False)):
            b = QPushButton(text)
            if primary:
                b.setObjectName("primary")
            b.clicked.connect(fn)
            ll.addWidget(b)
        self.table = KeyValueTable()
        self.table.setMinimumHeight(200)
        ll.addWidget(self.table)
        ll.addWidget(self.notes_panel("trajectory"))
        ll.addStretch()
        self.figs = FigurePanel()
        split = QSplitter()
        split.addWidget(scroll(left, 460))
        split.addWidget(self.figs)
        split.setSizes([470, 1100])
        lay.addWidget(split)

    def anchors(self):
        d = self.veh.anchors()
        d["vehicle.openrocket"] = (self.sim_combo, "OpenRocket simulation")
        return d

    def import_dialog(self, *_):
        path, _ = QFileDialog.getOpenFileName(self, "OpenRocket file", ROOT, "OpenRocket (*.ork)")
        if path:
            self.import_ork(path)

    @busy
    def import_ork(self, path, sim_name=None):
        from ..vehicle.openrocket import load_ork_bytes
        s = self.app.session
        s.ork_bytes = flight_file_bytes(path)
        s.ork_name = os.path.basename(path)
        s.ork = load_ork_bytes(s.ork_bytes, s.ork_name)
        sim = s.ork.simulation(sim_name) if sim_name else s.ork.default_simulation()
        s.ork_sim = sim.name if sim else ""
        self.refresh_ork()
        self.apply_sim()
        self.app.mark_dirty()

    def refresh_ork(self):
        s = self.app.session
        self.sim_combo.blockSignals(True)
        self.sim_combo.clear()
        if s.ork is not None:
            self.ork_label.setText(f"{s.ork_name} ({s.ork.name})")
            for sim in s.ork.simulations:
                mot = f"{sim.motor.manufacturer} {sim.motor.designation}" if sim.motor else "no motor"
                self.sim_combo.addItem(f"{sim.name.strip()} - {mot}" + ("" if sim.has_data else " (no data)"), sim.name)
            names = [x.name for x in s.ork.simulations]
            if s.ork_sim in names:
                self.sim_combo.setCurrentIndex(names.index(s.ork_sim))
        else:
            self.ork_label.setText("no .ork imported")
        self.sim_combo.blockSignals(False)

    def sim_changed(self, i):
        if i >= 0:
            self.app.session.ork_sim = self.sim_combo.itemData(i)

    @busy
    def apply_sim(self, *_):
        from ..vehicle.openrocket import apply_to_vehicle
        s = self.app.session
        if s.ork is None:
            raise RuntimeError("Import an OpenRocket file first.")
        vals = apply_to_vehicle(s.ork, s.ork.simulation(s.ork_sim), s.assumptions)
        self.veh.reload()
        self.app.status(f"Vehicle inputs from {s.ork_name}: {len(vals)} values (source: user, from file)")

    def load_session(self):
        self.veh.reload()
        self.refresh_ork()
        self.notes.reload()
        if self.app.session.model_results.get("_trajectories"):
            self._show()
        else:
            self.figs.clear()

    def _show(self):
        s = self.app.session
        d = {}
        for t in s.model_results.get("_trajectories", []):
            for k, v in t.summary().items():
                if k in ("apogee_m", "time_to_apogee_s", "max_velocity_m_s", "max_mach"):
                    d[f"{t.label[:24]}: {k}"] = v
        if s.ork is not None and s.ork.simulation(s.ork_sim) is not None:
            pr = s.ork.simulation(s.ork_sim).predicted()
            d["OpenRocket: apogee_m"] = pr.get("apogee")
            d["OpenRocket: time_to_apogee_s"] = pr.get("t_apo")
        if s.analysis is not None:
            d["FLIGHT: apogee_m"] = s.analysis.numbers["apogee_m"]
        self.table.set_dict({k: v for k, v in d.items() if v is not None})
        self.figs.set_figures([trajectory_figure(s)], ["Predicted vs flight"])

    @busy
    def run(self, *_):
        s = self.app.session
        if s.sim is None:
            raise RuntimeError("Simulate a motor first.")
        trajs = [simulate_1dof(s.sim, s.rocket)]
        if rocketpy_available():
            try:
                trajs.append(simulate_rocketpy(s.sim, s.motor, s.rocket))
            except Exception as exc:
                self.app.status(f"RocketPy failed: {exc}")
        s.model_results["_trajectories"] = trajs
        self._show()

    @busy
    def calibrate(self, *_):
        from scipy.optimize import brentq
        s = self.app.session
        an = s.analysis
        if an is None or "ballistic_CdA_over_m_m2_kg_median" not in an.numbers:
            raise RuntimeError("Analyse a flight with a coast phase first.")
        cda_m = an.numbers["ballistic_CdA_over_m_m2_kg_median"]
        target = an.numbers["apogee_m"]
        rk = s.rocket

        def miss(dry):
            rk.dry_mass_kg = dry
            return simulate_1dof(s.sim, rk, cda_over_m=cda_m).apogee - target
        dry = brentq(miss, 3.0, 150.0, xtol=0.05)
        s.assumptions.set("vehicle.dry_mass_kg", round(dry, 2), "ai",
                          f"Calibrated so the 1-DOF apogee matches the measured {target:.0f} m with measured CdA/m "
                          f"{cda_m:.2e} m^2/kg; assumes motor = {s.motor.name}. Verify by weighing the rocket.")
        traj = simulate_1dof(s.sim, s.rocket, cda_over_m=cda_m)
        traj.label = f"1-DOF calibrated (dry {dry:.1f} kg)"
        s.model_results["_trajectories"] = [t for t in s.model_results.get("_trajectories", []) if "calibrated" not in t.label] + [traj]
        self.veh.reload()
        self._show()

    def page_context(self):
        s = self.app.session
        return {"vehicle": s.assumptions.group("vehicle"),
                "trajectories": [t.summary() for t in s.model_results.get("_trajectories", [])],
                "openrocket": s.ork.simulation(s.ork_sim).predicted() if s.ork is not None and s.ork.simulation(s.ork_sim) else None,
                "flight_apogee_m": s.analysis.numbers["apogee_m"] if s.analysis else None}


# =====================================================================================================
class ModelPage(Page):
    """Generic page generated for every registered model."""

    def __init__(self, app, entry):
        super().__init__(app)
        self.entry = entry
        lay = QHBoxLayout(self)
        left = QWidget()
        ll = QVBoxLayout(left)
        doc = (entry.obj.__globals__.get("__doc__") or "").strip().split("\n")[0]
        ll.addWidget(page_header(entry.meta.get("title", entry.name), doc))
        self.pform = self.form("Inputs / assumptions", entry.name, entry.meta.get("params", []))
        ll.addWidget(self.pform)
        b = QPushButton("Run model   Ctrl+R")
        b.setObjectName("primary")
        b.clicked.connect(self.run)
        ll.addWidget(b)
        self.table = KeyValueTable()
        self.table.setMinimumHeight(220)
        ll.addWidget(self.table)
        self.limits = QTextBrowser()
        ll.addWidget(self.limits)
        ll.addWidget(self.notes_panel(f"model:{entry.name}"))
        self.figs = FigurePanel()
        split = QSplitter()
        split.addWidget(scroll(left, 440))
        split.addWidget(self.figs)
        split.setSizes([450, 1100])
        lay.addWidget(split)

    def anchors(self):
        d = self.pform.anchors()
        d[f"model.{self.entry.name}"] = (self.pform, self.entry.meta.get("title", self.entry.name))
        return d

    def load_session(self):
        self.pform.reload()
        self.notes.reload()
        res = self.app.session.model_results.get(self.entry.name)
        if res is not None:
            self.show_result(res)
        else:
            self.figs.clear()
            self.table.setRowCount(0)

    @busy
    def run(self, *_):
        s = self.app.session
        if s.sim is None:
            raise RuntimeError("Simulate a motor first (Motor design page).")
        res: ModelResult = self.entry.obj(s, **self.pform.values())
        s.model_results[self.entry.name] = res
        self.app.mark_dirty()
        self.show_result(res)

    def page_context(self):
        res = self.app.session.model_results.get(self.entry.name)
        return {"model": self.entry.meta.get("title"), "inputs": self.app.session.assumptions.group(self.entry.name),
                "results": res.table if res else None, "limitations": res.notes if res else None}

    def show_result(self, res):
        self.table.set_dict(res.table)
        self.limits.setHtml("<b>Method limitations</b><ul>" + "".join(f"<li>{n}</li>" for n in res.notes) + "</ul>"
                            + assumptions_html(self.store(), self.entry.name))
        self.figs.set_figures(res.figures)


# =====================================================================================================
@register("gui_page", "tutor", title="AI tutor", group="Output", order=90, abbr="TUT")
class TutorPage(Page):
    LESSONS = ("What is Kn?", "Why is the accelerometer saturated?", "How is the flight impulse measured?",
               "What does the assessment correct for?", "Explain the vibration diagram")

    def __init__(self, app):
        super().__init__(app)
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("AI tutor", "Learn the physics behind every page. Same assistant as the floating Ask AI window."))
        self.chat = ChatWidget(app, self.LESSONS)
        lay.addWidget(self.chat)

    def run(self):
        self.chat.refresh_status()
