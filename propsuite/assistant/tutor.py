"""AI assistant / tutor (provider-agnostic): Claude (Anthropic), Grok (xAI) or the offline tutor.

Rules enforced here and in the system prompt:
  * The assistant NEVER changes inputs. Change requests get an explanation plus a navigation tag
    [[goto:<anchor>]] that the GUI turns into a "Take me there" link.
  * Assumption proposals (suggest_assumptions) are returned to the GUI, shown for review and only
    applied when the user accepts them; accepted values are marked source = "ai" (blue).
  * Numbers come from the session context, never from model arithmetic.
Keys: Help > Preferences (stored per user, not in projects) or ANTHROPIC_API_KEY / XAI_API_KEY.
"""
from __future__ import annotations

import difflib
import json
import math
import os
import re
import urllib.error
import urllib.request

from ..core.registry import registry
from ..core.settings import settings

HERE = os.path.dirname(os.path.abspath(__file__))
KNOWLEDGE = open(os.path.join(HERE, "knowledge.md"), encoding="utf8").read()
GOTO = re.compile(r"\[\[goto:([\w.\-]+)\]\]")

TOPICS = {
    "kn": (["kn", "burn area", "surface area"],
           "Kn is burning surface area divided by throat area [Eq. 9]. Pressure follows P = (Kn rho a c*)^(1/(1-n)) "
           "[Eq. 12], so a 10% Kn change gives about 10%/(1-n) pressure change."),
    "burn rate": (["burn rate", "burn-rate", "exponent", "temperature", "cold", "hot"],
                  "Burn rate r = a P^n [Eq. 4]. Propellant temperature changes a by about sigma_p per kelvin "
                  "(0.1-0.3 %/K for AP composites): a cold motor burns longer with lower pressure."),
    "c*": (["c*", "cstar", "characteristic velocity", "combustion efficiency"],
           "c* = sqrt(RT)/Gamma [Eq. 2] measures combustion performance; a c* efficiency eta is equivalent to T_eff = eta^2 T [Eq. 13]."),
    "nozzle": (["cf", "thrust coefficient", "nozzle", "expansion"],
               "C_F [Eq. 16-19] = momentum term with the (2/(k+1))^((k+1)/(k-1)) factor + pressure term (Pe-Pa)Ae/(At Pc); F = C_F At Pc [Eq. 20]."),
    "transient": (["transient", "ignition", "tail-off", "tailoff", "blow-down"],
                  "The transient model integrates d(m_gas)/dt = generation - nozzle flow [Eq. 11] to capture ignition rise and tail-off."),
    "saturation": (["saturat", "clipped", "accelerometer", "4 g"],
                   "A constant accelerometer reading during boost means saturation. FLIGHT02 sits at 29.4 m/s^2 = 4 g - 1 g "
                   "(BNO055 fusion mode). The assessment therefore derives impulse from the Kalman velocity instead."),
    "assessment": (["assessment", "pass", "fail", "predicted", "how close", "scorecard", "as-built", "as built"],
                   "The assessment corrects the prediction for as-built grains, propellant temperature and site conditions, "
                   "then compares impulse, burn time, average thrust, burnout velocity and apogee with the flight against your tolerances."),
    "drag": (["drag", "cd", "coast"],
             "In coast, thrust is zero so D/m = -(a_axial + g cos theta); with speed and density this gives Cd*A/m directly."),
    "kalman": (["kalman", "filter", "smooth"],
               "The Kalman filter uses IMU vertical acceleration as input and baro altitude as measurement; an RTS smoother then runs backwards."),
    "vibration": (["vibration", "acoustic", "mode", "resonance", "noise"],
                  "The vibration page overlays chamber acoustic modes (1L, 1T, 1R) on rocket bending/axial and case ring modes; "
                  "red marks show coincidences within the band where resonance is possible."),
}
CHANGE_VERBS = ("change", "set ", "modify", "increase", "decrease", "make the", "update", "edit", "raise", "lower", "reduce")


def _extract_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else None


class _NotOllama(Exception):
    """The local endpoint is OpenAI-compatible but not Ollama."""


class Assistant:
    def __init__(self):
        self.history: list[dict] = []
        self.nav_targets: dict[str, str] = {}      # anchor -> label (filled by the GUI)

    # ---------------------------------------------------------------- provider plumbing
    PROVIDER_LABELS = {"offline": "Offline tutor (built in, no AI model)",
                       "openrouter": "OpenRouter - free cloud models (free key, recommended)",
                       "gemini": "Google Gemini - free tier (free key)",
                       "claude": "Claude (paid Anthropic key)",
                       "grok": "Grok (paid xAI key)",
                       "local": "Local AI on this PC - Ollama (advanced, needs a strong GPU)"}
    PREFER = {"openrouter": ("openrouter/free",), "claude": ("sonnet", "opus"), "grok": ("grok-4", "grok"), "gemini": ("3.5-flash", "flash-lite", "flash", "pro"),
              "local": ("qwen3", "gpt-oss", "llama3", "gemma")}

    MODEL_KEYS = {"claude": "claude_model", "grok": "grok_model", "gemini": "gemini_model", "local": "local_model",
                  "openrouter": "openrouter_model"}

    @property
    def provider(self):
        return settings.get("ai_provider", "offline")

    def status(self) -> str:
        p = self.provider
        if p == "offline":
            return "Offline tutor (no AI model selected - Help > Preferences)"
        if p == "local":
            return f"local - model {self.model(p) or '?'} at {settings.get('local_url')}"
        key = settings.api_key(p)
        return f"{p} - model {self.model(p) or '?'} - key {'set' if key else 'MISSING'}"

    def model(self, provider):
        return settings.get(self.MODEL_KEYS.get(provider, ""), "")

    def _endpoint(self, provider):
        if provider == "claude":
            return "https://api.anthropic.com/v1"
        if provider == "grok":
            return "https://api.x.ai/v1"
        if provider == "gemini":
            return "https://generativelanguage.googleapis.com/v1beta/openai"
        if provider == "openrouter":
            return "https://openrouter.ai/api/v1"
        return settings.get("local_url", "http://localhost:11434/v1").rstrip("/")

    def _request(self, provider, path, body=None, timeout=180):
        key = settings.api_key(provider)
        if provider in ("claude", "grok", "gemini", "openrouter") and not key:
            raise RuntimeError("No API key. Enter it in Help > Preferences or set the environment variable.")
        url = self._endpoint(provider) + path
        if provider == "claude":
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        else:
            headers = {"content-type": "application/json"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            if provider == "openrouter":
                headers["HTTP-Referer"] = "https://github.com/liberty-rocketry/propsuite"
                headers["X-Title"] = "PropSuite"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
        try:
            return json.load(urllib.request.urlopen(req, timeout=timeout))
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="ignore")[:400]
            raise RuntimeError(f"HTTP {e.code}: {detail}") from None
        except urllib.error.URLError as e:
            if provider == "local":
                raise RuntimeError("Local AI is not running. Start Ollama or use Help > Preferences > Set up free local AI.") from None
            raise RuntimeError(str(e.reason)) from None

    def list_models(self, provider) -> list[str]:
        data = self._request(provider, "/models", timeout=30)
        ids = [m.get("id") for m in data.get("data", []) if m.get("id")]
        if provider == "openrouter":          # hundreds of models: offer the free router and the free variants
            ids = ["openrouter/free"] + sorted(i for i in ids if i.endswith(":free"))
        if provider == "gemini":              # chat models only, without the "models/" prefix; newest first
            ids = sorted({i.removeprefix("models/") for i in ids if "gemini" in i and "embedding" not in i}, reverse=True)
        return ids

    def test_connection(self, provider):
        """-> (ok, message, models)"""
        try:
            models = self.list_models(provider)
            if provider == "openrouter":       # /models is public; check the key with a 1-token request
                self._request(provider, "/chat/completions", {"model": self.model(provider) or "openrouter/free",
                                                              "max_tokens": 1,
                                                              "messages": [{"role": "user", "content": "ping"}]}, timeout=60)
        except Exception as exc:
            return False, str(exc), []
        return True, f"Connected: {len(models)} models available.", models

    def _ensure_model(self, p):
        model = self.model(p)
        if not model:
            models = self.list_models(p)
            model = next((m for k in self.PREFER.get(p, ()) for m in models if k in m), models[0] if models else "")
            settings[self.MODEL_KEYS[p]] = model
            settings.save()
        return model

    def _chat(self, system, messages, max_tokens=1500, images=None):
        """messages: [{"role","content": str}]; images: [(png_bytes, caption)] attached to the last user message."""
        import base64
        p = self.provider
        model = self._ensure_model(p)
        msgs = [dict(m) for m in messages]
        if images:
            text = msgs[-1]["content"]
            if p == "claude":
                blocks = []
                for png, cap in images:
                    blocks.append({"type": "text", "text": f"Figure: {cap}"})
                    blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                               "data": base64.b64encode(png).decode()}})
                msgs[-1]["content"] = blocks + [{"type": "text", "text": text}]
            else:
                blocks = []
                for png, cap in images:
                    blocks.append({"type": "text", "text": f"Figure: {cap}"})
                    blocks.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}})
                msgs[-1]["content"] = blocks + [{"type": "text", "text": text}]
        if p == "local":
            try:
                return self._ollama_chat(model, system, messages, max_tokens, images)
            except _NotOllama:
                pass                      # another OpenAI-compatible local server (LM Studio, llama.cpp...)
        try:
            if p == "claude":
                data = self._request(p, "/messages", {"model": model, "max_tokens": max_tokens, "system": system, "messages": msgs})
                return "".join(b.get("text", "") for b in data.get("content", []))
            return self._openai_chat(p, model, system, msgs, max_tokens)
        except RuntimeError as exc:
            if images and ("image" in str(exc).lower() or "HTTP 400" in str(exc)):
                return self._chat(system, messages, max_tokens, images=None)     # model without vision
            raise

    def _openai_chat(self, p, model, system, msgs, max_tokens):
        """OpenAI-compatible chat that never returns None.

        OpenRouter's free router picks a different model per request; some 'thinking' models spend the whole token
        budget on hidden reasoning and return content=null, and provider errors can arrive inside a 200 response.
        Empty answers are retried (the router usually picks another model) before a clear error is raised."""
        body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}] + msgs}
        if p == "openrouter":
            body["reasoning"] = {"effort": "low", "exclude": True}    # keep the budget for the actual answer
        attempts = 3 if p == "openrouter" else 1
        problems = []
        for attempt in range(attempts):
            data = self._request(p, "/chat/completions", body)
            if data.get("error"):
                err = data["error"]
                problems.append(f"{data.get('model', model)}: {err.get('message', err) if isinstance(err, dict) else err}")
                continue
            choice = (data.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            content = message.get("content")
            if isinstance(content, list):                            # some providers return content blocks
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            if content and content.strip():
                self.last_model_used = data.get("model", model)
                return content
            reason = choice.get("finish_reason") or "no finish reason"
            problems.append(f"{data.get('model', model)}: empty answer ({reason})")
            if reason == "length":
                body["max_tokens"] = int(body["max_tokens"] * 1.5)
        raise RuntimeError("The AI returned no text after " + f"{attempts} attempt(s): " + "; ".join(problems)
                           + (". The free router picks a different model each time - try again, or choose a specific "
                              "':free' model in Help > Preferences." if p == "openrouter" else ""))

    def _ollama_chat(self, model, system, messages, max_tokens, images):
        """Native Ollama /api/chat so the context window can be sized to the prompt.
        Ollama's OpenAI-compatible endpoint uses the server default (often 4096 tokens) and silently truncates."""
        import base64
        base = settings.get("local_url", "http://localhost:11434/v1").rstrip("/")
        base = base[:-3] if base.endswith("/v1") else base
        msgs = [{"role": "system", "content": system}] + [{"role": m["role"], "content": m["content"]} for m in messages]
        if images:
            captions = "\n".join(f"Image {i + 1}: {cap}" for i, (_, cap) in enumerate(images))
            msgs[-1]["content"] = captions + "\n\n" + msgs[-1]["content"]
            msgs[-1]["images"] = [base64.b64encode(png).decode() for png, _ in images]
        chars = sum(len(m["content"]) for m in msgs)
        tokens_needed = chars // 3 + 300 * len(images or []) + max_tokens + 512
        num_ctx = int(min(int(settings.get("local_max_context", 16384)), max(8192, 2 ** math.ceil(math.log2(tokens_needed)))))
        body = {"model": model, "messages": msgs, "stream": False,
                "options": {"num_ctx": num_ctx, "num_predict": max_tokens, "temperature": 0.3}}
        req = urllib.request.Request(base + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json"}, method="POST")
        try:
            data = json.load(urllib.request.urlopen(req, timeout=900))
        except urllib.error.HTTPError as e:
            if e.code == 404 and b"model" not in e.read()[:200]:
                raise _NotOllama() from None
            raise RuntimeError(f"Local AI HTTP {e.code}") from None
        except urllib.error.URLError:
            raise RuntimeError("Local AI is not running. Start Ollama or use Help > Preferences > Set up free local AI.") from None
        if images and data.get("error"):
            return self._ollama_chat(model, system, messages, max_tokens, None)
        return data.get("message", {}).get("content", "")

    # ---------------------------------------------------------------- prompts
    def system_prompt(self, session, lean=None) -> str:
        """lean=True (default for local models) keeps the prompt inside a small context window."""
        from .context import key_facts, session_context
        if lean is None:
            lean = self.provider == "local"
        if lean:
            facts = "\n".join("- " + f for f in key_facts(session))
            return (KNOWLEDGE + "\n## Navigation anchors (use [[goto:anchor]])\n" + json.dumps(self.nav_targets)
                    + "\n## Key facts of the current session\n" + facts
                    + "\n## Current session (truncated)\n" + json.dumps(session_context(session), default=str)[:8000])
        models = {e.name: {"title": e.meta.get("title"), "params": e.meta.get("params")} for e in registry.entries("model")}
        faults = {e.name: e.meta.get("title") for e in registry.entries("fault")}
        return (KNOWLEDGE
                + "\n\n## Registered models\n" + json.dumps(models, default=str)
                + "\n## Registered faults\n" + json.dumps(faults)
                + "\n## Navigation anchors (use [[goto:anchor]])\n" + json.dumps(self.nav_targets)
                + "\n## Current session\n" + json.dumps(session_context(session), default=str)[:30000])

    # ---------------------------------------------------------------- public API
    def ask(self, question: str, session) -> str:
        if self.provider == "offline":
            return self.offline(question, session)
        change = self.is_change_request(question)
        prompt = question
        if change:
            prompt += ("\n\n[PropSuite rule: you cannot change any input and must not claim that you did. Explain the "
                       "expected effect of this change and tell the user where to make it.]")
        msgs = self.history[-10:] + [{"role": "user", "content": prompt}]
        try:
            answer = self._chat(self.system_prompt(session), msgs)
        except Exception as exc:
            return (f"**{self.provider} unavailable:** {exc}\n\nFalling back to the offline tutor:\n\n"
                    + self.offline(question, session))
        if change:
            answer = self.enforce_no_edit(question, answer)
        self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
        return answer

    CHANGE_RE = re.compile(r"^\W*(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?"
                           r"(?:change|set|modify|increase|decrease|update|edit|raise|lower|reduce|make|adjust|replace|"
                           r"double|halve|switch|use)\b", re.I)
    CLAIM_RE = re.compile(r"\b(?:i(?:'|\u2019)ve|i have|i(?:'|\u2019)ll|i will|i)\s+(?:now\s+)?(?:updated|changed|set|modified|"
                          r"adjusted|increased|decreased|applied|edited|update|change|modify)\b|\bis now\b|"
                          r"\bupdated (?:the )?(?:session|value|data|input)", re.I)

    def is_change_request(self, question: str) -> bool:
        return bool(self.CHANGE_RE.search(question.strip()))

    def enforce_no_edit(self, question: str, answer: str) -> str:
        """The model may never claim to have edited anything; always offer the deterministic Take-me-there link."""
        anchor = self.best_anchor(question)
        if self.CLAIM_RE.search(answer):
            answer = ("I can't change inputs - every value stays under your control, and nothing has been changed. "
                      "Make the change on the page, then re-run it (Ctrl+R) to see the effect.")
        if anchor and "[[goto:" not in answer:
            answer += f"\n\nThe setting is here: [[goto:{anchor}]]"
        return answer

    def review_page(self, page_title, page_context, session, images=None) -> str:
        """AI-written observations for a page (stored as a blue AI note by the GUI)."""
        if self.provider == "offline":
            raise RuntimeError("AI review needs an AI provider (Help > Preferences): local, Gemini, Claude or Grok.")
        from .context import key_facts
        facts = "\n".join("- " + f for f in key_facts(session))
        ask = (f"Review the page '{page_title}'.\n\nKEY FACTS (authoritative; quote numbers and directions exactly):\n{facts}\n\n"
               f"Page data: {json.dumps(page_context, default=str)[:6000 if self.provider == 'local' else 12000]}.\n\n"
               "Write 3-6 short, technically specific observations for the propulsion team: what the results mean, "
               "anything suspicious, which inputs are still placeholders, and one recommended next step. "
               "Plain text bullet lines starting with '- '. Use only numbers from the key facts or data; never compute "
               "new numbers and never compare quantities with different units.")
        return self._chat(self.system_prompt(session), [{"role": "user", "content": ask}], max_tokens=900, images=images).strip()

    def suggest_assumptions(self, group, spec, session) -> dict:
        """Ask the AI for values of an assumption group. Returns {name: (value, rationale)} - NOT applied."""
        if self.provider == "offline":
            raise RuntimeError("Assumption proposals need an AI provider (Help > Preferences).")
        ask = (f"Propose values for the assumption group '{group}'. Parameters (name, label, current value, unit): "
               f"{json.dumps(spec, default=str)}. Use the units given. Base the values on the session context and "
               "typical ranges, and give a short technical rationale with your uncertainty. Reply ONLY with JSON: "
               '{"<name>": {"value": <number or string>, "rationale": "<text>"}, ...}')
        text = self._chat(self.system_prompt(session), [{"role": "user", "content": ask}], max_tokens=1800)
        data = _extract_json(text) or {}
        names = {s[0] for s in spec}
        return {k: (v.get("value"), v.get("rationale", "")) for k, v in data.items() if k in names and isinstance(v, dict)}

    # ---------------------------------------------------------------- offline tutor
    def best_anchor(self, question, min_score=1.2):
        q = question.lower()
        best, score = None, 0.0
        for anchor, label in self.nav_targets.items():
            words = set(re.findall(r"[a-z]+", (label + " " + anchor.replace(".", " ").replace("_", " ")).lower()))
            hits = sum(1 for w in words if len(w) > 2 and w in q)
            s = hits + difflib.SequenceMatcher(None, q, label.lower()).ratio()
            if s > score:
                best, score = anchor, s
        return best if score >= min_score else None

    def offline(self, question, session) -> str:
        q = question.lower()
        if any(v in q for v in CHANGE_VERBS):
            anchor = self.best_anchor(question)
            msg = "I can't change inputs - every value stays under your control."
            if anchor:
                msg += f" The setting is here: [[goto:{anchor}]]"
            return msg
        out = [text for words, text in TOPICS.values() if any(re.search(r"(?<![a-z])" + re.escape(w), q) for w in words)]
        if not out:
            out = ["Offline tutor topics: " + ", ".join(TOPICS) + ". Connect Claude or Grok in Help > Preferences for full answers."]
        if session.assessment is not None and any(w in q for w in ("pass", "fail", "assessment", "how close", "predict")):
            a = session.assessment
            out.append("Current verdict: " + a.verdict + ". " + "; ".join(
                f"{m.name} {m.deviation_pct:+.1f}% ({m.status})" for m in a.metrics if m.status != "N/A"))
        anchor = self.best_anchor(question, min_score=2.3)
        if anchor:
            out.append(f"Related setting: [[goto:{anchor}]]")
        return "\n\n".join(out[:4])
