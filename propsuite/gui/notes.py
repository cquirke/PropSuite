"""Notes panel shown on every page.

Colour rule: notes written by a user are black (light theme) / near-white (dark theme);
notes written by the AI are blue. The AI only writes notes when asked (AI review button).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from ..core.assumptions import NOTE_COLORS
from ..core.settings import settings


class NotesPanel(QGroupBox):
    def __init__(self, app, page_name, title="Notes  (black = you, blue = AI)"):
        super().__init__(title)
        self.app, self.page_name = app, page_name
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setMinimumHeight(90)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Add a note for this page...")
        self.input.returnPressed.connect(self.add)
        add = QPushButton("Add")
        add.clicked.connect(self.add)
        ai = QPushButton("AI review")
        ai.setToolTip("Ask the AI to write observations about this page's results (shown in blue)")
        ai.clicked.connect(lambda: self.app.ai_review(self.page_name))
        rem = QPushButton("Delete")
        rem.clicked.connect(self.delete)
        for w in (self.input, add, ai, rem):
            row.addWidget(w)
        lay.addLayout(row)
        self.reload()

    def add(self):
        t = self.input.text().strip()
        if t:
            self.app.session.add_note(self.page_name, t, "user")
            self.input.clear()
            self.reload()
            self.app.mark_dirty()

    def delete(self):
        it = self.list.currentItem()
        if it is None:
            return
        n = it.data(Qt.UserRole)
        if n in self.app.session.notes:
            self.app.session.notes.remove(n)
        self.reload()
        self.app.mark_dirty()

    def reload(self):
        self.list.clear()
        colors = NOTE_COLORS["dark" if settings.get("theme") == "dark" else "light"]
        for n in self.app.session.page_notes(self.page_name):
            who = "AI" if n["source"] == "ai" else "You"
            it = QListWidgetItem(f"[{n.get('time', '')}] {who}: {n['text']}")
            it.setForeground(QColor(colors.get(n["source"], colors["user"])))
            it.setData(Qt.UserRole, n)
            self.list.addItem(it)
