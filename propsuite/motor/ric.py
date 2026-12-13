"""openMotor .ric files: full import (every grain type, all config keys, tabular propellants) and export.

Reads with PyYAML when installed, otherwise with a small YAML-subset parser that understands
openMotor's block and flow styles and its !!python tags.
"""
from __future__ import annotations

import os
import re

from .grains import Grain
from .motor import OM_CONFIG_DEFAULTS, Motor, SimConfig
from .nozzle import Nozzle
from .propellant import Propellant


# ------------------------------------------------------------------------------------- YAML subset
def _scalar(text):
    t = text.strip()
    if t.startswith("!!"):
        parts = t.split(None, 1)
        t = parts[1] if len(parts) > 1 else ""
    if t in ("", "~", "null"):
        return None
    if t in ("true", "True"):
        return True
    if t in ("false", "False"):
        return False
    if (t[0] == t[-1]) and t[0] in "'\"" and len(t) > 1:
        return t[1:-1]
    if t.startswith("{") or t.startswith("["):
        return _flow(t)
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        return t


def _split_top(s):
    out, depth, cur, q = [], 0, "", None
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def _flow(t):
    t = t.strip()
    inner = t[1:-1]
    if t.startswith("["):
        return [_scalar(x) for x in _split_top(inner)]
    d = {}
    for part in _split_top(inner):
        k, _, v = part.partition(":")
        d[k.strip()] = _scalar(v)
    return d


def yaml_subset_load(text: str):
    lines = []
    for raw in text.replace("\t", "  ").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        lines.append((len(raw) - len(raw.lstrip(" ")), raw.strip()))
    # join multi-line flow collections
    merged, buf, ind, depth = [], "", 0, 0
    for i, s in lines:
        if depth > 0:
            buf += " " + s
        else:
            buf, ind = s, i
        depth = buf.count("{") + buf.count("[") - buf.count("}") - buf.count("]")
        if depth <= 0:
            merged.append((ind, buf))
            depth = 0
    pos = 0

    def parse_block(indent):
        nonlocal pos
        if pos >= len(merged):
            return None
        ind, s = merged[pos]
        if s.startswith("- ") or s == "-":
            result = []
            while pos < len(merged) and merged[pos][0] == ind and (merged[pos][1].startswith("- ") or merged[pos][1] == "-"):
                item = merged[pos][1][1:].strip()
                pos += 1
                if not item:
                    result.append(parse_block(ind + 1))
                elif re.match(r"^[\w\- ]+:(\s|$)", item) and not item.startswith("{"):
                    # mapping that starts on the dash line
                    merged.insert(pos, (ind + 2, item))
                    result.append(parse_map(ind + 2))
                else:
                    result.append(_scalar(item))
            return result
        return parse_map(ind)

    def parse_map(ind):
        nonlocal pos
        d = {}
        while pos < len(merged) and merged[pos][0] == ind and not merged[pos][1].startswith("- "):
            s = merged[pos][1]
            key, _, rest = s.partition(":")
            pos += 1
            rest = rest.strip()
            if rest and not (rest.startswith("!!") and len(rest.split()) == 1):
                d[key.strip()] = _scalar(rest)
            else:
                if pos < len(merged) and (merged[pos][0] > ind or (merged[pos][0] == ind and merged[pos][1].startswith("- "))):
                    d[key.strip()] = parse_block(merged[pos][0])
                else:
                    d[key.strip()] = None
        return d

    return parse_block(merged[0][0]) if merged else {}


def load_ric_dict(path: str) -> dict:
    text = open(path, encoding="utf8").read()
    try:
        import yaml

        class _Loader(yaml.SafeLoader):
            pass
        _Loader.add_multi_constructor("tag:yaml.org,2002:python/", lambda loader, suffix, node: None)
        doc = yaml.load(text, Loader=_Loader)
    except ImportError:
        doc = yaml_subset_load(text)
    if not isinstance(doc, dict) or "data" not in doc:
        raise ValueError(f"{os.path.basename(path)} is not an openMotor motor file (no 'data' section)")
    return doc["data"]


_load_dict = load_ric_dict      # backwards compatibility


# ------------------------------------------------------------------------------------- dict <-> Motor
def motor_from_dict(d: dict, name: str = "motor") -> Motor:
    grains = [Grain(g["type"], g.get("properties") or {}) for g in d.get("grains", [])]
    nz = d.get("nozzle") or {}
    nozzle = Nozzle(throat=nz["throat"], exit=nz["exit"], efficiency=nz.get("efficiency", 1.0),
                    div_angle=nz.get("divAngle", 15.0), conv_angle=nz.get("convAngle", 45.0),
                    throat_length=nz.get("throatLength", 0.0), slag_coeff=nz.get("slagCoeff") or 0.0,
                    erosion_coeff=nz.get("erosionCoeff") or 0.0)
    c = dict(d.get("config") or {})
    known = {"timestep", "ambPressure", "igniterPressure", "burnoutWebThres", "burnoutThrustThres", "maxPressure",
             "maxMassFlux", "minPortThroat"}
    extra = dict(OM_CONFIG_DEFAULTS)
    extra.update({k: v for k, v in c.items() if k not in known})
    cfg = SimConfig(timestep=c.get("timestep", 0.03), amb_pressure=c.get("ambPressure", 101325.0),
                    igniter_pressure=c.get("igniterPressure", 1.5e6), burnout_web_thres=c.get("burnoutWebThres", 2.54e-5),
                    burnout_thrust_thres=c.get("burnoutThrustThres", 0.1), max_pressure=c.get("maxPressure", 1.03425e7),
                    max_mass_flux=c.get("maxMassFlux", 1406.47), min_port_throat=c.get("minPortThroat", 2.0), extra=extra)
    if d.get("propellant") is None:
        raise ValueError("The motor file has no propellant set.")
    return Motor(Propellant.from_dict(d["propellant"]), grains, nozzle, cfg, name=name)


def load_ric(path: str) -> Motor:
    return motor_from_dict(load_ric_dict(path), name=os.path.splitext(os.path.basename(path))[0])


def motor_to_dict(m: Motor) -> dict:
    cfg = m.config.to_om()
    cfg.pop("igniterPressure", None)
    return {"config": cfg, "nozzle": m.nozzle.to_dict(), "grains": [g.to_dict() for g in m.grains],
            "propellant": m.propellant.to_dict()}


def save_ric(m: Motor, path: str) -> str:
    """Write an openMotor 0.6-compatible .ric file."""
    def dump(obj, ind=0):
        sp = " " * ind
        out = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (dict, list)) and v:
                    out.append(f"{sp}{k}:")
                    out.extend(dump(v, ind + 2))
                else:
                    out.append(f"{sp}{k}: {fmt(v)}")
        elif isinstance(obj, list):
            for v in obj:
                if isinstance(v, dict):
                    sub = dump(v, ind + 2)
                    out.append(f"{sp}- {sub[0].strip()}")
                    out.extend(sub[1:])
                elif isinstance(v, list):
                    out.append(f"{sp}- {fmt(v)}")
                else:
                    out.append(f"{sp}- {fmt(v)}")
        return out

    def fmt(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return repr(float(v)) if isinstance(v, float) else str(v)
        if isinstance(v, list):
            return "[" + ", ".join(fmt(x) for x in v) + "]"
        if v is None:
            return "null"
        s = str(v)
        return f"'{s}'" if (":" in s or s.strip() != s or s == "") else s

    lines = ["data:"] + dump(motor_to_dict(m), 2)
    lines += ["type: !!python/object/apply:uilib.fileIO.fileTypes", "- 3", "version: !!python/tuple", "- 0", "- 6", "- 2"]
    with open(path, "w", encoding="utf8") as f:
        f.write("\n".join(lines) + "\n")
    return path
