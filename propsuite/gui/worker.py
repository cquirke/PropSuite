"""Run slow work (AI requests, literature search) off the GUI thread so the window never freezes.

Usage:
    run_async(lambda log: assistant.ask(q, session), on_done=show_answer, on_error=show_error, on_message=log_line)

The callable receives a `log(str)` function that is safe to call from the worker thread. Callbacks run on the GUI
thread. Set PROPSUITE_SYNC_AI=1 (scripted runs and tests) to run synchronously instead.
"""
from __future__ import annotations

import os
import threading
import traceback

from PySide6.QtCore import QObject, Signal, Slot

_ACTIVE: set = set()          # keep bridges alive until their job finishes


class _Bridge(QObject):
    done = Signal(object)
    failed = Signal(str)
    message = Signal(str)

    def __init__(self, on_done, on_error, on_message):
        super().__init__()
        self._on_done, self._on_error, self._on_message = on_done, on_error, on_message
        # Connected to slots of an object that lives in the GUI thread -> queued delivery to the GUI thread.
        self.done.connect(self._deliver_done)
        self.failed.connect(self._deliver_error)
        self.message.connect(self._deliver_message)

    @Slot(object)
    def _deliver_done(self, result):
        _ACTIVE.discard(self)
        if self._on_done:
            self._on_done(result)

    @Slot(str)
    def _deliver_error(self, text):
        _ACTIVE.discard(self)
        if self._on_error:
            self._on_error(text)

    @Slot(str)
    def _deliver_message(self, text):
        if self._on_message:
            self._on_message(text)


def run_async(fn, on_done=None, on_error=None, on_message=None):
    if os.environ.get("PROPSUITE_SYNC_AI") == "1":
        log = on_message or (lambda _m: None)
        try:
            result = fn(log)
        except Exception as exc:
            if on_error:
                on_error(str(exc))
                return None
            raise
        if on_done:
            on_done(result)
        return None
    bridge = _Bridge(on_done, on_error, on_message)
    _ACTIVE.add(bridge)

    def target():
        try:
            result = fn(bridge.message.emit)
        except Exception as exc:
            if os.environ.get("PROPSUITE_RAISE"):
                traceback.print_exc()
            bridge.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            bridge.done.emit(result)

    threading.Thread(target=target, daemon=True, name="propsuite-ai").start()
    return bridge


def busy() -> bool:
    return bool(_ACTIVE)
