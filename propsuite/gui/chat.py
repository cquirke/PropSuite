"""Chat widget used by the floating "Ask AI" window and the Tutor page.

AI answers may contain [[goto:anchor]] tags; they are rendered as "Take me there" links that
navigate to the page and flash the field. The assistant itself never changes any value.
"""
from __future__ import annotations

import html
import re
import time

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from .worker import run_async

GOTO = re.compile(r"\[\[goto:([\w.\-]+)\]\]")


def render(text, nav_targets):
    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)

    def link(m):
        anchor = m.group(1)
        lab = nav_targets.get(anchor, anchor)
        return (f'<a href="goto:{anchor}" style="background:#1f5fa8;color:white;text-decoration:none;'
                f'padding:2px 6px;border-radius:3px;">&#10148; Take me there: {html.escape(lab)}</a>')
    out = GOTO.sub(link, out)
    return out.replace("\n", "<br>")


class ChatWidget(QWidget):
    def __init__(self, app, quick_questions=()):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.status = QLabel()
        self.status.setObjectName("subtitle")
        lay.addWidget(self.status)
        if quick_questions:
            row = QHBoxLayout()
            for q in quick_questions:
                b = QPushButton(q)
                b.clicked.connect(lambda _=False, q=q: self.ask(q))
                row.addWidget(b)
            lay.addLayout(row)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._link)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask about the motor, the flight, an assumption... (the AI cannot change inputs)")
        self.input.returnPressed.connect(lambda: self.ask(self.input.text()))
        self.placeholder = self.input.placeholderText()
        self.send = send = QPushButton("Send")
        send.setObjectName("primary")
        send.clicked.connect(lambda: self.ask(self.input.text()))
        row.addWidget(self.input)
        row.addWidget(send)
        self.pending = False
        self.started = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        lay.addLayout(row)
        self.refresh_status()

    def refresh_status(self):
        self.status.setText("AI: " + self.app.assistant.status())

    def ask(self, q):
        q = q.strip()
        if not q or self.pending:
            return
        self.input.clear()
        self.view.append(f"<p><b>You:</b> {html.escape(q)}</p>")
        assistant, session = self.app.assistant, self.app.session
        if assistant.provider == "offline":          # instant, no thread needed
            self._show(assistant.ask(q, session))
            return
        self.pending = True
        self.send.setEnabled(False)
        self.input.setPlaceholderText("AI is thinking... you can keep working")
        self.started = time.monotonic()
        self.timer.start(1000)
        self._tick()
        run_async(lambda log: assistant.ask(q, session), on_done=self._show, on_error=self._error)

    def _tick(self):
        self.status.setText(f"AI: {self.app.assistant.status()}  -  thinking {time.monotonic() - self.started:.0f} s")

    def _finish(self):
        self.pending = False
        self.timer.stop()
        self.send.setEnabled(True)
        self.input.setPlaceholderText(self.placeholder)
        self.refresh_status()

    def _show(self, ans):
        who = "AI" if self.app.assistant.provider != "offline" else "Tutor (offline)"
        self.view.append(f"<p><b>{who}:</b> {render(ans, self.app.assistant.nav_targets)}</p><hr>")
        self._finish()

    def _error(self, message):
        self.view.append(f"<p style='color:#c0392b'><b>AI error:</b> {html.escape(message)}</p><hr>")
        self._finish()

    def _link(self, url: QUrl):
        s = url.toString()
        if s.startswith("goto:"):
            self.app.navigate(s[5:])
