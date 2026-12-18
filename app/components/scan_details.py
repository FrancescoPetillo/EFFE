"""Dialog with the diagnostics of the last scan: overlay image and step-by-step report."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QScrollArea, QVBoxLayout


def bgr_to_pixmap(img: np.ndarray) -> QPixmap:
    rgb = np.ascontiguousarray(img[:, :, ::-1])
    h, w = rgb.shape[:2]
    return QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy())


def report_text(out: dict) -> str:
    """Plain-text diagnostics of a scan result returned by ``scan_image``."""
    read = out["read"]
    rep = read.report
    lines = []
    W, H = rep.image_size or (out["shape"][1], out["shape"][0])
    lines.append(f"Screenshot originale: {W}×{H} px" + (f" (monitor {out['monitor']})" if out.get("monitor") else ""))
    if out.get("monitors") and len(out["monitors"]) > 1:
        lines.append(f"Monitor letti: {', '.join(str(m) for m in out['monitors'] if m is not None)}")
    pw, ph = rep.processed_size or (W, H)
    lines.append(f"Immagine elaborata: {pw}×{ph} px (nessun ridimensionamento)")
    lines.append("Area del tavolo: " + (f"x={rep.roi[0]} y={rep.roi[1]} {rep.roi[2]}×{rep.roi[3]}" if rep.roi
                                         else "tutto lo screenshot"))
    lines.append(f"Metodo: {'slot del profilo' if read.by_profile else 'disposizione automatica'}"
                 f" · fonte {out.get('source', 'auto')} · {out.get('elapsed', rep.elapsed):.2f} s")
    lines.append("")
    lines.append("Passaggi")
    lines.append(f"  zone chiare (passata {rep.light_pass}): {rep.light_regions}")
    lines.append(f"  simboli scuri dentro zone chiare: {rep.ink_holes}")
    lines.append(f"  scartati come testo: {rep.text_rejected}")
    lines.append(f"  simboli riconosciuti: {rep.glyphs_read}")
    lines.append(f"  coppie valore+seme: {rep.pairs}")
    lines.append("")

    def card_line(role: str, c) -> str:
        tag = "OK " if c.certain else "?? "
        alt = f" · alternative {'/'.join(c.alternatives)}" if c.alternatives else ""
        note = f" · {c.note}" if c.note else ""
        return (f"  {tag}{role:<7} {c.text:<3} valore {c.rank_score:.2f} (margine {c.rank_margin:.2f})"
                f" · seme {c.suit_score:.2f} (margine {c.suit_margin:.2f}) · x={c.x} y={c.y}{alt}{note}")

    lines.append("Carte")
    for i, c in enumerate(read.hole):
        lines.append(card_line(f"mano{i + 1}", c))
    for i, c in enumerate(read.board):
        lines.append(card_line(("flop1", "flop2", "flop3", "turn", "river")[i], c))
    for c in read.others:
        lines.append(card_line("altro", c))
    for c in read.uncertain:
        lines.append(card_line("incerta", c))
    if not (read.hole or read.board or read.others or read.uncertain):
        lines.append("  nessuna")
    if rep.candidates:
        lines.append("")
        lines.append("Valori senza seme (riquadri rossi)")
        for cand in rep.candidates[:15]:
            lines.append(f"  {cand['rank']} ({cand['score']:.2f}) a x={cand['x']} y={cand['y']}: {cand['why']}")
    if rep.problems:
        lines.append("")
        lines.append("Problemi")
        for p in rep.problems:
            lines.append(f"  • {p}")
    if out.get("debug"):
        lines.append("")
        lines.append(f"Salvato in: {out['debug']}")
    return "\n".join(lines)


class ScanDetailsDialog(QDialog):
    def __init__(self, out: dict, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Dettagli lettura")
        self.resize(760, 640)
        lay = QVBoxLayout(self)
        legend = QLabel("Verde = carta sicura · arancio = incerta (non inserita) · rosso = valore senza seme · "
                        "azzurro = area del tavolo")
        legend.setWordWrap(True)
        lay.addWidget(legend)
        img = QLabel()
        img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = bgr_to_pixmap(out["overlay"])
        if pm.width() > 720:   # whole screenshot visible; the saved debug file keeps full size
            pm = pm.scaledToWidth(720, Qt.TransformationMode.SmoothTransformation)
        img.setPixmap(pm)
        area = QScrollArea()
        area.setWidget(img)
        area.setWidgetResizable(False)
        lay.addWidget(area, 3)
        self.text = QPlainTextEdit(report_text(out))
        self.text.setReadOnly(True)
        lay.addWidget(self.text, 2)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
