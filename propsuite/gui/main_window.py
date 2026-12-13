"""Main window: menu bar (File / View / Run / Help / Ask AI), collapsible navigation, pages, floating AI chat."""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import traceback

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QHBoxLayout, QInputDialog, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QProgressDialog, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..assistant import Assistant
from ..core import registry
from ..core.context import Session
from ..core.project import load_project, save_project
from ..core.settings import settings
from ..core.units import units
from .paths import remember_dir, start_dir
from .style import apply_mpl_theme, stylesheet

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GROUP_ORDER = ["Project", "Propulsion", "Flight", "Models", "Output"]
LOADED_ADDINS: list[str] = []


def load_addins():
    """Import enabled add-in .py files from the user's add-in folder (they register plugins)."""
    folder = settings["addins_dir"]
    enabled = settings.get("enabled_addins") or []
    for f in sorted(os.listdir(folder)):
        if f.endswith(".py") and (not enabled or f in enabled):
            try:
                spec = importlib.util.spec_from_file_location(f"propsuite_addin_{f[:-3]}", os.path.join(folder, f))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                LOADED_ADDINS.append(f)
            except Exception:
                traceback.print_exc()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        import propsuite.models  # noqa: F401  (register models)
        import propsuite.motor.faults  # noqa: F401
        from . import pages  # noqa: F401
        from .pages import ModelPage
        load_addins()
        units.system = settings["units"]
        self.session = Session()
        self.assistant = Assistant()
        self.resize(1560, 960)

        # ---- navigation -------------------------------------------------------------------
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.toggle_btn = QPushButton("<<  collapse")
        self.toggle_btn.setObjectName("navtoggle")
        self.toggle_btn.clicked.connect(self.toggle_nav)
        navbox = QWidget()
        navbox.setObjectName("navbox")
        nl = QVBoxLayout(navbox)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(0)
        nl.addWidget(self.toggle_btn)
        nl.addWidget(self.nav)
        self.navbox = navbox
        self.expanded = True
        self.stack = QStackedWidget()
        self.pages, self.nav_items = {}, []
        items = []
        for e in registry.entries("gui_page"):
            items.append((e.meta.get("group", "Other"), e.meta.get("order", 100), e.meta.get("title", e.name), e.name,
                          e.meta.get("abbr", e.name[:3].upper()), lambda e=e: e.obj(self)))
        for e in registry.entries("model"):
            cat = e.meta.get("category", "")
            items.append(("Models", 50 + e.meta.get("order", 0), f"{cat}: {e.meta.get('nav', e.meta.get('title', e.name))}",
                          "model:" + e.name, cat[:3].upper(), lambda e=e: ModelPage(self, e)))
        items.sort(key=lambda x: (GROUP_ORDER.index(x[0]) if x[0] in GROUP_ORDER else 99, x[1]))
        group = None
        for grp, _o, title, name, abbr, factory in items:
            if grp != group:
                head = QListWidgetItem(grp.upper())
                head.setFlags(Qt.NoItemFlags)
                head.setData(Qt.UserRole + 1, (grp.upper(), "\u2014\u2014"))
                self.nav.addItem(head)
                group = grp
            page = factory()
            self.pages[name] = page
            self.stack.addWidget(page)
            it = QListWidgetItem("  " + title)
            it.setData(Qt.UserRole, name)
            it.setData(Qt.UserRole + 1, ("  " + title, abbr))
            it.setToolTip(title)
            self.nav.addItem(it)
        self.nav.currentItemChanged.connect(self._on_nav)
        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(navbox)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.navbox.setFixedWidth(270)

        # ---- floating AI chat ---------------------------------------------------------------
        from .chat import ChatWidget
        self.chat_dock = QDockWidget("Ask AI", self)
        self.chat_dock.setObjectName("askai")
        self.chat_widget = ChatWidget(self)
        self.chat_dock.setWidget(self.chat_widget)
        self.addDockWidget(Qt.RightDockWidgetArea, self.chat_dock)
        self.chat_dock.setFloating(True)
        self.chat_dock.resize(520, 640)
        self.chat_dock.hide()

        # ---- background AI report ------------------------------------------------------------------
        self.report_dialog = None
        self.report_ready = QPushButton("AI report ready - open")
        self.report_ready.setObjectName("primary")
        self.report_ready.clicked.connect(self.extended_report)
        self.report_status = QPushButton("")           # elapsed-time indicator; click to reopen the report window
        self.report_status.setFlat(True)
        self.report_status.setToolTip("AI report in progress - click to show (View > Extended Report)")
        self.report_status.clicked.connect(self.extended_report)
        self.statusBar().addPermanentWidget(self.report_status)
        self.report_status.hide()
        self.statusBar().addPermanentWidget(self.report_ready)
        self.report_ready.hide()

        self._build_menus()
        self.refresh_nav_targets()
        self.goto("home")
        self.update_title()

    # ---------------------------------------------------------------------- menus
    def _act(self, menu, text, fn, shortcut=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(lambda _=False: fn())
        menu.addAction(a)
        return a

    def _build_menus(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        self._act(f, "New", self.file_new, "Ctrl+N")
        self._act(f, "Open / Load project (.psproj)...", self.file_open, "Ctrl+O")
        self.recent_menu = f.addMenu("Open recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        imp = f.addMenu("Import")
        self._act(imp, "From another project (.psproj): motor, flights, OpenRocket, notes...", self.import_project)
        imp.addSeparator()
        self._act(imp, "Flight log (CSV / XLSX)...", self.import_flight)
        self._act(imp, "openMotor motor (.ric)...", self.import_ric)
        self._act(imp, "Certified thrust curve (.eng)...", self.import_eng)
        self._act(imp, "OpenRocket design (.ork)...", self.import_ork)
        exp = f.addMenu("Export")
        self._act(exp, "Extended report, AI-written (APA / AIAA)...", self.extended_report)
        self._act(exp, "Extended report, data only (PDF / Word)...", lambda: self.export_report("extended"))
        self._act(exp, "Brief report (PDF / Word)...", lambda: self.export_report("brief"))
        self._act(exp, "openMotor motor (.ric)...", lambda: self.pages["motor"].export_ric_dialog())
        self._act(exp, "Thrust curve (.eng)...", self.export_eng)
        self._act(exp, "Simulation data (CSV)...", self.export_csv)
        self._act(exp, "Assessment table (CSV)...", self.export_assessment_csv)
        f.addSeparator()
        self._act(f, "Save", self.file_save, "Ctrl+S")
        self._act(f, "Save As...", self.file_save_as, "Ctrl+Shift+S")
        f.addSeparator()
        self._act(f, "Exit", self.close, "Ctrl+Q")
        v = mb.addMenu("&View")
        self._act(v, "Brief Report", lambda: self.view_report("brief"))
        self.view_report_action = self._act(v, "Extended Report (AI-written, APA / AIAA)...", self.extended_report)
        v.addSeparator()
        self._act(v, "Expand / collapse navigation", self.toggle_nav, "Ctrl+B")
        self._act(v, "Ask AI window", self.show_chat, "Ctrl+Space")
        r = mb.addMenu("&Run")
        self._act(r, "Run page", self.run_page, "Ctrl+R")
        self._act(r, "Run all (whole project)", self.run_all, "Ctrl+Shift+R")
        h = mb.addMenu("&Help")
        self._act(h, "About PropSuite", self.about)
        self._act(h, "Preferences...", self.preferences, "Ctrl+,")
        self._act(h, "Plugins...", self.plugins)
        self._act(h, "Add-ins...", self.addins)
        ask = QAction("Ask AI", self)
        ask.triggered.connect(self.show_chat)
        mb.addAction(ask)

    # ---------------------------------------------------------------------- navigation
    def toggle_nav(self):
        """Expand (titles) / collapse (short codes) the navigation bar."""
        self.expanded = not self.expanded
        for i in range(self.nav.count()):
            it = self.nav.item(i)
            full, abbr = it.data(Qt.UserRole + 1)
            it.setText(full if self.expanded else abbr)
        self.navbox.setFixedWidth(270 if self.expanded else 74)
        self.toggle_btn.setText("<<  collapse" if self.expanded else ">>")

    def _on_nav(self, item, _prev=None):
        if item is None or item.data(Qt.UserRole) is None:
            return
        page = self.pages[item.data(Qt.UserRole)]
        self.stack.setCurrentWidget(page)
        if hasattr(page, "refresh"):
            page.refresh()

    def goto(self, name):
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == name:
                self.nav.setCurrentRow(i)
                return

    def current_page_name(self):
        return self.nav.currentItem().data(Qt.UserRole) if self.nav.currentItem() else "home"

    def refresh_nav_targets(self):
        self.anchor_map = {}
        for name, page in self.pages.items():
            for anchor, spec in page.anchors().items():
                self.anchor_map[anchor] = (name, spec)
        self.assistant.nav_targets = {a: s[1][1] for a, s in self.anchor_map.items()}

    def navigate(self, anchor):
        """'Take me there': open the page and highlight the field. Never changes a value."""
        from .widgets import flash
        self.refresh_nav_targets()
        hit = self.anchor_map.get(anchor)
        if hit is None:
            cands = [a for a in self.anchor_map if a.startswith(anchor) or anchor.startswith(a)]
            hit = self.anchor_map.get(cands[0]) if cands else None
        if hit is None:
            self.status(f"Unknown location: {anchor}")
            return
        page_name, spec = hit
        self.goto(page_name)
        widget = spec[0]
        if len(spec) > 2 and spec[2]:
            spec[2]()
        w = widget
        while w is not None and not hasattr(w, "ensureWidgetVisible"):
            w = w.parent()
        if w is not None:
            w.ensureWidgetVisible(widget)
        flash(widget)
        self.status(f"Here: {spec[1]}")

    def status(self, msg):
        self.statusBar().showMessage(msg, 15000)

    def mark_dirty(self):
        self.session.dirty = True
        self.update_title()

    def update_title(self):
        name = os.path.basename(self.session.path) if self.session.path else "untitled.psproj"
        self.setWindowTitle(f"PropSuite Version 0 prototype (build {__version__}) - {name}{' *' if self.session.dirty else ''}")

    # ---------------------------------------------------------------------- run
    def run_page(self):
        page = self.stack.currentWidget()
        page.run()
        self.pages["home"].refresh()

    def run_all(self, quiet=False):
        s = self.session
        steps = [("Motor simulation", lambda: self.pages["motor"].run())]
        if s.flights:
            steps.append(("Flight logs", lambda: self.pages["flightlog"].run_all_flights()))
        steps.append(("Trajectory", lambda: self.pages["trajectory"].run()))
        if s.flights:
            steps.append(("Propulsion assessment", lambda: self.pages["assessment"].run_all_flights()))
        steps += [(n, (lambda n=n: self.pages[n].run())) for n in self.pages if n.startswith("model:")]
        dlg = None if quiet else QProgressDialog("Running project...", None, 0, len(steps) + 1, self)
        if dlg:
            dlg.setWindowModality(Qt.WindowModal)
            dlg.show()
        for i, (lab, fn) in enumerate(steps):
            if dlg:
                dlg.setLabelText(f"{lab}...")
                dlg.setValue(i)
                QApplication.processEvents()
            fn()
        fp = self.pages["faults"]
        for case in list(s.fault_cases):
            entry = next((e for e in fp.entries if e.name == case["name"]), None)
            if entry is not None:
                fp.run_case(entry, case["params"])
        if dlg:
            dlg.setValue(len(steps) + 1)
        for name in ("flightlog", "assessment"):
            self.pages[name].load_session()
        self.pages["home"].refresh()
        self.status("Run all complete")

    # ---------------------------------------------------------------------- session / demo
    def set_session(self, session):
        self.session = session
        for p in self.pages.values():
            p.load_session()
        self.pages["home"].refresh()
        self.update_title()

    def load_m1845(self, motor_page=None):
        from ..motor import m1845_motor
        why_exit = ("Not given in the 2025 MLX; sized for ideal expansion at the MLX mean pressure (2.6 MPa), "
                    "expansion ratio 4.34. Measure the real nozzle.")
        why_eff = "Fitted so the quasi-steady impulse matches the certified 8307 N s (ThrustCurve)."
        (motor_page or self.pages["motor"]).load_motor(
            m1845_motor(0.01), "user", "from Physics_Based_Ballistics_Characterization.mlx",
            overrides={"motor.nozzle.exit": ("ai", why_exit), "motor.nozzle.efficiency": ("ai", why_eff)})

    DEMO_PROJECT = os.path.join(ROOT, "projects", "demo_M2500T_Exodus_FLIGHT02.psproj")

    def load_demo(self):
        """Open the demo project (AeroTech M2500T .ric + Exodus 2.5 .ork + FLIGHT02 log, all embedded in the
        project file). It opens as an untitled copy, so Save never overwrites the demo."""
        if not os.path.exists(self.DEMO_PROJECT):
            QMessageBox.warning(self, "Demo project", f"The demo project is missing:\n{self.DEMO_PROJECT}")
            return
        if not self.confirm_discard():
            return
        session, _doc = load_project(self.DEMO_PROJECT)
        self.pages["motor"].grains.setRowCount(0)
        self.set_session(session)
        self.run_all(quiet=True)
        self.session.path = None
        self.session.dirty = False
        self.update_title()
        for p in self.pages.values():
            p.load_session()
        self.status("Demo project opened (M2500T + Exodus 2.5 + FLIGHT02) and run. Save As to keep your own copy.")

    def confirm_discard(self):
        if not self.session.dirty:
            return True
        r = QMessageBox.question(self, "PropSuite", "Save changes to the current project?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.file_save()
        return r == QMessageBox.Discard

    def file_new(self):
        if self.confirm_discard():
            self.set_session(Session())
            self.pages["motor"].grains.setRowCount(0)

    def file_open(self, path=None):
        if not self.confirm_discard():
            return
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Open / load project", os.path.join(ROOT, "projects"),
                                                  "PropSuite project (*.psproj)")
        if not path:
            return
        try:
            session, _doc = load_project(path)
        except Exception as exc:
            QMessageBox.warning(self, "Open project", f"Could not open {path}:\n{exc}")
            self._forget_recent(path)
            return
        self.pages["motor"].grains.setRowCount(0)
        self.set_session(session)
        self.run_all()
        self.session.dirty = False
        self.update_title()
        self._remember_recent(path)
        self.status(f"Opened {path}")

    # ---- recent projects (per-user settings) ------------------------------------------------------
    def _remember_recent(self, path):
        recent = [p for p in settings.get("recent_projects", []) if os.path.normcase(p) != os.path.normcase(path)]
        settings["recent_projects"] = [path] + recent[:7]
        settings.save()

    def _forget_recent(self, path):
        settings["recent_projects"] = [p for p in settings.get("recent_projects", []) if p != path]
        settings.save()

    def _fill_recent(self):
        self.recent_menu.clear()
        recent = [p for p in settings.get("recent_projects", []) if os.path.exists(p)]
        if not recent:
            a = self.recent_menu.addAction("(no recent projects)")
            a.setEnabled(False)
            return
        for p in recent:
            self._act(self.recent_menu, p, lambda p=p: self.file_open(p))

    def import_project(self):
        """Merge selected parts of another .psproj into the current project (nothing is removed)."""
        from ..core.project import merge_project
        from .dialogs import ImportProjectDialog
        path, _ = QFileDialog.getOpenFileName(self, "Import from project", os.path.join(ROOT, "projects"),
                                              "PropSuite project (*.psproj)")
        if not path:
            return
        try:
            other, _doc = load_project(path)
        except Exception as exc:
            QMessageBox.warning(self, "Import project", f"Could not read {path}:\n{exc}")
            return
        d = ImportProjectDialog(self, other, os.path.basename(path))
        if not d.exec():
            return
        summary = merge_project(self.session, other, d.parts(), overwrite_inputs=d.overwrite.isChecked(),
                                source_name=os.path.basename(path))
        self.pages["motor"].grains.setRowCount(0)
        self.set_session(self.session)
        self.run_all()
        self.mark_dirty()
        self.status("Imported from " + os.path.basename(path) + ": " + "; ".join(summary))

    def file_save(self):
        if not self.session.path:
            return self.file_save_as()
        save_project(self.session, self.session.path)
        self._remember_recent(self.session.path)
        self.update_title()
        self.status(f"Saved {self.session.path}")
        return True

    def file_save_as(self, path=None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save project", os.path.join(ROOT, "projects", "untitled.psproj"),
                                                  "PropSuite project (*.psproj)")
        if not path:
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        save_project(self.session, path)
        self._remember_recent(path)
        self.update_title()
        self.status(f"Saved {path}")
        return True

    def import_flight(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Flight logs", start_dir(), "Logs (*.csv *.xlsx *.txt)")
        if paths:
            remember_dir(paths[0])
            self.goto("flightlog")
            for path in paths:
                self.pages["flightlog"].add_path(path, run=True)

    def import_ric(self):
        path, _ = QFileDialog.getOpenFileName(self, "openMotor file", start_dir(), "openMotor (*.ric)")
        if path:
            remember_dir(path)
            self.goto("motor")
            self.pages["motor"].load_ric(path)

    def import_ork(self):
        path, _ = QFileDialog.getOpenFileName(self, "OpenRocket design", start_dir(), "OpenRocket (*.ork)")
        if path:
            remember_dir(path)
            self.goto("trajectory")
            self.pages["trajectory"].import_ork(path)

    def extended_report(self):
        """Show the (persistent) AI report window; reopening shows a report still being written."""
        from .dialogs import ExtendedReportDialog
        if self.report_dialog is None:
            self.report_dialog = ExtendedReportDialog(self, self)
        self.report_ready.hide()
        self.report_dialog.show()
        self.report_dialog.raise_()
        self.report_dialog.activateWindow()

    def report_progress(self, text):
        self.report_status.setText(text)

    def report_state_changed(self, busy):
        self.report_status.setVisible(busy)
        self.view_report_action.setText("Extended Report (AI-written) - writing..." if busy
                                        else "Extended Report (AI-written, APA / AIAA)...")
        if not busy:
            self.report_status.setText("")

    def report_finished(self, path, style, visible):
        self.statusBar().showMessage(f"AI {style} report ready.", 15000)
        if not visible:
            self.report_ready.show()

    def import_eng(self):
        path, _ = QFileDialog.getOpenFileName(self, "Thrust curve", start_dir(), "RASP (*.eng)")
        if path:
            remember_dir(path)
            self.goto("assessment")
            self.pages["assessment"].load_eng(path)

    def _ask_path(self, title, default, filt):
        path, _ = QFileDialog.getSaveFileName(self, title, os.path.join(ROOT, "exports", default), filt)
        return path

    def export_report(self, mode, path=None):
        """Write the brief / data-only extended report. File > Export asks PDF or Word."""
        from ..reports import export_report
        if path is None:
            path, chosen = QFileDialog.getSaveFileName(self, "Export report",
                                                       os.path.join(ROOT, "exports", f"PropSuite_{mode}_report.pdf"),
                                                       "PDF (*.pdf);;Word document (*.docx)")
            if path and not path.lower().endswith((".pdf", ".docx")):
                path += ".docx" if "docx" in chosen else ".pdf"
        if path:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            export_report(self.session, path, f"PropSuite {mode} report", "Propulsion team", mode)
            self.status(f"Report saved: {path}")
        return path

    def view_report(self, mode):
        from ..reports import export_report
        from .dialogs import ReportViewer
        path = os.path.join(tempfile.mkdtemp(prefix="propsuite_"), f"PropSuite_{mode}_report.pdf")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.export_report(mode, path)
        finally:
            QApplication.restoreOverrideCursor()
        session = self.session

        def word(target):
            export_report(session, target, f"PropSuite {mode} report", "Propulsion team", mode)
        ReportViewer(self, path, f"{mode.capitalize()} report", word, f"PropSuite_{mode}_report").exec()

    def export_eng(self):
        s = self.session
        if s.sim is None:
            return
        path = self._ask_path("Thrust curve", f"{s.motor.name}.eng", "RASP (*.eng)")
        if path:
            g = s.motor.grains[0]
            with open(path, "w") as fh:
                fh.write(s.sim.to_eng(s.motor.name, g.diameter * 1000 + 13, sum(x.length for x in s.motor.grains) * 1000 + 150,
                                      s.sim.propellant_mass + s.rocket.motor_dry_mass_kg))

    def export_csv(self):
        import numpy as np
        s = self.session
        if s.sim is None:
            return
        path = self._ask_path("Simulation CSV", f"{s.motor.name}_simulation.csv", "CSV (*.csv)")
        if path:
            np.savetxt(path, np.column_stack([s.sim.time, s.sim.force, s.sim.pressure, s.sim.kn]), delimiter=",",
                       header="time_s,thrust_N,pressure_Pa,kn", comments="")

    def export_assessment_csv(self):
        import csv
        a = self.session.assessment
        if a is None:
            return
        path = self._ask_path("Assessment CSV", "assessment.csv", "CSV (*.csv)")
        if path:
            rows = a.table()
            with open(path, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)

    # ---------------------------------------------------------------------- help / AI
    def about(self):
        from .dialogs import AboutDialog
        AboutDialog(self).exec()

    def preferences(self):
        from .dialogs import PreferencesDialog
        old_theme = settings.get("theme", "light")
        if PreferencesDialog(self, self.assistant).exec():
            units.system = settings["units"]
            if settings.get("theme", "light") != old_theme:
                self.apply_theme()
            for p in self.pages.values():
                p.load_session()
            self.chat_widget.refresh_status()
            self.pages["tutor"].chat.refresh_status()
            self.pages["home"].refresh()

    def apply_theme(self):
        theme = settings.get("theme", "light")
        QApplication.instance().setStyleSheet(stylesheet(theme))
        apply_mpl_theme(theme)
        for name, page in self.pages.items():          # re-draw model figures in the new theme
            if name.startswith("model:") and self.session.model_results.get(name[6:]) is not None:
                page.run()

    def ai_review(self, page_name):
        """AI writes observations about a page; stored as a blue AI note. Nothing else changes. Runs in the background."""
        import io
        from .worker import run_async
        page = self.pages.get(page_name) or self.stack.currentWidget()
        images = []
        for fig in page.page_figures()[:3]:          # figures are rendered here, on the GUI thread
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=90)
            images.append((buf.getvalue(), page_name))
        context = page.page_context()
        assistant, session = self.assistant, self.session
        self.statusBar().showMessage(f"AI is reviewing '{page_name}' in the background...")

        def done(text):
            self.session.add_note(page_name, text, "ai")
            page.notes.reload()
            self.mark_dirty()
            self.statusBar().showMessage(f"AI review of '{page_name}' added as a blue note.", 8000)

        def failed(message):
            self.statusBar().clearMessage()
            QMessageBox.information(self, "AI review", message)

        run_async(lambda log: assistant.review_page(page_name, context, session, images), on_done=done, on_error=failed)

    def plugins(self):
        from .dialogs import PluginsDialog
        PluginsDialog(self).exec()

    def addins(self):
        from .dialogs import AddinsDialog
        if AddinsDialog(self).exec():
            QMessageBox.information(self, "Add-ins", "Add-in changes apply after restarting PropSuite.")

    def show_chat(self):
        self.refresh_nav_targets()
        self.chat_widget.refresh_status()
        self.chat_dock.show()
        self.chat_dock.raise_()
        self.chat_widget.input.setFocus()

    def ai_suggest(self, group, spec):
        from .dialogs import AISuggestDialog
        from .worker import run_async
        assistant, session = self.assistant, self.session
        self.statusBar().showMessage("AI is proposing values in the background...")

        def done(proposals):
            self.statusBar().clearMessage()
            if not proposals:
                QMessageBox.information(self, "AI suggest", "The AI returned no usable proposals.")
                return
            if AISuggestDialog(self, group, spec, proposals, self.session.assumptions).exec():
                for p in self.pages.values():
                    p.load_session()
                self.mark_dirty()

        def failed(message):
            self.statusBar().clearMessage()
            QMessageBox.information(self, "AI suggest", message)

        run_async(lambda log: assistant.suggest_assumptions(group, spec, session), on_done=done, on_error=failed)

    def closeEvent(self, ev):
        if self.report_dialog is not None and self.report_dialog.busy:
            r = QMessageBox.question(self, "PropSuite", "An AI report is still being written. Quit anyway?")
            if r != QMessageBox.Yes:
                ev.ignore()
                return
        if self.confirm_discard():
            ev.accept()
        else:
            ev.ignore()


def main(argv=None):
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet(settings.get("theme", "light")))
    apply_mpl_theme(settings.get("theme", "light"))
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1 and sys.argv[1].endswith(".psproj"):
        win.file_open(sys.argv[1])
    return app.exec()
