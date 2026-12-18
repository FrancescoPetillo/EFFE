"""Custom Reports: choose what to report on, read it on screen, export it to PDF or CSV."""

from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateEdit, QFileDialog, QLineEdit, QWidget

from hands.store import HandQuery
from reports import STATUS_LABELS, ReportScope, build_report, write_csv, write_pdf
from study.review import analyse_record, reviews_from

from . import theme as T
from .widgets import (Badge, BarChart, BasePage, LineChart, Panel, btn, clear_layout, field, fill_table, fit_table,
                      hbox, lbl, scroll, table, vbox)

SCOPES = ["Tutto l'archivio", "Una singola mano", "Una posizione", "Una street", "Un range", "Un giocatore",
          "Una sessione", "Un insieme di mani"]
STREETS = ["Preflop", "Flop", "Turn", "River"]


class ReportsPage(BasePage):
    module = "reports"
    title = "Custom Reports"
    subtitle = "Ogni voce è marcata: verificata, stima oppure dato mancante"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.report = None
        self.hand_ids: list[int] | None = None

        self.scope = QComboBox()
        self.scope.addItems(SCOPES)
        self.scope.activated.connect(self._scope_changed)
        self.title_edit = QLineEdit("Report EFFE")
        self.hand = QComboBox()
        self.position = QComboBox()
        self.position.addItems(["UTG", "UTG+1", "MP", "LJ", "HJ", "CO", "BTN", "SB", "BB"])
        self.street = QComboBox()
        self.street.addItems(STREETS)
        self.range = QLineEdit()
        self.range.setPlaceholderText("es. TT+, AQs+, KQs")
        self.player = QComboBox()
        self.player.setEditable(True)
        self.session = QComboBox()
        self.set_lbl = lbl("Nessun insieme ricevuto: selezionalo in Hands con «Report della selezione».", "muted",
                           wrap=True)
        self.use_dates = QCheckBox("Limita al periodo")
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for d in (self.date_from, self.date_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
        self.fields = {1: field("Mano", self.hand), 2: field("Posizione dell'hero", self.position),
                       3: field("Mani arrivate almeno a", self.street), 4: field("Range dell'hero", self.range),
                       5: field("Giocatore (avversario)", self.player), 6: field("Sessione", self.session)}
        self.holders: dict[int, QWidget] = {}
        cfg = Panel("Selezione")
        cfg.add(field("Titolo del report", self.title_edit))
        cfg.add(field("Oggetto del report", self.scope))
        for k, lay in self.fields.items():
            w = QWidget()
            w.setLayout(lay)
            self.holders[k] = w
            cfg.add(w)
        cfg.add(self.set_lbl)
        cfg.add(self.use_dates)
        cfg.add(hbox(field("Dal", self.date_from), field("Al", self.date_to)))
        self.count_lbl = lbl("", "muted", wrap=True)
        cfg.add(self.count_lbl)
        self.build_btn = btn("Genera report", self.build, "primary", icon_name="reports")
        self.analyse_btn = btn("Analizza le mani non analizzate", self.analyse_missing, "ghost",
                               tip="Calcola la revisione strategica delle mani della selezione che non ce l'hanno")
        self.pdf_btn = btn("Esporta PDF", self.export_pdf, "ghost")
        self.csv_btn = btn("Esporta CSV", self.export_csv, "ghost")
        cfg.add(self.build_btn)
        cfg.add(self.analyse_btn)
        cfg.add(hbox(self.pdf_btn, self.csv_btn))
        legend = Panel("Legenda")
        for key, text in (("verified", "conteggio o calcolo esatto sui dati registrati"),
                          ("estimate", "dipende da un modello: range indicativi, Monte Carlo, CFR su albero astratto"),
                          ("missing", "informazione assente: mai sostituita con valori inventati")):
            legend.add(hbox(Badge(STATUS_LABELS[key], key), (lbl(text, "tiny", wrap=True), 1)))
        left = QWidget()
        left.setLayout(vbox(cfg, legend, None))
        ls = scroll(left)
        ls.setFixedWidth(360)

        self.body = vbox(spacing=10)
        self.body.addWidget(lbl("Scegli la selezione e premi «Genera report».", "muted"))
        self.body.addStretch(1)
        holder = QWidget()
        holder.setLayout(self.body)
        self.root.addLayout(hbox(ls, (scroll(holder), 1), spacing=12), 1)
        for b in (self.pdf_btn, self.csv_btn):
            b.setEnabled(False)
        self._scope_changed()

    # ------------------------------------------------------------ selection
    def refresh(self) -> None:
        store = self.ctx.hands
        cur = self.hand.currentData()
        self.hand.clear()
        for h in store.query(HandQuery(limit=300)):
            self.hand.addItem(f"{h.title} · {h.record.played_at[:10]}", h.id)
        if cur is not None:
            self.hand.setCurrentIndex(max(0, self.hand.findData(cur)))
        for combo, items in ((self.player, store.opponents()), (self.session, store.session_tags())):
            text = combo.currentText()
            combo.clear()
            combo.addItems(items)
            if text:
                combo.setCurrentText(text)
        self._count()

    def _scope_changed(self) -> None:
        idx = self.scope.currentIndex()
        for k, w in self.holders.items():
            w.setVisible(k == idx)
        self.set_lbl.setVisible(idx == 7)
        self._count()

    def _scope(self) -> ReportScope:
        idx = self.scope.currentIndex()
        sc = ReportScope(title=self.title_edit.text().strip() or "Report EFFE")
        if idx == 1:
            sc.hand_id = self.hand.currentData() if self.hand.currentData() is not None else -1
        elif idx == 2:
            sc.position = self.position.currentText()
        elif idx == 3:
            sc.street = self.street.currentIndex()
        elif idx == 4:
            sc.range_text = self.range.text().strip()
        elif idx == 5:
            sc.player = self.player.currentText().strip()
        elif idx == 6:
            sc.session_tag = self.session.currentText().strip() or "∅"
        elif idx == 7:
            sc.hand_ids = list(self.hand_ids or [])
        if self.use_dates.isChecked():
            sc.date_from = self.date_from.date().toString("yyyy-MM-dd")
            sc.date_to = self.date_to.date().toString("yyyy-MM-dd") + " 23:59:59"
        return sc

    def _hands(self):
        return self.ctx.hands.query(self._scope().query())

    def _count(self) -> None:
        try:
            hands = self._hands()
        except Exception as exc:
            self.count_lbl.setText(f"Selezione non valida: {exc}")
            return
        missing = sum(h.analysis is None for h in hands)
        self.count_lbl.setText(f"{len(hands)} mani nella selezione, {missing} senza analisi strategica.")
        self.analyse_btn.setEnabled(missing > 0)

    def set_busy(self, busy: bool) -> None:
        self.build_btn.setEnabled(not busy)
        self.analyse_btn.setEnabled(not busy)

    # ------------------------------------------------------------ analysis of the selection
    def analyse_missing(self) -> None:
        todo = [(h.id, h.record) for h in self._hands() if h.analysis is None and h.hero_class]
        if not todo:
            self.status("Nessuna mano da analizzare (servono le carte dell'hero)", "warn")
            return

        def work(progress, should_stop):
            out = []
            for i, (hid, rec) in enumerate(todo):
                if should_stop():
                    break
                out.append((hid, analyse_record(rec, iterations=200, should_stop=should_stop)))
                progress((i + 1) / len(todo))
            return out

        self.run(work, self._analysed, f"Analisi di {len(todo)} mani…")

    def _analysed(self, results) -> None:
        for hid, analysis in results:
            self.ctx.hands.set_analysis(hid, analysis)
            self.ctx.log.delete_for("review", hid)
            for rv in reviews_from(analysis):
                self.ctx.log.record_decision(rv, "review", hid)
        self.ctx.activity("reports", "analysis", f"{len(results)} mani analizzate")
        self.status(f"{len(results)} mani analizzate", "good")
        self.build()

    # ------------------------------------------------------------ report
    def build(self) -> None:
        try:
            self.report = build_report(self.ctx.hands, self._scope(), self.ctx.log)
        except Exception as exc:
            self.status(f"Report non generato: {exc}", "bad")
            return
        self._render()
        self._count()
        for b in (self.pdf_btn, self.csv_btn):
            b.setEnabled(True)
        self.ctx.activity("reports", "report", self.report.title)
        self.status("Report generato", "good")

    def _render(self) -> None:
        rep = self.report
        clear_layout(self.body)
        c = rep.counts()
        head = Panel()
        head.add(lbl(rep.title, "h1"))
        head.add(lbl(f"{rep.created_at} · {rep.hands} mani · " + " · ".join(rep.scope), "muted", wrap=True))
        head.add(hbox(*[Badge(f"{STATUS_LABELS[k]}: {c.get(k, 0)}", k) for k in STATUS_LABELS], None))
        self.body.addWidget(head)
        for s in rep.sections:
            p = Panel(s.title)
            for it in s.items:
                value = lbl(it.value, wrap=True, selectable=True)
                value.setStyleSheet("font-weight: 650;")
                col = vbox(value, spacing=1)
                if it.note:
                    col.addWidget(lbl(it.note, "tiny", wrap=True))
                name = lbl(it.label, "muted", wrap=True)
                name.setFixedWidth(250)
                p.add(hbox(name, (col, 1), Badge(STATUS_LABELS[it.status], it.status), spacing=10))
            if s.table:
                p.add_header(Badge(STATUS_LABELS[s.table_status], s.table_status))
                head_cols, rows = s.table
                t = table(head_cols, stretch=min(2, len(head_cols) - 1))
                fill_table(t, rows)
                fit_table(t, 10)
                p.add(t)
            if s.chart:
                ch = s.chart
                p.add(lbl(ch["title"], "tiny"))
                if ch["type"] == "bar":
                    bc = BarChart()
                    bc.set_rows([(str(a), v, f"{v:g}", T.ACCENT) for a, v in zip(ch["labels"], ch["values"])])
                    p.add(bc)
                else:
                    lc = LineChart(150)
                    lc.set_values(ch["values"], "mani in ordine di data")
                    p.add(lc)
            if s.note:
                p.add(lbl(s.note, "tiny", wrap=True))
            self.body.addWidget(p)
        self.body.addStretch(1)

    def _export(self, kind: str, flt: str, writer) -> None:
        if self.report is None:
            return
        safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in self.report.title).strip() or "report"
        path, _ = QFileDialog.getSaveFileName(self, f"Esporta {kind}", f"{safe}.{kind.lower()}", flt)
        if not path:
            return
        try:
            writer(self.report, path)
        except Exception as exc:
            self.status(f"Esportazione non riuscita: {exc}", "bad")
            return
        self.ctx.activity("reports", "export", f"{kind}: {self.report.title}")
        self.status(f"{kind} salvato in {path}", "good")

    def export_pdf(self) -> None:
        self._export("PDF", "PDF (*.pdf)", write_pdf)

    def export_csv(self) -> None:
        self._export("CSV", "CSV (*.csv)", write_csv)

    def open_payload(self, payload) -> None:
        if not isinstance(payload, dict):
            return
        self.refresh()
        if payload.get("all"):
            self.scope.setCurrentIndex(0)
        elif payload.get("hand_id") is not None:
            self.scope.setCurrentIndex(1)
            self.hand.setCurrentIndex(max(0, self.hand.findData(payload["hand_id"])))
        elif payload.get("hand_ids") is not None:
            self.hand_ids = list(payload["hand_ids"])
            self.scope.setCurrentIndex(7)
            self.set_lbl.setText(f"Insieme di {len(self.hand_ids)} mani ricevuto da Hands.")
        elif payload.get("session"):
            self.scope.setCurrentIndex(6)
            self.session.setCurrentText(payload["session"])
        self._scope_changed()
        self.build()
