"""Coaching: local explanations built from rules and computed numbers, plus insights from the user's own data."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QListWidget, QWidget

from coaching import CONCEPTS, build_insights, explain, study_plan
from coaching.concepts import FACT_LABELS, RULE_LABELS
from drills import DRILLS

from .widgets import (Badge, BasePage, Panel, btn, clear_layout, field, fill_table, fit_table, hbox, lbl, scroll,
                      table, vbox)

INPUT_LABELS = {"hand": "Mano dell'hero", "board": "Board (vuoto = preflop)", "range": "Range dell'avversario",
                "hero_range": "Range dell'hero", "players": "Giocatori al tavolo", "pot": "Piatto",
                "bet": "Puntata (frazione del piatto, es. 0.66)"}
RULE_TONE = {"formula": "verified", "definition": "info", "heuristic": "estimate"}
FACT_TONE = {"exact": "verified", "formula": "verified", "estimate": "estimate", "chart": "estimate",
             "solver": "estimate"}
SEVERITY = {3: ("Priorità", "bad"), 2: ("Attenzione", "warn"), 1: ("Informazione", "info")}


class CoachingPage(BasePage):
    module = "coaching"
    title = "Coaching"
    subtitle = "Coach locale: ogni spiegazione cita la regola usata e i numeri calcolati dal motore"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.inputs: dict[str, QLineEdit] = {}

        # ---------------- concepts
        self.list = QListWidget()
        self.keys = list(CONCEPTS)
        for k in self.keys:
            self.list.addItem(CONCEPTS[k].question)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self._concept_changed)
        self.form = vbox(spacing=6)
        self.explain_btn = btn("Spiega", self.explain, "primary", icon_name="coaching")
        left = Panel("Domande")
        left.add(self.list, 1)
        left.add(lbl("ESEMPIO DA ANALIZZARE", "h3"))
        left.add(self.form)
        left.add(hbox(self.explain_btn, btn("Ripristina esempio", lambda: self._concept_changed(self.list.currentRow()),
                                            "ghost"), None))
        left.setFixedWidth(360)

        # ---------------- explanation
        self.ex_box = vbox(spacing=10)
        exw = QWidget()
        self.ex_box.setContentsMargins(0, 0, 10, 0)
        exw.setLayout(self.ex_box)
        mid = Panel("Spiegazione")
        mid.add(scroll(exw), 1)

        # ---------------- personal
        self.ins_box = vbox(spacing=8)
        insw = QWidget()
        self.ins_box.setContentsMargins(0, 0, 8, 0)
        insw.setLayout(self.ins_box)
        right = Panel("Dai tuoi dati")
        right.add(scroll(insw), 1)
        right.setFixedWidth(400)
        self.root.addLayout(hbox(left, (mid, 1), right, spacing=12), 1)
        self.list.setCurrentRow(0)

    # ------------------------------------------------------------ concepts
    def _concept_changed(self, row: int) -> None:
        if row < 0:
            return
        c = CONCEPTS[self.keys[row]]
        clear_layout(self.form)
        self.inputs = {}
        for name, default in c.inputs.items():
            e = QLineEdit(default)
            e.setCursorPosition(0)
            e.returnPressed.connect(self.explain)
            self.inputs[name] = e
            self.form.addLayout(field(INPUT_LABELS.get(name, name), e))
        if c.heavy:
            self.form.addWidget(lbl("Questa spiegazione richiede qualche secondo di calcolo.", "tiny"))
        clear_layout(self.ex_box)
        self.ex_box.addWidget(lbl(c.question, "h1", wrap=True))
        self.ex_box.addWidget(lbl("Premi «Spiega»: i numeri vengono calcolati sull'esempio qui a "
                                  "sinistra, che puoi modificare.", "muted", wrap=True))
        self.ex_box.addStretch(1)

    def set_busy(self, busy: bool) -> None:
        self.explain_btn.setEnabled(not busy)

    def explain(self) -> None:
        row = self.list.currentRow()
        if row < 0 or self.busy:
            return
        key = self.keys[row]
        data = {k: e.text().strip() for k, e in self.inputs.items()}
        self.run(lambda: explain(key, data), lambda ex: self._show(key, ex), "Calcolo dell'esempio…", hooks=False)

    def _show(self, key: str, ex) -> None:
        clear_layout(self.ex_box)
        self.ex_box.addWidget(lbl(ex.title, "h1", wrap=True))
        self.ex_box.addWidget(lbl(ex.summary, wrap=True, selectable=True))
        if ex.rules:
            self.ex_box.addWidget(lbl("REGOLE USATE", "h3"))
            for r in ex.rules:
                self.ex_box.addLayout(hbox(Badge(RULE_LABELS[r.status], RULE_TONE[r.status]),
                                           (lbl(r.text, wrap=True, selectable=True), 1), spacing=10))
        if ex.facts:
            self.ex_box.addWidget(lbl("NUMERI CALCOLATI SULL'ESEMPIO", "h3"))
            for f in ex.facts:
                name = lbl(f.label, "muted", wrap=True)
                name.setFixedWidth(230)
                value = lbl(f.value, wrap=True, selectable=True)
                value.setStyleSheet("font-weight: 650;")
                col = vbox(value, spacing=1)
                if f.note:
                    col.addWidget(lbl(f.note, "tiny", wrap=True))
                self.ex_box.addLayout(hbox(name, (col, 1), Badge(FACT_LABELS[f.source], FACT_TONE[f.source]),
                                           spacing=10))
        if ex.table:
            head, rows = ex.table
            t2 = table(head, stretch=0)
            fill_table(t2, rows)
            fit_table(t2, 14)
            self.ex_box.addWidget(t2)
        if ex.takeaway:
            p = Panel("In pratica", padding=12)
            p.add(lbl(ex.takeaway, wrap=True, selectable=True))
            self.ex_box.addWidget(p)
        drills = [d for d in ex.related_drills if d in DRILLS]
        if drills:
            row = hbox(lbl("Esercizi collegati", "muted"))
            for d in drills:
                row.addWidget(btn(DRILLS[d].title, lambda k=d: self.ctx.go("drills", {"drill": k}), "ghost"))
            row.addStretch(1)
            self.ex_box.addLayout(row)
        self.ex_box.addWidget(lbl("«Regola empirica» e «Stima» non sono verità matematiche: valgono per i range e "
                                  "l'esempio indicati.", "tiny", wrap=True))
        self.ex_box.addStretch(1)
        self.status("Spiegazione pronta", "good")
        self.ctx.activity("coaching", "concept", CONCEPTS[key].title)

    # ------------------------------------------------------------ insights
    def refresh(self) -> None:
        clear_layout(self.ins_box)
        log = self.ctx.log
        self.ins_box.addWidget(lbl("COSA DICONO LE TUE DECISIONI", "h3"))
        for ins in build_insights(log):
            text, tone = SEVERITY[ins.severity]
            p = Panel(padding=10)
            p.add(hbox(Badge(text, tone), None))
            p.add(lbl(ins.title, "h2", wrap=True))
            p.add(lbl(ins.evidence, "muted", wrap=True, selectable=True))
            p.add(lbl(ins.advice, wrap=True, selectable=True))
            if ins.concept in CONCEPTS:
                p.add(hbox(btn("Leggi la spiegazione", lambda k=ins.concept: self._open_concept(k), "link"), None))
            for d in (ins.drills or [])[:2]:
                if d in DRILLS:
                    p.add(hbox(btn("Esercizio: " + DRILLS[d].title,
                                   lambda k=d: self.ctx.go("drills", {"drill": k}), "link"), None))
            self.ins_box.addWidget(p)
        self.ins_box.addWidget(lbl("PIANO DI STUDIO", "h3"))
        plan = study_plan(log, self.ctx.drills)
        if not plan:
            self.ins_box.addWidget(lbl("Nessun esercizio in sospeso.", "muted"))
        for i, step in enumerate(plan, 1):
            retry = step["action"] == "retry"
            b = btn("Ripeti" if retry else "Inizia",
                    lambda s=step: self.ctx.go("drills", {"drill": s["drill"], "retry": s["action"] == "retry"}),
                    "primary" if retry else "ghost")
            self.ins_box.addLayout(hbox((vbox(lbl(f"{i}. {step['title']}"), lbl(step["reason"], "tiny", wrap=True),
                                              spacing=1), 1), b, spacing=8))
        self.ins_box.addWidget(lbl("Gli spunti nascono solo da decisioni registrate (Trainer, Drills, mani "
                                   "analizzate) e dalle soglie indicate; con pochi dati il coach lo dice.", "tiny",
                                   wrap=True))
        self.ins_box.addStretch(1)

    def _open_concept(self, key: str) -> None:
        self.list.setCurrentRow(self.keys.index(key))
        self.explain()

    def open_payload(self, payload) -> None:
        if isinstance(payload, dict) and payload.get("concept") in CONCEPTS:
            self._open_concept(payload["concept"])
