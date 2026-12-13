"""Word (.docx) output for PropSuite reports (python-docx).

* DocxPages     - same interface as pdf_report._Pages, so the brief / data-only extended report can be written to
                  Word by the same export_report() code.
* write_ai_docx - Word version of the AI-written APA / AIAA report, built from the same structured content as the
                  PDF (narrative JSON, figures, tables, references); AI text stays blue when highlighted.
"""
from __future__ import annotations

import html
import io
import re

import numpy as np

from .. import __version__

BLUE = (0x1A, 0x5F, 0xD0)
GREY = (0x8A, 0x8F, 0x98)


def _docx():
    try:
        import docx  # noqa: F401
    except ImportError as exc:                     # pragma: no cover - dependency message
        raise RuntimeError("Word export needs python-docx:  pip install python-docx") from exc
    import docx
    return docx


def _fmt(v):
    if isinstance(v, (float, np.floating)):
        v = float(v)
        return "-" if not np.isfinite(v) else f"{v:.4g}"
    return str(v)


def _rgb(color):
    from docx.shared import RGBColor
    if isinstance(color, str):
        color = color.lstrip("#")
        return RGBColor(int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16))
    return RGBColor(*color)


def _base_document(font="Calibri", size=10.5, margins_in=1.0):
    docx = _docx()
    from docx.shared import Inches, Pt
    document = docx.Document()
    style = document.styles["Normal"]
    style.font.name = font
    style.font.size = Pt(size)
    for section in document.sections:
        section.left_margin = section.right_margin = Inches(margins_in)
        section.top_margin = section.bottom_margin = Inches(margins_in)
    return document


def _add_rich(paragraph, html_text, color=None, bold=False, italic=False, size=None):
    """Add text that may contain <i>, <b>, <sub>, <sup> tags (as produced by the HTML renderers)."""
    from docx.shared import Pt
    tokens = re.split(r"(<\/?(?:i|b|sub|sup)>)", html_text or "")
    state = {"i": italic, "b": bold, "sub": False, "sup": False}
    for tok in tokens:
        m = re.fullmatch(r"<(/?)(i|b|sub|sup)>", tok)
        if m:
            tag, closing = m.group(2), bool(m.group(1))
            base = {"i": italic, "b": bold}.get(tag, False)
            state[tag] = base if closing else True
            continue
        text = html.unescape(re.sub(r"<[^>]+>", "", tok))
        if not text:
            continue
        run = paragraph.add_run(text)
        run.italic = state["i"]
        run.bold = state["b"]
        run.font.subscript = state["sub"]
        run.font.superscript = state["sup"]
        if color is not None:
            run.font.color.rgb = _rgb(color)
        if size:
            run.font.size = Pt(size)
    return paragraph


def _table(document, header, rows, font_size=8.5):
    from docx.shared import Pt
    table = document.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, header):
        cell.text = ""
        run = cell.paragraphs[0].add_run(html.unescape(str(text)))
        run.bold = True
        run.font.size = Pt(font_size)
    for row in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, row):
            cell.text = ""
            run = cell.paragraphs[0].add_run(html.unescape(re.sub(r"<[^>]+>", "", _fmt(value))))
            run.font.size = Pt(font_size)
    return table


def _picture(document, png_bytes, width_in=6.3):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches
    document.add_picture(io.BytesIO(png_bytes), width=Inches(width_in))
    document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER


def _fig_png(fig, dpi=150):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", facecolor="white")
    return buf.getvalue()


# ------------------------------------------------------------------------------- data reports (brief / extended)
class DocxPages:
    """Drop-in replacement for pdf_report._Pages that writes a Word document."""

    def __init__(self, path, title):
        self.path = path
        self.title = title
        self.document = _base_document()
        self.first = True

    def text_page(self, heading, blocks):
        from docx.shared import Pt
        from ..core.assumptions import SOURCE_COLORS
        d = self.document
        d.add_heading(heading, level=0 if self.first else 1)
        self.first = False
        for kind, content in blocks:
            if kind == "h":
                d.add_heading(content, level=2)
            elif kind == "verdict":
                col = "#2e8b57" if content == "PASS" else ("#c0392b" if content == "FAIL" else "#b07d12")
                run = d.add_paragraph().add_run(f"Propulsion verdict: {content}")
                run.bold = True
                run.font.size = Pt(18)
                run.font.color.rgb = _rgb(col)
            elif kind == "p":
                d.add_paragraph(str(content))
            elif kind == "table":
                _table(d, ["Quantity", "Value"], [(k, v) for k, v in content.items()])
            elif kind == "metrics":
                rows = [(f"{m['metric']} ({m['unit']})", m["predicted"], m["measured"],
                         "-" if not np.isfinite(m["deviation_pct"]) else f"{m['deviation_pct']:+.1f}%",
                         f"+/-{m['tolerance_pct']:g}%", m["status"]) for m in content]
                _table(d, ["Metric", "Predicted", "Measured", "Deviation", "Tolerance", "Status"], rows)
            elif kind == "assumptions":
                table = _table(d, ["Input", "Value", "Unit", "Source"],
                               [(a.label, a.value, a.unit, a.source) for a in content])
                for row, a in zip(table.rows[1:], content):
                    for cell in row.cells:
                        for run in cell.paragraphs[0].runs:
                            run.font.color.rgb = _rgb(SOURCE_COLORS.get(a.source, "#000000"))
                            run.italic = a.source == "default"
            elif kind == "bullets":
                for item in content:
                    d.add_paragraph(str(item), style="List Bullet")

    def figure_page(self, heading, fig_src, caption=""):
        from docx.shared import Pt
        self.document.add_heading(heading, level=2)
        _picture(self.document, _fig_png(fig_src))
        if caption:
            run = self.document.add_paragraph().add_run(caption)
            run.italic = True
            run.font.size = Pt(8)

    def close(self):
        section = self.document.sections[0]
        section.footer.paragraphs[0].text = f"{self.title}  |  PropSuite {__version__}"
        self.document.save(self.path)


# ------------------------------------------------------------------------------- AI-written APA / AIAA report
def write_ai_docx(path, bundle):
    """bundle: dict(doc, style, meta, figures, tabs, refs, session_notes, highlight_ai) saved by ai_report."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from docx.shared import Pt
    from . import ai_report as ar
    from . import literature as lit
    from ..core.assumptions import NOTE_COLORS

    doc, style, meta = bundle["doc"], bundle["style"], bundle["meta"]
    figures, tabs, refs = bundle["figures"], dict(bundle["tabs"]), bundle["refs"]
    apa = style == "APA"
    ai_color = BLUE if bundle["highlight_ai"] else None
    refs_by_id = {r["id"]: r for r in refs}
    order = []
    d = _base_document("Times New Roman", 12 if apa else 10)
    normal = d.styles["Normal"].paragraph_format
    normal.line_spacing = 2.0 if apa else 1.15
    fig_no, tab_no = [0], [0]
    figs_by_id = {f["id"]: f for f in figures}
    caps = doc.get("figure_captions", {})
    placed = set()
    roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]

    def centered(text, bold=False, size=None, color=None, italic=False):
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_rich(p, text, color=color, bold=bold, size=size, italic=italic)
        return p

    def body(text):
        p = d.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(36 if apa else 14)
        if not apa:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _add_rich(p, html.unescape(ar._cite(text, refs_by_id, style, order)), color=ai_color)

    def figure(fid):
        f = figs_by_id.get(fid)
        if f is None or fid in placed:
            return
        placed.add(fid)
        fig_no[0] += 1
        cap = caps.get(fid) or f["seed"]
        if apa:
            d.add_paragraph().add_run(f"Figure {fig_no[0]}").bold = True
            _add_rich(d.add_paragraph(), html.escape(cap), color=ai_color, italic=True)
            _picture(d, f["png"])
        else:
            _picture(d, f["png"])
            p = centered(f"<b>Fig. {fig_no[0]}</b> ", size=9)
            _add_rich(p, html.escape(cap), color=ai_color, size=9)

    def table(tid):
        if tid not in tabs:
            return
        tab_no[0] += 1
        title, head, rows = tabs.pop(tid)
        if apa:
            d.add_paragraph().add_run(f"Table {tab_no[0]}").bold = True
            _add_rich(d.add_paragraph(), title, italic=True)
        else:
            centered(f"<b>Table {tab_no[0]}</b> {html.escape(title)}", size=9)
        _table(d, head, rows, font_size=9 if apa else 8)

    title = meta.get("user_title") or ar._strip_cites(doc.get("title")) or meta["title"]
    title_color = None if meta.get("user_title") else ai_color
    note = (f"Blue text was written by AI ({meta['ai']}); black text, numbers, tables and references come from "
            f"PropSuite and the team." if bundle["highlight_ai"] else f"Narrative drafted with AI assistance ({meta['ai']}).")
    if apa:
        for _ in range(4):
            d.add_paragraph()
        centered(html.escape(title), bold=True, color=title_color)
        centered(html.escape(meta["authors"]))
        centered(html.escape(meta["affiliation"]))
        centered(meta["date"])
        centered(f"Generated with PropSuite {__version__}. {html.escape(note)}", size=9, color=GREY)
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        centered("Abstract", bold=True)
        _add_rich(d.add_paragraph(), html.escape(ar._strip_cites(doc.get("abstract", ""))), color=ai_color)
        p = d.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(36)
        p.add_run("Keywords: ").italic = True
        _add_rich(p, html.escape(", ".join(doc.get("keywords", []))), color=ai_color)
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        centered(html.escape(title), bold=True, color=title_color)
    else:
        centered(html.escape(title), bold=True, size=20, color=title_color)
        centered(html.escape(meta["authors"]), size=12)
        centered(html.escape(meta["affiliation"]), italic=True)
        centered(f"PropSuite {__version__}, {meta['date']}. {html.escape(note)}", size=8, color=GREY)
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _add_rich(p, html.escape(ar._strip_cites(doc.get("abstract", ""))), color=ai_color, bold=True)
        centered("Nomenclature", bold=True)
        from docx.shared import Inches
        nom = d.add_table(rows=0, cols=2)
        nom.autofit = False
        for sym, defn in ar.NOMENCLATURE:
            cells = nom.add_row().cells
            cells[0].width, cells[1].width = Inches(0.9), Inches(5.6)
            for cell in cells:
                cell.paragraphs[0].paragraph_format.space_after = Pt(0)
                cell.paragraphs[0].paragraph_format.line_spacing = 1.0
            _add_rich(cells[0].paragraphs[0], ar._sub(sym), italic=True)
            _add_rich(cells[1].paragraphs[0], "= " + ar._sub(defn))

    for si, sec in enumerate(doc.get("sections", [])):
        head = sec.get("heading", "")
        centered(html.escape(head if apa else f"{roman[si % 10]}. {head}"), bold=True)
        for text in sec.get("paragraphs", []):
            body(text)
        for fid in sec.get("figures", []):
            figure(fid)
        for tid in sec.get("tables", []):
            table(tid)
        for j, sub in enumerate(sec.get("subsections", []) or []):
            sh = sub.get("heading", "")
            d.add_paragraph().add_run(sh if apa else f"{chr(65 + j)}. {sh}").bold = True
            for text in sub.get("paragraphs", []):
                body(text)
            for fid in sub.get("figures", []):
                figure(fid)
            for tid in sub.get("tables", []):
                table(tid)

    remaining = [f["id"] for f in figures if f["id"] not in placed]
    if remaining or tabs:
        centered("Appendix A: Additional Figures and Tables", bold=True)
        for fid in remaining:
            figure(fid)
        for tid in list(tabs):
            table(tid)
    notes = bundle.get("session_notes") or []
    if notes:
        centered("Appendix B: Team and AI Notes", bold=True)
        for n in notes:
            col = NOTE_COLORS["light"]["ai" if n["source"] == "ai" else "user"]
            p = d.add_paragraph()
            _add_rich(p, html.escape(f"[{n['page']}, {n.get('time', '')}, {'AI' if n['source'] == 'ai' else 'team'}] "
                                     f"{n['text']}"), color=col, size=9)
    if doc.get("acknowledgments"):
        centered("Acknowledgments", bold=True)
        _add_rich(d.add_paragraph(), html.escape(doc["acknowledgments"]), color=ai_color)
    if apa:
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    centered("References", bold=True)
    if style == "AIAA":
        for n, rid in enumerate(order):
            _add_rich(d.add_paragraph(), lit.format_aiaa(refs_by_id[rid], n + 1), size=9)
    else:
        cited = sorted((refs_by_id[i] for i in order),
                       key=lambda r: (r["authors"][0][0].lower() if r["authors"] else "", r["year"]))
        for r in cited:
            p = d.add_paragraph()
            p.paragraph_format.left_indent = Pt(36)
            p.paragraph_format.first_line_indent = Pt(-36)
            _add_rich(p, lit.format_apa(r))
    d.save(path)
    return path
