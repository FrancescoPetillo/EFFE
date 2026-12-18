"""Uploads: import hands (text, CSV, JSON, images), check them on a validation screen, then save."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QGridLayout, QPlainTextEdit, QWidget

from core.cards import card_str
from uploads import import_file, import_text, revalidate
from uploads.pipeline import IMAGE_SUFFIXES, STAGES

from . import theme as T
from .widgets import (Badge, BasePage, Panel, PokerTable, bb, btn, clear_layout, fill_table, fit_table, hbox, lbl,
                      row_data, scroll, table, vbox)

STAGE_TONE = {"ok": "good", "error": "bad", "pending": "neutral"}
ISSUE_TONE = {"error": "bad", "warning": "warn", "info": "info"}
ISSUE_LABEL = {"error": "Errore", "warning": "Attenzione", "info": "Nota"}
EXAMPLE = """players: 6
blinds: 0.5/1
stacks: 100
hero: BTN AsKd
PREFLOP
CO: raise 2.5
BTN: raise 7.5
CO: call
FLOP Kh 7d 2c
CO: check
BTN: bet 33%
CO: fold
"""


class UploadsPage(BasePage):
    module = "uploads"
    title = "Uploads"
    subtitle = "Input → Parsing → Normalization → Hand Reconstruction → Validation → Analysis"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.drafts: list = []
        self.saved: dict[int, int] = {}          # draft index -> hand id
        self.current = -1

        # ---------------- input
        self.paste = QPlainTextEdit()
        self.paste.setPlaceholderText("Incolla qui una o più mani: notazione EFFE, hand history testuale in stile "
                                      "PokerStars, righe CSV con intestazione oppure JSON.")
        self.paste.setFont(T.font(9.5, mono=True))
        src = Panel("1 · Input")
        src.add(hbox(btn("Apri file…", self.open_files, "primary", icon_name="uploads"),
                     btn("Analizza il testo incollato", self.parse_paste, "ghost"),
                     btn("Esempio", lambda: self.paste.setPlainText(EXAMPLE), "link"), None))
        src.add(self.paste, 1)
        src.add(lbl("Formati: testo EFFE (.txt), hand history testuale documentata (stile PokerStars), CSV e JSON "
                    "con le colonne descritte nel README, immagini (.png .jpg .bmp .webp) lette dal modulo Vision. "
                    "Dalle immagini si leggono solo le carte: il resto va inserito a mano prima di salvare.",
                    "tiny", wrap=True))
        self.queue = table(["Mano", "Formato", "Stato"], stretch=0)
        self.queue.itemSelectionChanged.connect(self._select)
        q = Panel("2 · Mani riconosciute")
        q.add(self.queue, 1)
        self.save_all_btn = btn("Salva tutte le mani valide", self.save_all, "ghost")
        q.add(hbox(self.save_all_btn, btn("Svuota", self.clear, "ghost"), None))
        left = QWidget()
        left.setLayout(vbox((src, 3), (q, 4), spacing=12))
        left.setFixedWidth(430)

        # ---------------- validation
        self.stage_row = QGridLayout()
        self.stage_row.setSpacing(6)
        self.stage_badges = {}
        for i, s in enumerate(STAGES):
            b = Badge(f"{i + 1} {s}", "neutral")
            self.stage_badges[s] = b
            self.stage_row.addWidget(b, i // 3, i % 3)
        self.stage_row.setColumnStretch(3, 1)
        self.editor = QPlainTextEdit()
        self.editor.setFont(T.font(9.5, mono=True))
        self.editor.setPlaceholderText("Testo normalizzato della mano selezionata: correggilo qui se serve.")
        self.issues_box = vbox(spacing=4)
        self.revalidate_btn = btn("Ricontrolla", self.recheck, "ghost")
        self.save_btn = btn("Conferma e salva", self.save_current, "primary", icon_name="check")
        self.open_btn = btn("Apri in Hands", self.open_saved, "ghost")
        val = Panel("3 · Validazione manuale")
        val.add(self.stage_row)
        val.add(lbl("TESTO NORMALIZZATO (MODIFICABILE)", "h3"))
        val.add(self.editor, 3)
        val.add(lbl("CONTROLLI", "h3"))
        val.add(self.issues_box)
        val.add(hbox(self.revalidate_btn, self.save_btn, self.open_btn, None))

        self.table_view = PokerTable(230)
        self.summary = table(["Dato ricostruito", "Valore"], stretch=1)
        recp = Panel("Mano ricostruita")
        self.table_view.setFixedHeight(250)
        recp.add(self.table_view)
        recp.add(self.summary)
        recp.add(lbl("«—» significa che il dato non è presente nella sorgente: EFFE non lo deduce e non lo inventa.",
                     "tiny", wrap=True))
        rh = QWidget()
        rh.setLayout(vbox(recp, None))
        left.setFixedWidth(400)
        self.root.addLayout(hbox(left, (val, 4), (scroll(rh), 5), spacing=12), 1)
        self._show(None)

    # ------------------------------------------------------------ input
    def set_busy(self, busy: bool) -> None:
        self.save_btn.setEnabled(not busy and self._draft() is not None and self._draft().ok
                                 and self.current not in self.saved)

    def open_files(self) -> None:
        images = " ".join("*" + s for s in IMAGE_SUFFIXES)
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Importa mani", "", f"Mani e immagini (*.txt *.csv *.json *.log {images});;Tutti i file (*)")
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths: list[str]) -> None:
        def work(progress, should_stop):
            out = []
            for i, p in enumerate(paths):
                if should_stop():
                    break
                out += import_file(p)
                progress((i + 1) / len(paths))
            return out

        self.run(work, self._add, f"Lettura di {len(paths)} file…")

    def parse_paste(self) -> None:
        text = self.paste.toPlainText()
        if not text.strip():
            self.status("Incolla prima il testo di una mano", "warn")
            return
        self._add(import_text(text, "testo incollato"))

    def _add(self, drafts: list) -> None:
        first = len(self.drafts)
        self.drafts += drafts
        self._fill_queue()
        if drafts:
            self.queue.selectRow(first)
        ok = sum(d.ok for d in drafts)
        self.status(f"{len(drafts)} mani lette: {ok} pronte, {len(drafts) - ok} da correggere",
                    "good" if ok == len(drafts) else "warn")
        self.ctx.activity("uploads", "import", f"{len(drafts)} mani lette")

    def clear(self) -> None:
        self.drafts, self.saved, self.current = [], {}, -1
        self._fill_queue()
        self._show(None)

    def _state(self, i: int) -> tuple[str, str]:
        d = self.drafts[i]
        if i in self.saved:
            return f"Salvata (#{self.saved[i]})", "good"
        if d.ok:
            return ("Pronta, con avvisi" if any(x.level == "warning" for x in d.issues) else "Pronta"), "info"
        return "Da correggere", "bad"

    def _fill_queue(self) -> None:
        rows, tones = [], {}
        for i, d in enumerate(self.drafts):
            s = d.summary()
            cards = "".join(card_str(c) for c in s["hero_cards"]) if s.get("hero_cards") else "carte ?"
            name = f"{s.get('hero_position', '?')} {cards}" if s else (d.origin_name or "mano")
            text, tone = self._state(i)
            rows.append([f"{i + 1}. {name}", d.format_label, text])
            tones[(i, 2)] = tone
        cur = self.current
        self.queue.blockSignals(True)
        fill_table(self.queue, rows, tones=tones, data=list(range(len(self.drafts))))
        self.queue.blockSignals(False)
        if 0 <= cur < len(self.drafts):
            self.queue.selectRow(cur)
        self.save_all_btn.setEnabled(any(d.ok and i not in self.saved for i, d in enumerate(self.drafts)))

    # ------------------------------------------------------------ validation screen
    def _draft(self):
        return self.drafts[self.current] if 0 <= self.current < len(self.drafts) else None

    def _select(self) -> None:
        i = row_data(self.queue)
        if i is None:
            return
        self.current = i
        self._show(self.drafts[i])

    def _show(self, d) -> None:
        clear_layout(self.issues_box)
        for s, badge in self.stage_badges.items():
            state = "pending" if d is None else d.stages.get(s, "pending")
            if s == "Analysis" and d is not None and self.current in self.saved:
                state = "ok"
            badge.set(badge.text(), STAGE_TONE[state])
        if d is None:
            self.editor.setPlainText("")
            self.table_view.set_state(None)
            fill_table(self.summary, [])
            self.issues_box.addWidget(lbl("Nessuna mano selezionata.", "muted"))
            for b in (self.save_btn, self.revalidate_btn, self.open_btn):
                b.setEnabled(False)
            return
        self.editor.setPlainText(d.text)
        if not d.issues:
            self.issues_box.addWidget(lbl("Nessun problema rilevato.", tone="good"))
        for it in d.issues:
            self.issues_box.addLayout(hbox(Badge(ISSUE_LABEL[it.level], ISSUE_TONE[it.level]),
                                           (lbl(it.message, wrap=True, selectable=True), 1), spacing=8))
        s = d.summary()
        if d.record is not None:
            eng = d.record.engine()
            self.table_view.set_state(eng, board=list(d.record.board), reveal=True)
            unit = d.record.config.big_blind
            dash = "—"
            rows = [
                ["Giocatori", str(s["players"])],
                ["Posizioni e nomi", ", ".join(f"{p} {n}" for p, n in zip(s["positions"], s["names"]))],
                ["Stack iniziali", ", ".join(bb(x, unit) for x in s["stacks"])],
                ["Blind", s["blinds"]],
                ["Hero", s["hero_position"]],
                ["Carte dell'hero", " ".join(card_str(c) for c in s["hero_cards"]) if s["hero_cards"] else dash],
                ["Board", " ".join(card_str(c) for c in s["board"]) or dash],
                ["Azioni e puntate", f"{s['actions']} azioni registrate"],
                ["Piatto finale", bb(s["pot"], unit)],
                ["Mano completa", "sì" if s["complete"] else "no (interrotta)"],
                ["Risultato dell'hero", bb(s["result"], unit, True) if s["result"] is not None else dash],
                ["Data", d.record.played_at[:16].replace("T", " ")],
                ["Sorgente", f"{d.format_label}" + (f" · {d.origin_name}" if d.origin_name else "")],
            ]
            fill_table(self.summary, rows, tones={(i, 1): "bad" for i, r in enumerate(rows) if r[1] == dash})
        else:
            self.table_view.set_state(None)
            fill_table(self.summary, [["Ricostruzione", "non riuscita: correggi il testo e premi «Ricontrolla»"]],
                       tones={(0, 1): "bad"})
        fit_table(self.summary, 13)
        saved = self.current in self.saved
        self.revalidate_btn.setEnabled(not saved)
        self.save_btn.setEnabled(d.ok and not saved)
        self.save_btn.setText("Già salvata" if saved else "Conferma e salva")
        self.open_btn.setEnabled(saved)
        self.editor.setReadOnly(saved)

    def recheck(self) -> None:
        d = self._draft()
        if d is None:
            return
        revalidate(d, self.editor.toPlainText())
        self._fill_queue()
        self._show(d)
        self.status("Mano valida" if d.ok else "Ci sono ancora errori da correggere", "good" if d.ok else "bad")

    def _store(self, i: int) -> int:
        d = self.drafts[i]
        origin = "upload"
        hid = self.ctx.hands.add(d.record, origin=origin, session_tag=Path(d.origin_name).stem if d.origin_name and
                                 d.origin_name != "testo incollato" else "")
        self.saved[i] = hid
        return hid

    def save_current(self) -> None:
        d = self._draft()
        if d is None or self.current in self.saved:
            return
        if self.editor.toPlainText() != d.text:
            revalidate(d, self.editor.toPlainText())          # never save something different from what was checked
        if not d.ok:
            self._show(d)
            self.status("La mano contiene errori: non è stata salvata", "bad")
            return
        hid = self._store(self.current)
        self.ctx.activity("uploads", "save", f"Mano #{hid} salvata")
        self._fill_queue()
        self._show(d)
        self.status(f"Mano #{hid} salvata: aprila in Hands per l'analisi strategica", "good")

    def save_all(self) -> None:
        n = 0
        for i, d in enumerate(self.drafts):
            if d.ok and i not in self.saved:
                self._store(i)
                n += 1
        if n:
            self.ctx.activity("uploads", "save", f"{n} mani salvate")
        self._fill_queue()
        self._show(self._draft())
        self.status(f"{n} mani salvate in archivio", "good")

    def open_saved(self) -> None:
        if self.current in self.saved:
            self.ctx.go("hands", {"hand_id": self.saved[self.current]})
