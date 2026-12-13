"""Literature retrieval for AI-written reports.

The AI may only cite references returned here, so every citation in a report is a real,
retrievable document: Crossref (journal articles, papers, books; DOI) and the NASA Technical
Reports Server (NTRS), plus fixed software references for the tools PropSuite uses.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from .. import __version__

UA = {"User-Agent": f"PropSuite/{__version__} (university rocketry team; mailto:propsuite@example.org)"}

SOFTWARE_REFS = [
    {"id": "S1", "type": "software", "authors": [("Reilley", "A.")], "year": "2024", "title": "openMotor (Version 0.6.2)",
     "container": "GitHub repository", "url": "https://github.com/reilleya/openMotor"},
    {"id": "S2", "type": "thesis", "authors": [("Niskanen", "S.")], "year": "2009",
     "title": "Development of an open source model rocket simulation software",
     "container": "Master's thesis, Helsinki University of Technology", "url": "https://openrocket.info/"},
    {"id": "S3", "type": "report", "authors": [("Gordon", "S."), ("McBride", "B. J.")], "year": "1994",
     "title": "Computer program for calculation of complex chemical equilibrium compositions and applications: I. Analysis",
     "container": "NASA Reference Publication 1311", "url": "https://ntrs.nasa.gov/citations/19950013764"},
]


def _case(name):
    return name.title() if name.isupper() and len(name) > 3 else name


def _get(url, timeout=20):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout))


def crossref(query, rows=4):
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode({
        "query": query, "rows": rows, "select": "DOI,title,author,issued,container-title,volume,issue,page,type,abstract"})
    out = []
    for it in _get(url).get("message", {}).get("items", []):
        if not it.get("title") or not it.get("author"):
            continue
        year = (it.get("issued", {}).get("date-parts") or [[None]])[0][0]
        authors = [(_case(a.get("family", "")), " ".join(x[0].upper() + "." for x in re.split(r"[ .-]+", a.get("given", "")) if x))
                   for a in it["author"] if a.get("family")]
        abstract = re.sub("<[^>]+>", "", it.get("abstract", ""))[:600]
        out.append({"type": it.get("type", "article"), "authors": authors, "year": str(year or "n.d."),
                    "title": it["title"][0].strip().rstrip("."), "container": (it.get("container-title") or [""])[0],
                    "volume": it.get("volume", ""), "issue": it.get("issue", ""), "pages": it.get("page", ""),
                    "doi": it.get("DOI", ""), "abstract": abstract, "query": query})
    return out


def ntrs(query, rows=3):
    url = "https://ntrs.nasa.gov/api/citations/search?" + urllib.parse.urlencode({"q": query, "page.size": rows})
    out = []
    for it in _get(url).get("results", [])[:rows]:
        authors = []
        for a in it.get("authorAffiliations", [])[:6]:
            name = (a.get("meta", {}).get("author", {}).get("name") or "").strip()
            if not name:
                continue
            if "," in name:
                fam, giv = name.split(",", 1)
                authors.append((_case(fam.strip()), " ".join(p[0].upper() + "." for p in giv.split() if p)))
            elif len(name.split()) > 3:
                authors.append((name, ""))            # organisation
            else:
                parts = name.split()
                authors.append((_case(parts[-1]), " ".join(p[0].upper() + "." for p in parts[:-1])))
        date = it.get("publications", [{}])[0].get("publicationDate", "") if it.get("publications") else ""
        year = (date or it.get("distributionDate", "") or "n.d.")[:4]
        out.append({"type": "report", "authors": authors or [("NASA", "")], "year": year,
                    "title": (it.get("title") or "").strip().rstrip("."),
                    "container": f"NASA Technical Reports Server, {it.get('stiType', 'report')}",
                    "url": f"https://ntrs.nasa.gov/citations/{it.get('id')}", "abstract": (it.get("abstract") or "")[:600],
                    "query": query})
    return out


def default_queries(session):
    q = ["solid rocket motor internal ballistics simulation BATES grain",
         "burning rate temperature sensitivity composite solid propellant",
         "rocket flight data Kalman filter altitude velocity estimation",
         "rocket nozzle thrust coefficient losses divergence"]
    if "vibroacoustics" in session.model_results:
        q.append("launch vehicle acoustic environment prediction rocket noise")
    if "nozzle_flow" in session.model_results:
        q.append("Bartz convective heat transfer rocket nozzle")
    if "case_thermal" in session.model_results:
        q.append("solid rocket motor case insulation heat transfer")
    if session.ork is not None or session.model_results.get("_trajectories"):
        q.append("six degree of freedom rocket trajectory simulation")
    return q


def gather(session, extra_queries=(), per_query=3, log=print):
    refs, seen = [], set()
    for q in list(default_queries(session)) + list(extra_queries):
        for fetch in (crossref, ntrs):
            try:
                items = fetch(q, per_query)
            except Exception as exc:
                log(f"literature search '{q}' ({fetch.__name__}) failed: {exc}")
                continue
            for it in items:
                key = re.sub(r"[^a-z0-9]", "", it["title"].lower())[:80]
                doi = (it.get("doi") or "").lower().split("/v")[0]
                if it["title"] and key not in seen and (not doi or doi not in seen):
                    seen.update({key, doi} - {""})
                    refs.append(it)
    for i, r in enumerate(refs, start=1):
        r["id"] = f"R{i}"
    return SOFTWARE_REFS + refs


# ------------------------------------------------------------------------------ formatting
def _apa_authors(auth):
    names = [f"{f}, {g}" if g else f for f, g in auth]
    if len(names) == 1:
        return names[0]
    if len(names) <= 20:
        return ", ".join(names[:-1]) + ", & " + names[-1]
    return ", ".join(names[:19]) + ", ... " + names[-1]


def format_apa(r):
    s = f"{_apa_authors(r['authors'])} ({r['year']}). "
    if r["type"] in ("journal-article", "article", "proceedings-article") and r.get("container"):
        s += f"{r['title']}. <i>{r['container']}</i>"
        if r.get("volume"):
            s += f", <i>{r['volume']}</i>" + (f"({r['issue']})" if r.get("issue") else "")
        if r.get("pages"):
            s += f", {r['pages']}"
        s += "."
    else:
        s += f"<i>{r['title']}</i>" + (f". {r['container']}." if r.get("container") else ".")
    if r.get("doi"):
        s += f" https://doi.org/{r['doi']}"
    elif r.get("url"):
        s += f" {r['url']}"
    return s


def format_aiaa(r, n):
    names = [f"{g} {f}".strip() for f, g in r["authors"]]  # AIAA: initials first
    if len(names) == 1:
        auth = names[0]
    elif len(names) == 2:
        auth = f"{names[0]} and {names[1]}"
    elif len(names) <= 10:
        auth = ", ".join(names[:-1]) + ", and " + names[-1]
    else:
        auth = names[0] + " et al."
    if r["type"] in ("journal-article", "article", "proceedings-article") and r.get("container"):
        s = f"[{n}] {auth}, \u201c{r['title']},\u201d <i>{r['container']}</i>"
        if r.get("volume"):
            s += f", Vol. {r['volume']}"
        if r.get("issue"):
            s += f", No. {r['issue']}"
        s += f", {r['year']}"
        if r.get("pages"):
            s += f", pp. {r['pages']}"
        s += "."
    else:
        venue = f", {r['container']}" if r.get("container") else ""
        s = f"[{n}] {auth}, <i>{r['title']}</i>{venue}, {r['year']}."
    if r.get("doi"):
        s += f" https://doi.org/{r['doi']}"
    elif r.get("url"):
        s += f" URL: {r['url']}"
    return s


def apa_intext(r):
    fam = [f for f, _ in r["authors"]]
    if len(fam) == 1:
        a = fam[0]
    elif len(fam) == 2:
        a = f"{fam[0]} & {fam[1]}"
    else:
        a = f"{fam[0]} et al."
    return f"{a}, {r['year']}"
