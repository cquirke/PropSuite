"""Where file dialogs open: the folder the user last picked a file from, else their home folder."""
from __future__ import annotations

import os


def start_dir() -> str:
    from ..core.settings import settings
    folder = settings.get("last_open_dir", "")
    return folder if folder and os.path.isdir(folder) else os.path.expanduser("~")


def remember_dir(path: str) -> None:
    from ..core.settings import settings
    if path:
        settings["last_open_dir"] = os.path.dirname(path)
        settings.save()
