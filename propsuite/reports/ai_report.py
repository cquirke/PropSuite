"""AI-written extended report in APA 7 or AIAA style.

Division of labour (keeps the report trustworthy):
  * PropSuite code  - every number, table, figure, the assumption list (with sources), team notes and the
                      reference list (real documents retrieved from Crossref / NASA NTRS + software refs).
  * the AI          - the narrative only (abstract, introduction, methods, results, discussion, conclusions,
                      figure captions), written after reading the data, notes, assumptions, figures (images)
                      and the abstracts of the retrieved references. It may cite only those references.
AI-written text is shown in blue when highlight_ai=True (team rule: AI = blue, user = black).
"""
from __future__ import annotations

import base64
import datetime as _dt
import html
import io
import json
import re

import matplotlib as mpl
import numpy as np

from .. import __version__
from ..assistant.context import session_context
from ..assistant.knowledge_loader import KNOWLEDGE
from ..core.assumptions import NOTE_COLORS
from . import literature as lit

AI_BLUE = NOTE_COLORS["light"]["ai"]
LIGHT = {"figure.facecolor": "white", "axes.facecolor": "white", "axes.edgecolor": "black", "axes.labelcolor": "black",
         "text.color": "black", "xtick.color": "black", "ytick.color": "black", "grid.color": "#b0b0b0",
         "legend.facecolor": "white", "savefig.facecolor": "white"}


# ------------------------------------------------------------------------------------ figures
def collect_figures(session):
    from ..core import registry
    from ..flight import assessment_plots as ap
    from ..flight import plots as fplots
    from ..gui_figures import motor_figure
    figs = []
    with mpl.rc_context(LIGHT):
        if session.sim is not None:
            figs.append(("motor", "Simulated thrust, chamber pressure and Kn of the motor", motor_figure(session)))
        for rec in session.flights:
            a = rec.assessment
            if a is not None:
                figs.append((f"score_{rec.id}", f"Propulsion scorecard for flight {rec.label}", ap.scorecard(a)))
                figs.append((f"thrust_{rec.id}", f"Predicted vs flight-derived thrust, flight {rec.label}", ap.thrust_compare(a)))
                figs.append((f"traj_{rec.id}", f"Predicted vs measured altitude and velocity, flight {rec.label}",
                             ap.trajectory_compare(a, rec.analysis)))
        if sum(1 for r in session.flights if r.assessment is not None) > 1:
            figs.append(("compare", "Flight-to-flight comparison of deviations", ap.compare_flights(session.flights)))
        if session.analysis is not None:
            figs.append(("overview", "Flight log overview: altitude, velocity and acceleration with detected events",
                         fplots.overview(session.flight, session.analysis)))
        for e in registry.entries("model"):
            if e.name in session.model_results:
                res = e.obj(session, **session.assumptions.group(e.name))
                session.model_results[e.name] = res
                figs.append((f"model_{e.name}", res.title, res.figures[0]))
    out = []
    for fid, seed, fig in figs:
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=140, facecolor="white")
        out.append({"id": fid, "seed": seed, "png": buf.getvalue()})
    return out


# ------------------------------------------------------------------------------------ data tables
def _f(v, nd=4):
    try:
        v = float(v)
        return "-" if not np.isfinite(v) else f"{v:.{nd}g}"
    except (TypeError, ValueError):
        return html.escape(str(v))


def tables(session):
    t = {}
    rows = []
    for rec in session.flights:
        if rec.assessment is None:
            continue
        for m in rec.assessment.metrics:
            rows.append([rec.id, f"{m.name} ({m.unit})", _f(m.predicted), _f(m.measured),
                         "-" if not np.isfinite(m.deviation_pct) else f"{m.deviation_pct:+.1f}%",
                         f"&plusmn;{m.tolerance_pct:g}%", m.status])
    if rows:
        t["assessment"] = ("Flight-versus-prediction metrics",
                           ["Flight", "Metric", "Predicted", "Measured", "Deviation", "Tolerance", "Status"], rows)
    if session.sim is not None:
        t["motor"] = ("Simulated motor performance", ["Quantity", "Value"],
                      [[k.replace("_", " "), _f(v)] for k, v in session.sim.summary().items()])
    t["assumptions"] = ("Inputs and assumptions with their source", ["Input", "Value", "Unit", "Source"],
                        [[html.escape(a.label), _f(a.value), html.escape(a.unit), a.source]
                         for a in session.assumptions.items.values()])
    for name, res in session.model_results.items():
        if not name.startswith("_"):
            t[f"model_{name}"] = (res.title + " results", ["Quantity", "Value"],
                                  [[html.escape(str(k)), _f(v)] for k, v in res.table.items()])
    return t


# ------------------------------------------------------------------------------------ AI prompt
SCHEMA = """Return ONLY a JSON object:
{"title": str, "abstract": str (150-250 words, no citations), "keywords": [str],
 "sections": [{"heading": str, "paragraphs": [str], "figures": [figure ids], "tables": [table ids],
               "subsections": [{"heading": str, "paragraphs": [str], "figures": [figure ids], "tables": [table ids]}]}],
 "figure_captions": {figure id: str}, "acknowledgments": str}
Sections, in order: Introduction; Methods (motor model, flight-data processing, assessment method, engineering
models); Results; Discussion (including assumptions, placeholders, uncertainty and limitations); Conclusions and
Recommendations. Cite references ONLY with their ids in square brackets, e.g. [R3] or [S1], and only where that
reference's title or abstract supports the specific sentence; at most 2 ids per sentence; paragraphs without a
citation are fine. Do not invent references, numbers or results. Notes with source "ai" are earlier AI drafts, not
evidence: do not repeat their claims unless the KEY FACTS support them. Do not write a nomenclature. Every number you write must appear in the provided data. Clearly distinguish
measured data, user inputs, AI-proposed values and placeholders (sources are given). Place every figure and
table id exactly once."""


def _ai_json(assistant, session, figures, refs, tabs, style, log):
    ctx = session_context(session)
    local = assistant.provider == "local"            # small context window: lean prompt, fewer refs and images
    ctx_chars, abstract_chars = (14000, 220) if local else (45000, 400)
    if local:
        refs = refs[:14]
        figures = figures[:4]
    ref_list = [{"id": r["id"], "authors": [f for f, _ in r["authors"]][:4], "year": r["year"], "title": r["title"],
                 "venue": r.get("container", ""), "abstract": r.get("abstract", "")[:abstract_chars]} for r in refs]
    from ..assistant.context import key_facts
    facts = "\n".join("- " + f for f in key_facts(session))
    ask = (f"Write the extended engineering report for this PropSuite project in {style} style.\n\n"
           f"KEY FACTS (authoritative; quote numbers and directions exactly, never compute new numbers):\n{facts}\n\n"
           f"PROJECT DATA (numbers with provenance):\n{json.dumps(ctx, default=str)[:ctx_chars]}\n\n"
           f"FIGURES (images attached, ids and descriptions): {json.dumps([{'id': f['id'], 'description': f['seed']} for f in figures])}\n\n"
           f"TABLES (inserted by software, ids): {json.dumps({k: v[0] for k, v in tabs.items()})}\n\n"
           f"REFERENCES you may cite: {json.dumps(ref_list)[:20000]}\n\n{SCHEMA}")
    images = [(f["png"], f"{f['id']}: {f['seed']}") for f in figures]
    log(f"Asking {assistant.provider} ({assistant.model(assistant.provider)}) to write the report...")
    system = (KNOWLEDGE + "\nYou write engineering reports. You never change inputs.") if local else assistant.system_prompt(session)
    text = assistant._chat(system, [{"role": "user", "content": ask}], max_tokens=4000 if local else 8000, images=images)
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise RuntimeError("The AI did not return a report (no JSON found). Try again or pick another model.")
    try:
        doc = json.loads(m.group(0))
    except json.JSONDecodeError:
        doc = json.loads(_repair_json(m.group(0)))
    if not isinstance(doc, dict) or not doc.get("sections"):
        raise RuntimeError("The AI's answer had no report sections. Try again or pick another model.")
    return doc


def _repair_json(raw):
    """Common small-model JSON faults: trailing commas and raw newlines inside strings."""
    fixed = re.sub(r",\s*([}\]])", r"\1", raw)
    out, in_string, escape = [], False, False
    for ch in fixed:
        if in_string and ch == "\n":
            out.append("\\n")
            continue
        out.append(ch)
        if escape:
            escape = False
        elif ch == "\\":
            escape = True
        elif ch == '"':
            in_string = not in_string
    return "".join(out)



# Nomenclature is written by software (a small model mislabels symbols); only symbols PropSuite uses.
NOMENCLATURE = [("A_b", "propellant burning surface area, m^2"), ("A_t", "nozzle throat area, m^2"),
                ("a, n", "burn-rate coefficient and pressure exponent, r = a P^n"), ("c*", "characteristic velocity, m/s"),
                ("C_D", "drag coefficient"), ("C_F", "thrust coefficient"), ("F", "thrust, N"),
                ("I_sp", "specific impulse, s"), ("I_t", "total impulse, N s"), ("k", "ratio of specific heats"),
                ("Kn", "burning-area to throat-area ratio, A_b/A_t"), ("P_c", "chamber pressure, Pa"),
                ("r", "propellant burn rate, m/s"), ("T_p", "propellant temperature, K"),
                ("sigma_p", "burn-rate temperature sensitivity, 1/K"), ("eta", "c* (combustion) efficiency")]

_CITE_GROUP = r"\[(?:[RS]\d+\s*,?\s*)+\]"



def _sub(text):
    """HTML subscripts/superscripts for symbols written as A_b, m^2, sigma_p, eta."""
    out = html.escape(text)
    out = re.sub(r"\bsigma_p\b", "&sigma;<sub>p</sub>", out)
    out = re.sub(r"\beta\b", "&eta;", out)
    out = re.sub(r"([A-Za-z])_([A-Za-z]+)", r"\1<sub>\2</sub>", out)
    return re.sub(r"\^(\d+|n)", r"<sup>\1</sup>", out)

def _strip_cites(text):
    return re.sub(r"\s*" + _CITE_GROUP + r"(?:\s*,?\s*" + _CITE_GROUP + r")*", "", text or "").strip()


def _tidy_cites(text, max_ids=3):
    """Merge runs like '[R1], [R2], [R3]' into one group and keep at most max_ids distinct ids per group.
    Bracketed figure/table ids ('[assessment]') and bare numbers ('[1]-[8]') written by the model are not citations."""
    text = re.sub(r"\s*\[[a-z][a-z0-9_:.\- ]*\]", "", text or "")
    text = re.sub(r"\[(\d+)\]", r"\1", text)
    def merge(m):
        ids = []
        for i in re.findall(r"[RS]\d+", m.group(0)):
            if i not in ids:
                ids.append(i)
        return "[" + ", ".join(ids[:max_ids]) + "]"
    return re.sub(_CITE_GROUP + r"(?:\s*,?\s*" + _CITE_GROUP + r")*", merge, text or "")

# ------------------------------------------------------------------------------------ HTML typesetting
def _cite(text, refs_by_id, style, order):
    def repl(m):
        ids = [x.strip() for x in m.group(1).split(",")]
        ok = [i for i in ids if i in refs_by_id]
        if not ok:
            return ""
        if style == "AIAA":
            nums = []
            for i in ok:
                if i not in order:
                    order.append(i)
                nums.append(str(order.index(i) + 1))
            return "[" + ", ".join(nums) + "]"
        for i in ok:
            if i not in order:
                order.append(i)
        return "(" + "; ".join(lit.apa_intext(refs_by_id[i]) for i in ok) + ")"
    return re.sub(r"\[((?:[RS]\d+\s*,?\s*)+)\]", repl, html.escape(_tidy_cites(text), quote=False))


def render_html(doc, style, meta, figures, tabs, refs, session, highlight_ai):
    refs_by_id = {r["id"]: r for r in refs}
    order = []
    ai_open = f'<span style="color:{AI_BLUE}">' if highlight_ai else "<span>"
    serif = "Times New Roman"
    fig_no, tab_no = [0], [0]
    figs_by_id = {f["id"]: f for f in figures}
    caps = doc.get("figure_captions", {})
    body_size = "12pt" if style == "APA" else "10pt"
    lh = "200%" if style == "APA" else "115%"
    roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]

    def p(text):
        return (f'<p style="text-indent:0.5in; line-height:{lh}; margin:0;">{ai_open}{_cite(text, refs_by_id, style, order)}</span></p>'
                if style == "APA" else
                f'<p align="justify" style="text-indent:0.2in; line-height:{lh}; margin:0 0 4px 0;">{ai_open}{_cite(text, refs_by_id, style, order)}</span></p>')

    def figure(fid):
        f = figs_by_id.get(fid)
        if f is None:
            return ""
        fig_no[0] += 1
        cap = caps.get(fid) or f["seed"]
        img = f'<p align="center"><img src="{fid}.png" width="620"></p>'
        if style == "APA":
            return (f'<p style="margin-top:12px;"><b>Figure {fig_no[0]}</b></p><p><i>{ai_open}{html.escape(cap)}</span></i></p>{img}')
        return f'{img}<p align="center" style="font-size:9pt;"><b>Fig. {fig_no[0]}</b> {ai_open}{html.escape(cap)}</span></p>'

    def table(tid):
        if tid not in tabs:
            return ""
        tab_no[0] += 1
        title, head, rows = tabs.pop(tid)
        cells = "".join(f"<th>{h}</th>" for h in head)
        body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
        tab = (f'<table border="1" cellspacing="0" cellpadding="3" style="font-size:{"10pt" if style == "APA" else "8pt"}; '
               f'border-collapse:collapse;" width="100%"><tr>{cells}</tr>{body}</table>')
        if style == "APA":
            return f'<p style="margin-top:12px;"><b>Table {tab_no[0]}</b></p><p><i>{title}</i></p>{tab}'
        return f'<p align="center" style="font-size:9pt;"><b>Table {tab_no[0]}</b> {title}</p>{tab}'

    out = [f'<html><body style="font-family:\'{serif}\'; font-size:{body_size};">']
    title = html.escape(meta.get("user_title") or _strip_cites(doc.get("title")) or meta["title"])
    title_open = "<span>" if meta.get("user_title") else ai_open      # a title typed by the user is not AI text
    if style == "APA":
        out.append(f'<p align="center" style="margin-top:120px;"><b>{title_open}{title}</span></b></p><br>'
                   f'<p align="center">{html.escape(meta["authors"])}</p><p align="center">{html.escape(meta["affiliation"])}</p>'
                   f'<p align="center">{meta["date"]}</p>'
                   f'<p align="center" style="margin-top:60px; font-size:9pt; color:#555;">Generated with PropSuite {__version__}. '
                   f'{"Blue text was written by AI (" + meta["ai"] + "); black text, numbers, tables and references come from PropSuite and the team." if highlight_ai else "Narrative drafted with AI assistance (" + meta["ai"] + ")."}</p>'
                   f'<p style="page-break-before:always;" align="center"><b>Abstract</b></p>'
                   f'<p style="line-height:{lh};">{ai_open}{html.escape(_strip_cites(doc.get("abstract", "")))}</span></p>'
                   f'<p style="text-indent:0.5in;"><i>Keywords:</i> {ai_open}{html.escape(", ".join(doc.get("keywords", [])))}</span></p>'
                   f'<p style="page-break-before:always;" align="center"><b>{title}</b></p>')
    else:
        out.append(f'<p align="center" style="font-size:20pt;"><b>{title_open}{title}</span></b></p>'
                   f'<p align="center" style="font-size:12pt;">{html.escape(meta["authors"])}</p>'
                   f'<p align="center"><i>{html.escape(meta["affiliation"])}</i></p>'
                   f'<p align="center" style="font-size:8pt; color:#555;">PropSuite {__version__}, {meta["date"]}. '
                   f'{"Blue text written by AI (" + meta["ai"] + ")." if highlight_ai else "Narrative drafted with AI assistance (" + meta["ai"] + ")."}</p>'
                   f'<p align="justify" style="margin:10px 30px;"><b>{ai_open}{html.escape(_strip_cites(doc.get("abstract", "")))}</span></b></p>')
        out.append('<p align="center" style="margin-top:10px;"><b>Nomenclature</b></p><table cellpadding="1">')
        out += [f'<tr><td width="90"><i>{_sub(sym)}</i></td><td>=</td><td>{_sub(defn)}</td></tr>'
                for sym, defn in NOMENCLATURE]
        out.append("</table>")
    for si, sec in enumerate(doc.get("sections", [])):
        head = html.escape(sec.get("heading", ""))
        out.append(f'<p align="center" style="margin-top:14px;"><b>{head if style == "APA" else roman[si % 10] + ". " + head}</b></p>')
        out += [p(x) for x in sec.get("paragraphs", [])]
        out += [figure(x) for x in sec.get("figures", [])] + [table(x) for x in sec.get("tables", [])]
        for j, sub in enumerate(sec.get("subsections", []) or []):
            sh = html.escape(sub.get("heading", ""))
            out.append(f'<p style="margin-top:8px;"><b>{sh if style == "APA" else chr(65 + j) + ". " + sh}</b></p>')
            out += [p(x) for x in sub.get("paragraphs", [])]
            out += [figure(x) for x in sub.get("figures", [])] + [table(x) for x in sub.get("tables", [])]
    # anything the AI did not place
    remaining_figs = [f["id"] for f in figures if f["id"] not in "".join(out)]
    if remaining_figs or tabs:
        out.append(f'<p align="center" style="margin-top:14px;"><b>{"Appendix A" if style == "APA" else "Appendix A"}: Additional Figures and Tables</b></p>')
        out += [figure(x) for x in remaining_figs] + [table(x) for x in list(tabs)]
    if session.notes:
        out.append('<p align="center" style="margin-top:14px;"><b>Appendix B: Team and AI Notes</b></p>')
        for n in session.notes:
            col = NOTE_COLORS["light"]["ai" if n["source"] == "ai" else "user"]
            out.append(f'<p style="color:{col}; font-size:9pt;">[{html.escape(n["page"])}, {n.get("time", "")}, '
                       f'{"AI" if n["source"] == "ai" else "team"}] {html.escape(n["text"])}</p>')
    if doc.get("acknowledgments"):
        out.append(f'<p align="center" style="margin-top:14px;"><b>Acknowledgments</b></p><p>{ai_open}{html.escape(doc["acknowledgments"])}</span></p>')
    out.append(f'<p {"style=page-break-before:always;" if style == "APA" else ""} align="center" style="margin-top:14px;"><b>References</b></p>')
    if style == "AIAA":
        out += [f'<p style="font-size:9pt; margin:0 0 3px 0;">{lit.format_aiaa(refs_by_id[i], n + 1)}</p>' for n, i in enumerate(order)]
    else:
        cited = sorted((refs_by_id[i] for i in order), key=lambda r: (r["authors"][0][0].lower() if r["authors"] else "", r["year"]))
        out += [f'<p style="margin-left:0.5in; text-indent:-0.5in; line-height:{lh};">{lit.format_apa(r)}</p>' for r in cited]
    out.append("</body></html>")
    return "\n".join(out), order


def html_to_pdf(html_text, figures, path):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication, QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument
    from PySide6.QtCore import QMarginsF
    app = QGuiApplication.instance()
    if app is None:
        import sys
        app = QGuiApplication(sys.argv)          # headless use
    doc = QTextDocument()
    for f in figures:
        img = QImage()
        img.loadFromData(f["png"], "PNG")
        doc.addResource(QTextDocument.ImageResource, QUrl(f["id"] + ".png"), img)
    doc.setHtml(html_text)
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.Letter))
    writer.setPageMargins(QMarginsF(20, 20, 20, 20), QPageLayout.Millimeter)
    writer.setTitle("PropSuite extended report")
    doc.print_(writer)
    return path


BUNDLES: dict = {}        # pdf path -> structured content, used to save the same report as Word (.docx)


def save_as_docx(pdf_path, docx_path):
    """Word version of an AI report written in this session."""
    from .docx_report import write_ai_docx
    bundle = BUNDLES.get(pdf_path)
    if bundle is None:
        raise RuntimeError("The Word version is only available for AI reports written in this session.")
    return write_ai_docx(docx_path, bundle)


def _check_provider(assistant):
    if assistant.provider == "offline":
        raise RuntimeError("The AI-written extended report needs an AI provider (Help > Preferences): "
                           "OpenRouter (free), Gemini (free), local, Claude or Grok.")


def prepare_report(session, log=print):
    """GUI thread: render figures and build tables."""
    log("Rendering figures...")
    return collect_figures(session), tables(session)


def compose_report(session, assistant, figures, tabs, style="AIAA", use_literature=True, log=print):
    """Any thread (network only): literature search and the AI narrative. Returns (doc, refs)."""
    style = "APA" if style.upper().startswith("APA") else "AIAA"
    refs = lit.SOFTWARE_REFS
    if use_literature:
        log("Searching Crossref and NASA NTRS for references...")
        refs = lit.gather(session, log=log)
        log(f"{len(refs)} references retrieved.")
    return _ai_json(assistant, session, figures, refs, tabs, style, log), refs


def finish_report(session, path, assistant, figures, tabs, doc, refs, style="AIAA", title="", authors="",
                  affiliation="", highlight_ai=True, log=print):
    """GUI thread: typeset HTML and PDF."""
    style = "APA" if style.upper().startswith("APA") else "AIAA"
    meta = {"title": title or "Propulsion Assessment Report", "authors": authors or "Propulsion Team",
            "affiliation": affiliation or "University Rocketry Team", "date": _dt.date.today().strftime("%B %d, %Y"),
            "ai": f"{assistant.provider}: {assistant.model(assistant.provider)}", "user_title": title.strip()}
    html_text, cited = render_html(doc, style, meta, figures, dict(tabs), refs, session, highlight_ai)
    html_to_pdf(html_text, figures, path)
    BUNDLES[path] = {"doc": doc, "style": style, "meta": meta, "figures": figures, "tabs": dict(tabs), "refs": refs,
                     "session_notes": [dict(n) for n in session.notes], "highlight_ai": highlight_ai}
    with open(path[:-4] + ".html", "w", encoding="utf8") as fh:
        for f in figures:
            html_text = html_text.replace(f'src="{f["id"]}.png"', f'src="data:image/png;base64,{base64.b64encode(f["png"]).decode()}"')
        fh.write(html_text)
    log(f"Report written: {path} ({len(cited)} references cited)")
    return path


def write_extended_report(session, path, assistant, style="AIAA", title="", authors="", affiliation="",
                          highlight_ai=True, use_literature=True, log=print):
    """Synchronous convenience wrapper (scripts, tests)."""
    _check_provider(assistant)
    figures, tabs = prepare_report(session, log)
    doc, refs = compose_report(session, assistant, figures, tabs, style, use_literature, log)
    return finish_report(session, path, assistant, figures, tabs, doc, refs, style, title, authors, affiliation,
                         highlight_ai, log)
