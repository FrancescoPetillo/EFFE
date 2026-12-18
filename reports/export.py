"""Report export: CSV (pure Python) and PDF / HTML (Qt's text document engine)."""

from __future__ import annotations

import csv
import html
import io
from pathlib import Path

from .builder import STATUS_LABELS, Report

_COLORS = {"verified": "#1f8f4e", "estimate": "#b26a00", "missing": "#b3261e"}


def to_csv(report: Report) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerow(["sezione", "voce", "valore", "stato", "nota"])
    w.writerow(["Report", "titolo", report.title, "", ""])
    w.writerow(["Report", "creato", report.created_at, "", ""])
    w.writerow(["Report", "selezione", " | ".join(report.scope), "", ""])
    w.writerow(["Report", "mani", report.hands, "", ""])
    for s in report.sections:
        for i in s.items:
            w.writerow([s.title, i.label, i.value, STATUS_LABELS[i.status], i.note])
        if s.table:
            head, rows = s.table
            w.writerow([s.title, "tabella: " + " | ".join(head), "", STATUS_LABELS[s.table_status], s.note])
            for r in rows:
                w.writerow([s.title, r[0], " | ".join(r[1:]), STATUS_LABELS[s.table_status], ""])
    return buf.getvalue()


def write_csv(report: Report, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(to_csv(report), encoding="utf-8-sig")
    return path


def _badge(status: str) -> str:
    return (f'<span style="color:{_COLORS[status]}; font-weight:600;">'
            f'{html.escape(STATUS_LABELS[status])}</span>')


def to_html(report: Report) -> str:
    e = html.escape
    out = [f"<h1>{e(report.title)}</h1>",
           f'<p style="color:#555;">Creato il {e(report.created_at)} · {report.hands} mani · '
           f'{e(" · ".join(report.scope))}</p>',
           "<p><b>Legenda</b>: " + " · ".join(_badge(k) for k in STATUS_LABELS) +
           '. «Verificato» = conteggio o calcolo esatto sui dati registrati; «Stima» = dipende da un modello '
           '(range indicativi, Monte Carlo, modello a una street, equilibrio approssimato); «Dato mancante» = '
           "informazione non presente, mai sostituita.</p>"]
    for s in report.sections:
        out.append(f"<h2>{e(s.title)}</h2>")
        if s.items:
            out.append('<table width="100%" cellspacing="0" cellpadding="4">')
            for i in s.items:
                note = f'<br><span style="color:#666; font-size:9pt;">{e(i.note)}</span>' if i.note else ""
                out.append(f'<tr><td width="38%">{e(i.label)}</td><td width="44%"><b>{e(i.value)}</b>{note}</td>'
                           f'<td width="18%" align="right">{_badge(i.status)}</td></tr>')
            out.append("</table>")
        if s.table:
            head, rows = s.table
            out.append(f"<p>{_badge(s.table_status)}</p>")
            out.append('<table width="100%" cellspacing="0" cellpadding="3" border="0.5">')
            out.append("<tr>" + "".join(f'<th align="left" style="background:#eee;">{e(h)}</th>' for h in head) + "</tr>")
            for r in rows:
                out.append("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>")
            out.append("</table>")
        if s.chart:
            c = s.chart
            vals = ", ".join(f"{e(str(lab))}: {v:g}" for lab, v in list(zip(c["labels"], c["values"]))[:40])
            if c["type"] == "line" and len(c["values"]) > 40:
                vals = f"da {c['values'][0]:g} a {c['values'][-1]:g} in {len(c['values'])} mani"
            out.append(f'<p style="color:#444;"><i>{e(c["title"])}</i>: {vals}</p>')
        if s.note:
            out.append(f'<p style="color:#666; font-size:9pt;">{e(s.note)}</p>')
    out.append('<p style="color:#888; font-size:8pt;">EFFE — strumento di studio offline. Nessun dato è stato '
               "inventato: le voci mancanti sono indicate come tali.</p>")
    return ('<html><body style="font-family: Helvetica, Arial, sans-serif; font-size:10pt; color:#111;">'
            + "\n".join(out) + "</body></html>")


def write_pdf(report: Report, path: str | Path) -> Path:
    """Render the report to an A4 PDF.  Needs a running ``QGuiApplication``."""
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    path = Path(path)
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
    writer.setTitle(report.title)
    writer.setCreator("EFFE")
    doc = QTextDocument()
    doc.setHtml(to_html(report))
    rect = writer.pageLayout().paintRectPixels(writer.resolution())
    doc.setPageSize(QSizeF(rect.size()))
    doc.print_(writer)
    return path
