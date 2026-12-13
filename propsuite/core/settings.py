"""Per-user settings (NOT saved in project files): units, AI provider/key/model, add-in folder.

Stored in %APPDATA%/PropSuite/settings.json (or ~/.propsuite/settings.json).
API keys can alternatively come from the environment variables ANTHROPIC_API_KEY / XAI_API_KEY.
"""
from __future__ import annotations

import json
import os


def settings_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, "PropSuite")
    os.makedirs(d, exist_ok=True)
    return d


DEFAULTS = {
    "units": "SI",                    # display only: "SI" or "Imperial"; files and solvers are always SI
    "theme": "light",                 # light | dark
    "ai_provider": "offline",         # offline | openrouter | local | gemini | claude | grok
    "openrouter_model": "openrouter/free",
    "claude_model": "",
    "grok_model": "",
    "gemini_model": "",
    "local_model": "",
    "local_url": "http://localhost:11434/v1",
    "local_max_context": 16384,          # tokens; larger needs more GPU/RAM (32768 needs ~16 GB free)
    "anthropic_api_key": "",
    "xai_api_key": "",
    "gemini_api_key": "",
    "openrouter_api_key": "",
    "addins_dir": "",
    "enabled_addins": [],
}


class Settings(dict):
    path = None

    @classmethod
    def load(cls) -> "Settings":
        s = cls(DEFAULTS)
        s.path = os.path.join(settings_dir(), "settings.json")
        if os.path.exists(s.path):
            try:
                s.update(json.load(open(s.path, encoding="utf8")))
            except Exception:
                pass
        if not s["addins_dir"]:
            s["addins_dir"] = os.path.join(settings_dir(), "addins")
        os.makedirs(s["addins_dir"], exist_ok=True)
        return s

    def save(self):
        with open(self.path, "w", encoding="utf8") as f:
            json.dump(dict(self), f, indent=2)

    def api_key(self, provider: str) -> str:
        if provider == "claude":
            return self.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY", "")
        if provider == "grok":
            return self.get("xai_api_key") or os.environ.get("XAI_API_KEY", "")
        if provider == "openrouter":
            return self.get("openrouter_api_key") or os.environ.get("OPENROUTER_API_KEY", "")
        if provider == "gemini":
            return self.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")
        return ""


settings = Settings.load()
