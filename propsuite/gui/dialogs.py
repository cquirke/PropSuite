"""Dialogs: About, Preferences, Plugins, Add-ins, AI suggestion review, report viewer."""
from __future__ import annotations

import os
import shutil
import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from .. import __version__
from ..core.registry import registry
from ..core.settings import settings
from .widgets import fmt

DEV_GUIDE = """<h3>Extending PropSuite</h3>
<p>Everything is a plugin registered in <code>propsuite.core.registry</code>. New code never edits the GUI.</p>
<table border=1 cellpadding=4 cellspacing=0>
<tr><th>Kind</th><th>Decorator</th><th>Returns</th></tr>
<tr><td>Model</td><td><code>@register('model', name, title=, category=, nav=, params=[(name,label,default,unit)])</code></td><td>ModelResult</td></tr>
<tr><td>Flight importer</td><td><code>@register('importer', name, title=)</code></td><td>FlightLog</td></tr>
<tr><td>Fault</td><td><code>@register('fault', name, title=, params=[...])</code></td><td>modified Motor</td></tr>
<tr><td>Grain type</td><td><code>@register('grain', name)</code> on a Grain subclass</td><td>geometry</td></tr>
</table>
<p><b>Assumptions:</b> never hard-code a number a user might question. Put it in <code>params</code>: it becomes a
store entry with provenance (black user / blue AI / grey placeholder), appears in the form, in the AI context and
in the report appendix.</p>
<p><b>Add-ins:</b> drop a .py file that uses @register into the add-ins folder (Help &gt; Add-ins) and restart.</p>
<p>Rules: SI internally, a test for every number-producing function, method limitations in ModelResult.notes.</p>"""


class AboutDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("About PropSuite")
        lay = QVBoxLayout(self)
        about = QLabel(f"<h2>PropSuite - Version 0 prototype</h2>Build {__version__} - Team Propulsion Workbench<br><br>"
                       "<b style='color:#b07d12'>Rough prototype for team review. Results are not validated and must not "
                       "be used for go/no-go decisions.</b><br><br>"
                       "openMotor 0.6.2 engine, OpenRocket import, flight-vs-prediction assessment, trajectory "
                       "comparison, screening models, AI tutor (never edits inputs), PDF/Word reports.<br><br>"
                       f"Python {sys.version.split()[0]}<br>Settings: {settings.path}<br><br>"
                       "Includes openMotor motorlib (c) Andrew Reilley et al., GPL-3.0. PropSuite is GPL-3.0.<br>"
                       "Feedback: GitHub issues (Feedback template) or the team Teams thread.")
        about.setWordWrap(True)
        about.setMinimumWidth(520)
        lay.addWidget(about)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)


class PreferencesDialog(QDialog):
    NAMES = {"openrouter": "OpenRouter"}

    def __init__(self, parent, assistant):
        super().__init__(parent)
        self.assistant = assistant
        self.setWindowTitle("Preferences")
        self.resize(680, 560)
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.theme = QComboBox()
        self.theme.addItems(["light", "dark"])
        self.theme.setCurrentText(settings.get("theme", "light"))
        f.addRow("Theme", self.theme)
        self.units = QComboBox()
        self.units.addItems(["SI", "Imperial"])
        self.units.setCurrentText(settings["units"])
        f.addRow("Display units", self.units)
        f.addRow("", QLabel("<i>Projects, solvers and exported data files are always SI.</i>"))
        self.provider = QComboBox()
        self.providers = list(assistant.PROVIDER_LABELS)
        self.provider.addItems(list(assistant.PROVIDER_LABELS.values()))
        self.provider.setCurrentIndex(self.providers.index(settings.get("ai_provider", "offline"))
                                      if settings.get("ai_provider") in self.providers else 0)
        f.addRow("AI provider", self.provider)
        self.models = {}
        self.keys = {}
        for prov, key_name, env, hint in (("openrouter", "openrouter_api_key", "OPENROUTER_API_KEY", "free key: openrouter.ai/keys"),
                                          ("gemini", "gemini_api_key", "GEMINI_API_KEY", "free key: aistudio.google.com/apikey"),
                                          ("claude", "anthropic_api_key", "ANTHROPIC_API_KEY", "sk-ant-..."),
                                          ("grok", "xai_api_key", "XAI_API_KEY", "xai-..."),
                                          ("local", None, None, "")):
            if key_name:
                k = QLineEdit(settings.get(key_name, ""))
                k.setEchoMode(QLineEdit.Password)
                k.setPlaceholderText(f"{hint}  (or set {env})")
                self.keys[prov] = (key_name, k)
                f.addRow(f"{self.NAMES.get(prov, prov.capitalize())} API key", k)
            m = QComboBox()
            m.setEditable(True)
            m.setCurrentText(settings.get(f"{prov}_model", ""))
            self.models[prov] = m
            f.addRow(f"{self.NAMES.get(prov, prov.capitalize())} model", m)
        self.local_url = QLineEdit(settings.get("local_url", "http://localhost:11434/v1"))
        f.addRow("Local AI address", self.local_url)
        lay.addLayout(f)
        row = QHBoxLayout()
        t = QPushButton("Test connection and list models")
        t.clicked.connect(self.test)
        loc = QPushButton("Set up free local AI...")
        loc.clicked.connect(self.local_setup)
        row.addWidget(t)
        row.addWidget(loc)
        row.addStretch()
        lay.addLayout(row)
        self.msg = QLabel("Keys are stored only in your user settings file, never in project files.")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _apply(self):
        settings["theme"] = self.theme.currentText()
        settings["units"] = self.units.currentText()
        settings["ai_provider"] = self.providers[self.provider.currentIndex()]
        for prov, (key_name, w) in self.keys.items():
            settings[key_name] = w.text().strip()
        for prov, m in self.models.items():
            settings[f"{prov}_model"] = m.currentText().strip()
        settings["local_url"] = self.local_url.text().strip()

    def test(self):
        from .worker import run_async
        self._apply()
        p = settings["ai_provider"]
        if p == "offline":
            self.msg.setText("Offline tutor selected - nothing to test.")
            return
        self.msg.setText("Testing connection...")

        def done(result):
            ok, message, models = result
            combo = self.models.get(p)
            if ok and combo is not None:
                cur = combo.currentText()
                combo.clear()
                combo.addItems(models)
                pick = cur if cur in models else next((m for k in self.assistant.PREFER.get(p, ()) for m in models if k in m),
                                                      models[0] if models else "")
                combo.setCurrentText(pick)
            self.msg.setText(("<span style='color:#2e8b57'>" if ok else "<span style='color:#c0392b'>") + message + "</span>")

        run_async(lambda log: self.assistant.test_connection(p), on_done=done,
                  on_error=lambda m: self.msg.setText(f"<span style='color:#c0392b'>{m}</span>"))

    def local_setup(self):
        self._apply()
        d = LocalAISetupDialog(self)
        if d.exec():
            self.provider.setCurrentIndex(self.providers.index("local"))
            self.models["local"].setCurrentText(settings.get("local_model", ""))

    def save(self):
        self._apply()
        settings.save()
        self.accept()


class LocalAISetupDialog(QDialog):
    """Installs Ollama (free local AI runtime) and downloads an open model. Everything runs on this PC."""
    MODELS = [("gemma3:4b", "Gemma 3 4B - reads images, 3.3 GB, good on 16 GB laptops (recommended)"),
              ("qwen3:8b", "Qwen 3 8B - stronger writing/reasoning, text only, 5.2 GB"),
              ("gemma3:12b", "Gemma 3 12B - reads images, 8.1 GB, needs 16+ GB RAM, slower"),
              ("gpt-oss:20b", "gpt-oss 20B - strongest free model, 13 GB, needs 24+ GB RAM")]

    def __init__(self, parent):
        super().__init__(parent)
        from PySide6.QtCore import QProcess
        self.setWindowTitle("Set up free local AI")
        self.resize(720, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Free local AI</b> runs an open model on this computer through Ollama: no account, no key, "
                             "works offline. Quality is below Claude/Grok/Gemini but fine for tutoring, notes and drafts."))
        self.state = QLabel()
        lay.addWidget(self.state)
        self.model = QComboBox()
        for tag, lab in self.MODELS:
            self.model.addItem(lab, tag)
        lay.addWidget(self.model)
        row = QHBoxLayout()
        self.b_install = QPushButton("1. Install Ollama")
        self.b_install.clicked.connect(self.install)
        self.b_pull = QPushButton("2. Download model")
        self.b_pull.clicked.connect(self.pull)
        self.b_use = QPushButton("3. Use this model")
        self.b_use.clicked.connect(self.use)
        for b in (self.b_install, self.b_pull, self.b_use):
            row.addWidget(b)
        lay.addLayout(row)
        self.log = QTextBrowser()
        lay.addWidget(self.log)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.progress = QLabel("")
        lay.insertWidget(lay.count() - 2, self.progress)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._on_output)
        self.proc.finished.connect(self._on_finished)
        # Watchdog: Ollama's downloader can stall on some networks; a restarted pull resumes where it stopped.
        from PySide6.QtCore import QTimer
        self.watchdog = QTimer(self)
        self.watchdog.setInterval(15000)
        self.watchdog.timeout.connect(self._check_stall)
        self.stage = None
        self.restarts = 0
        self.last_progress = ""
        self.last_change = 0.0
        self.refresh()

    def _on_output(self):
        import re
        import time
        raw = bytes(self.proc.readAllStandardOutput()).decode(errors="ignore")
        clean = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw)
        lines = [l.strip() for l in re.split(r"[\r\n]+", clean) if l.strip()]
        for line in lines:
            if "%" in line:
                if line != self.last_progress:
                    self.last_progress = line
                    self.last_change = time.monotonic()
                self.progress.setText(line)
            elif line not in ("pulling manifest",) and not line.startswith("pulling manifest"):
                self.log.append(line[-300:])

    def _check_stall(self):
        import time
        from PySide6.QtCore import QProcess
        if self.stage != "pull" or self.proc.state() == QProcess.NotRunning:
            return
        if time.monotonic() - self.last_change > 120 and self.restarts < 20:
            self.restarts += 1
            self.log.append(f"No download progress for 2 min - restarting the pull (resumes), attempt {self.restarts}.")
            self.stage = "restart"
            self.proc.kill()

    def _on_finished(self, *_):
        if self.stage == "restart":
            self.pull(resume=True)
            return
        if self.stage == "download":
            self._run_installer()
            return
        self.watchdog.stop()
        self.stage = None
        self.log.append("-- finished --")
        self.refresh()

    @staticmethod
    def ollama_exe():
        import shutil as sh
        cand = [sh.which("ollama"), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")]
        return next((c for c in cand if c and os.path.exists(c)), None)

    def refresh(self):
        exe = self.ollama_exe()
        models = []
        if exe:
            import subprocess
            try:
                out = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=20).stdout
                models = [l.split()[0] for l in out.splitlines()[1:] if l.strip()]
            except Exception:
                pass
        self.installed_models = models
        self.state.setText(f"Ollama: {'installed' if exe else 'not installed'}   |   models on this PC: {', '.join(models) or 'none'}")
        self.b_pull.setEnabled(bool(exe))
        self.b_use.setEnabled(bool(models))

    INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"

    def _installer_path(self):
        import tempfile
        return os.path.join(tempfile.gettempdir(), "OllamaSetup.exe")

    def install(self):
        """Download the official signed installer with curl (resumable), then run it silently (per-user, no admin)."""
        self.log.append("Downloading the Ollama installer (~1-2 GB, resumable)...")
        self.stage = "download"
        self.proc.start("curl.exe", ["-L", "-C", "-", "--retry", "20", "--retry-delay", "3", "-o",
                                     self._installer_path(), self.INSTALLER_URL])

    def _run_installer(self):
        path = self._installer_path()
        if not os.path.exists(path) or os.path.getsize(path) < 50_000_000:
            self.stage = None
            self.log.append("Download failed. Install manually from https://ollama.com/download, then press Refresh.")
            return
        self.log.append("Running the Ollama installer silently...")
        self.stage = "install"
        self.proc.start(path, ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"])

    def pull(self, resume=False):
        tag = self.model.currentData()
        if not resume:
            self.restarts = 0
            self.log.append(f"Downloading {tag} ...")
        import time
        self.stage = "pull"
        self.last_change = time.monotonic()
        self.watchdog.start()
        self.proc.start(self.ollama_exe(), ["pull", tag])

    def use(self):
        tag = self.model.currentData()
        if tag not in self.installed_models:
            tag = self.installed_models[0]
        settings["ai_provider"] = "local"
        settings["local_model"] = tag
        settings.save()
        self.accept()


class ExtendedReportDialog(QDialog):
    """AI-written extended report (APA or AIAA).

    Non-modal and persistent: Close only hides the window - a report being written keeps going in the background and
    the window can be reopened from View > Extended Report. Cancel stops the job (a request already sent to the AI
    finishes on its own and its answer is discarded)."""

    # (log-message prefix, stage label) - progress advances when the pipeline logs these messages
    STAGES = [("Rendering figures", "1/4 Rendering figures"),
              ("Searching Crossref", "2/4 Searching literature"),
              ("Asking", "3/4 AI writing the narrative"),
              ("Report written", "4/4 Done")]

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.stage = "Idle"
        self.setWindowTitle("Extended report (AI-written)")
        self.setModal(False)
        self.resize(720, 580)
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.style = QComboBox()
        self.style.addItems(["AIAA", "APA 7"])
        f.addRow("Format", self.style)
        self.title = QLineEdit()
        self.title.setPlaceholderText("leave blank to let the AI propose a title")
        self.authors = QLineEdit("Propulsion Team")
        self.affil = QLineEdit("University Rocketry Team")
        f.addRow("Title", self.title)
        f.addRow("Authors", self.authors)
        f.addRow("Affiliation", self.affil)
        self.lit = QCheckBox("Search Crossref and NASA NTRS for references (needs internet)")
        self.lit.setChecked(True)
        self.blue = QCheckBox("Show AI-written text in blue (team rule; untick for final submission)")
        self.blue.setChecked(True)
        f.addRow("", self.lit)
        f.addRow("", self.blue)
        lay.addLayout(f)
        self.ai_label = QLabel()
        self.ai_label.setWordWrap(True)
        lay.addWidget(self.ai_label)
        self.log = QTextBrowser()
        lay.addWidget(self.log)
        from PySide6.QtWidgets import QProgressBar
        self.progress = QProgressBar()
        self.progress.setRange(0, len(self.STAGES))
        self.progress.setValue(0)
        self.progress.setFormat("Idle")
        lay.addWidget(self.progress)
        self.state = QLabel("Ready.")
        lay.addWidget(self.state)
        row = QHBoxLayout()
        self.go = QPushButton("Write report")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.generate)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setToolTip("Stop writing this report")
        self.cancel_button.clicked.connect(self.cancel)
        self.cancel_button.setEnabled(False)
        self.open_button = QPushButton("Open last report")
        self.open_button.clicked.connect(self.open_last)
        self.open_button.setEnabled(False)
        self.download_button = QPushButton("Download (PDF / Word)...")
        self.download_button.clicked.connect(self.download)
        self.download_button.setEnabled(False)
        plain = QPushButton("Data-only report (no AI)")
        plain.clicked.connect(self.plain)
        close = QPushButton("Close")
        close.setToolTip("Hide this window; a report in progress keeps running (View > Extended Report to reopen)")
        close.clicked.connect(self.hide)
        for b in (self.go, self.cancel_button, self.open_button, self.download_button, plain):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(close)
        lay.addLayout(row)
        self.path = None
        self.busy = False
        self.job = 0                  # incremented on every start/cancel; stale results are ignored
        self.cancel_event = None
        self.started = 0.0
        from PySide6.QtCore import QTimer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.refresh()

    # ---- window behaviour ----------------------------------------------------------------
    def refresh(self):
        self.ai_label.setText(f"AI: {self.app.assistant.status()}<br><i>The AI writes the narrative only. Numbers, "
                              "tables, figures, notes and references come from PropSuite; only retrieved references "
                              "can be cited.</i>")

    def showEvent(self, event):
        self.refresh()
        super().showEvent(event)

    def reject(self):                 # Esc / window X: hide, never stop the job
        self.hide()

    def _log(self, msg):
        self.log.append(msg)
        for i, (prefix, label) in enumerate(self.STAGES):
            if msg.startswith(prefix):
                self._set_stage(i + 1, label)

    def _set_stage(self, number, label):
        self.stage = label
        if number == 3 and self.busy:            # AI step has no measurable progress: busy animation
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, len(self.STAGES))
            self.progress.setValue(number)
        self.progress.setFormat(label)

    def elapsed(self):
        import time
        return time.monotonic() - self.started

    def _tick(self):
        text = f"{self.stage} - {self.elapsed():.0f} s elapsed (Close keeps it running; Cancel stops it)"
        self.state.setText(text)
        self.app.report_progress(f"AI report: {self.stage}, {self.elapsed():.0f} s")

    def _set_busy(self, busy):
        self.busy = busy
        self.go.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        if busy:
            self.timer.start(1000)
            self._tick()
        else:
            self.timer.stop()
        self.app.report_state_changed(busy)

    # ---- actions -----------------------------------------------------------------------------
    def generate(self):
        import tempfile
        import threading
        from ..reports import ai_report
        from .worker import run_async
        if self.busy:
            return
        style = "APA" if self.style.currentText().startswith("APA") else "AIAA"
        path = os.path.join(tempfile.mkdtemp(prefix="propsuite_"), f"PropSuite_extended_{style}.pdf")
        session, assistant = self.app.session, self.app.assistant
        use_literature = self.lit.isChecked()
        try:
            ai_report._check_provider(assistant)
            import time
            self.started = time.monotonic()
            figures, tabs = ai_report.prepare_report(session, log=self._log)
        except Exception as exc:
            self._log(f"<span style='color:#c0392b'>{exc}</span>")
            return
        self.job += 1
        job = self.job
        cancel = self.cancel_event = threading.Event()
        self._set_busy(True)
        self._log("Working in the background - you can close this window and keep using PropSuite.")

        def work(log):
            def checked_log(message):         # cooperative cancel between steps
                if cancel.is_set():
                    raise RuntimeError("cancelled")
                log(message)
            result = ai_report.compose_report(session, assistant, figures, tabs, style, use_literature, checked_log)
            if cancel.is_set():
                raise RuntimeError("cancelled")
            return result

        def done(result):
            if job != self.job:
                return                        # cancelled: discard
            self._set_busy(False)
            doc, refs = result
            try:
                self.path = ai_report.finish_report(session, path, assistant, figures, tabs, doc, refs, style,
                                                    self.title.text(), self.authors.text(), self.affil.text(),
                                                    self.blue.isChecked(), log=self._log)
            except Exception as exc:
                self._log(f"<span style='color:#c0392b'>{exc}</span>")
                self._end_state(f"Failed after {self.elapsed():.0f} s")
                return
            self.open_button.setEnabled(True)
            self.download_button.setEnabled(True)
            self._set_stage(4, f"Done in {self.elapsed():.0f} s")
            self.state.setText(f"Done in {self.elapsed():.0f} s: {self.path}")
            self.app.report_finished(self.path, style, visible=self.isVisible())
            if self.isVisible():
                self.open_last()

        def failed(message):
            if job != self.job:
                return
            self._set_busy(False)
            self._log(f"<span style='color:#c0392b'>{message}</span>")
            self._end_state(f"Failed after {self.elapsed():.0f} s")

        run_async(work, on_done=done, on_error=failed,
                  on_message=lambda m: self._log(m) if job == self.job else None)

    def _end_state(self, text):
        self.progress.setRange(0, len(self.STAGES))
        self.progress.setValue(0)
        self.progress.setFormat(text)
        self.stage = text
        self.state.setText(text + ".")

    def cancel(self):
        if not self.busy:
            return
        if self.cancel_event is not None:
            self.cancel_event.set()
        self.job += 1                          # any late result from the old job is ignored
        self._set_busy(False)
        self._log("<i>Cancelled. A request already sent to the AI finishes on its own and is discarded.</i>")
        self._end_state(f"Cancelled after {self.elapsed():.0f} s")

    def _docx_maker(self):
        from ..reports import ai_report
        pdf = self.path
        return lambda target: ai_report.save_as_docx(pdf, target)

    def _default_name(self):
        style = "APA" if "_APA" in os.path.basename(self.path or "") else "AIAA"
        return f"PropSuite_extended_report_{style}"

    def open_last(self):
        if self.path and os.path.exists(self.path):
            style = "APA 7" if "_APA" in os.path.basename(self.path) else "AIAA"
            viewer = ReportViewer(self.app, self.path, f"Extended report ({style})", self._docx_maker(), self._default_name())
            viewer.setAttribute(Qt.WA_DeleteOnClose)
            self.viewers = [v for v in getattr(self, "viewers", []) if v.isVisible()] + [viewer]
            viewer.show()

    def download(self):
        if self.path and os.path.exists(self.path):
            download_report(self, self.path, self._docx_maker(), self._default_name())

    def plain(self):
        self.app.view_report("extended")


class ImportProjectDialog(QDialog):
    """Choose which parts of another project to import into the current one."""

    def __init__(self, parent, other, name):
        from ..core.project import project_contents
        super().__init__(parent)
        self.setWindowTitle(f"Import from {name}")
        self.resize(560, 360)
        c = project_contents(other)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>Import from {name}</b> into the current project. Nothing in the current project "
                             "is removed; imported flights get new ids."))
        self.boxes = {}
        rows = [("motor", f"Motor design: {c['motor']}" if c["motor"] else "Motor design (none in file)", bool(c["motor"]), False),
                ("flights", f"Flight logs ({len(c['flights'])}): " + ", ".join(c["flights"])[:120], bool(c["flights"]), True),
                ("openrocket", f"OpenRocket design: {c['openrocket']}" if c["openrocket"] else "OpenRocket design (none in file)",
                 bool(c["openrocket"]), False),
                ("inputs", f"Vehicle, criteria and model inputs ({c['inputs']} entered values)", c["inputs"] > 0, False),
                ("notes", f"Notes ({c['notes']})", c["notes"] > 0, True),
                ("faults", f"Fault what-if cases ({c['faults']})", c["faults"] > 0, False)]
        for key, label, available, default in rows:
            box = QCheckBox(label)
            box.setEnabled(available)
            box.setChecked(available and default)
            self.boxes[key] = box
            lay.addWidget(box)
        lay.addWidget(QLabel("<i>Motor and OpenRocket design replace the current ones when ticked.</i>"))
        self.overwrite = QCheckBox("Imported inputs overwrite values I entered (otherwise they only fill placeholders)")
        lay.addWidget(self.overwrite)
        lay.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Import")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def parts(self):
        return {k for k, b in self.boxes.items() if b.isChecked()}


class PluginsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Plugins and developer guide")
        self.resize(1000, 640)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        t = QTableWidget(0, 4)
        t.setHorizontalHeaderLabels(["Kind", "Name", "Title", "Module"])
        t.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        for kind in ("grain", "importer", "fault", "model", "gui_page"):
            for e in registry.entries(kind):
                r = t.rowCount()
                t.insertRow(r)
                for c, v in enumerate((kind, e.name, e.meta.get("title", ""), getattr(e.obj, "__module__", ""))):
                    t.setItem(r, c, QTableWidgetItem(str(v)))
        tabs.addTab(t, "Registered plugins")
        guide = QTextBrowser()
        guide.setHtml(DEV_GUIDE)
        tabs.addTab(guide, "Developer guide")
        lay.addWidget(tabs)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class AddinsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Add-ins")
        self.resize(640, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Add-in folder: <code>{settings['addins_dir']}</code><br>"
                             "Each .py file that registers plugins is loaded at start-up when enabled. Restart to apply."))
        self.list = QListWidget()
        lay.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in (("Install add-in...", self.install), ("Open folder", self.open_folder)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.populate()

    def populate(self):
        self.list.clear()
        enabled = settings.get("enabled_addins") or []
        for f in sorted(os.listdir(settings["addins_dir"])):
            if f.endswith(".py"):
                it = QListWidgetItem(f)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if (not enabled or f in enabled) else Qt.Unchecked)
                self.list.addItem(it)

    def install(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add-in", "", "Python (*.py)")
        if path:
            shutil.copy(path, settings["addins_dir"])
            self.populate()

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(settings["addins_dir"]))

    def save(self):
        settings["enabled_addins"] = [self.list.item(i).text() for i in range(self.list.count())
                                      if self.list.item(i).checkState() == Qt.Checked]
        settings.save()
        self.accept()


class AISuggestDialog(QDialog):
    """Review AI-proposed assumption values; only checked rows are applied (as source 'ai')."""

    def __init__(self, parent, group, spec, proposals, store):
        super().__init__(parent)
        self.setWindowTitle(f"AI proposals for {group}")
        self.resize(900, 420)
        self.group, self.proposals, self.store = group, proposals, store
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Nothing changes until you accept. Accepted values are recorded with source 'ai' "
                             "(see the tooltip and the report's source column)."))
        self.t = QTableWidget(0, 5)
        self.t.setHorizontalHeaderLabels(["Apply", "Parameter", "Current", "AI value", "Rationale"])
        self.t.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        labels = {s[0]: (s[1], s[3]) for s in spec}
        for name, (value, why) in proposals.items():
            r = self.t.rowCount()
            self.t.insertRow(r)
            chk = QTableWidgetItem()
            chk.setCheckState(Qt.Checked)
            self.t.setItem(r, 0, chk)
            lab, unit = labels[name]
            self.t.setItem(r, 1, QTableWidgetItem(f"{lab} [{unit}]"))
            self.t.setItem(r, 2, QTableWidgetItem(fmt(store.get(f"{group}.{name}"))))
            self.t.setItem(r, 3, QTableWidgetItem(fmt(value)))
            self.t.setItem(r, 4, QTableWidgetItem(why))
            self.t.item(r, 1).setData(Qt.UserRole, name)
        lay.addWidget(self.t)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Accept checked")
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def apply(self):
        for r in range(self.t.rowCount()):
            if self.t.item(r, 0).checkState() == Qt.Checked:
                name = self.t.item(r, 1).data(Qt.UserRole)
                value, why = self.proposals[name]
                cur = self.store.get(f"{self.group}.{name}")
                if isinstance(cur, (int, float)) and not isinstance(cur, bool):
                    try:
                        value = float(value)
                    except (TypeError, ValueError):
                        continue
                self.store.set(f"{self.group}.{name}", value, "ai", why)
        self.accept()


def _exports_dir():
    folder = settings.get("last_export_dir") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "exports")
    os.makedirs(folder, exist_ok=True)
    return folder


def download_report(parent, pdf_path, docx_maker=None, default_name="PropSuite_report"):
    """Ask PDF or Word, then where to save. docx_maker(path) writes the Word version (None = PDF only)."""
    box = QMessageBox(parent)
    box.setWindowTitle("Download report")
    box.setText("Save the report as:")
    pdf_button = box.addButton("PDF (.pdf)", QMessageBox.AcceptRole)
    word_button = box.addButton("Word (.docx)", QMessageBox.AcceptRole)
    word_button.setEnabled(docx_maker is not None)
    if docx_maker is None:
        word_button.setToolTip("Word is available for reports created in this session")
    box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(pdf_button)
    box.exec()
    clicked = box.clickedButton()
    if clicked not in (pdf_button, word_button):
        return None
    ext, filt = (".pdf", "PDF (*.pdf)") if clicked is pdf_button else (".docx", "Word document (*.docx)")
    path, _ = QFileDialog.getSaveFileName(parent, "Download report", os.path.join(_exports_dir(), default_name + ext), filt)
    if not path:
        return None
    if not path.lower().endswith(ext):
        path += ext
    from PySide6.QtWidgets import QApplication
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        if ext == ".pdf":
            shutil.copy(pdf_path, path)
        else:
            docx_maker(path)
    except Exception as exc:
        QApplication.restoreOverrideCursor()
        QMessageBox.warning(parent, "Download report", f"Could not save {path}:\n{exc}")
        return None
    QApplication.restoreOverrideCursor()
    settings["last_export_dir"] = os.path.dirname(path)
    settings.save()
    box = QMessageBox(parent)
    box.setWindowTitle("Download report")
    box.setText(f"Saved:\n{path}")
    open_button = box.addButton("Open", QMessageBox.ActionRole)
    folder_button = box.addButton("Show folder", QMessageBox.ActionRole)
    box.addButton(QMessageBox.Ok)
    box.exec()
    if box.clickedButton() is open_button:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    elif box.clickedButton() is folder_button:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
    return path


class ReportViewer(QDialog):
    def __init__(self, parent, pdf_path, title, docx_maker=None, default_name=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1000, 1000)
        self.pdf_path = pdf_path
        self.docx_maker = docx_maker
        self.default_name = default_name or os.path.splitext(os.path.basename(pdf_path))[0]
        lay = QVBoxLayout(self)
        try:
            from PySide6.QtPdf import QPdfDocument
            from PySide6.QtPdfWidgets import QPdfView
            self.doc = QPdfDocument(self)
            self.doc.load(pdf_path)
            view = QPdfView(self)
            view.setDocument(self.doc)
            view.setPageMode(QPdfView.PageMode.MultiPage)
            view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            lay.addWidget(view)
        except Exception as exc:
            lay.addWidget(QLabel(f"PDF viewer unavailable ({exc}). File: {pdf_path}"))
        row = QHBoxLayout()
        download = QPushButton("Download report (PDF / Word)...")
        download.setObjectName("primary")
        download.clicked.connect(self.save_as)
        ext = QPushButton("Open in system viewer")
        ext.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(pdf_path)))
        row.addWidget(download)
        row.addWidget(ext)
        row.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)

    def save_as(self):
        download_report(self, self.pdf_path, self.docx_maker, self.default_name)
