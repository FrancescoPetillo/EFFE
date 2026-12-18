"""Drills: targeted exercises with difficulty progression, history, recurring errors and retries."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QTabWidget, QWidget

from drills import DRILLS
from drills.service import LEVEL_ACCURACY, LEVEL_GOAL, LEVELS
from study.options import action_choices
from study.reference import ERROR_LABELS, GRADE_LABELS

from . import theme as T
from .widgets import (ActionBar, Badge, BarChart, BasePage, LineChart, Panel, PokerTable, ReviewCard, Ring, Stat,
                      btn, clear_layout, field, fill_table, hbox, lbl, pct, row_data, scroll, table, vbox)

STREET_FILTERS = ["Tutte le street", "Preflop", "Flop", "Turn", "River", "All-in"]
POSITION_FILTERS = ["Tutte le posizioni", "BB", "SB", "BTN", "CO"]
STACK_FILTERS = ["Tutti gli stack", "100 BB", "Stack corti"]
TYPE_LABEL = "Tutte le situazioni"


class DrillsPage(BasePage):
    module = "drills"
    title = "Drills"
    subtitle = "Scegli l'esercizio, rispondi, leggi la valutazione; gli errori tornano finché non li correggi"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.svc = ctx.drills
        self.spot = None
        self.key: str | None = None
        self.retry_mode = False

        # ---------------- catalogue
        self.f_street = QComboBox()
        self.f_street.addItems(STREET_FILTERS)
        self.f_pos = QComboBox()
        self.f_pos.addItems(POSITION_FILTERS)
        self.f_stack = QComboBox()
        self.f_stack.addItems(STACK_FILTERS)
        self.f_type = QComboBox()
        self.f_type.addItem(TYPE_LABEL, None)
        for d in DRILLS.values():
            self.f_type.addItem(d.title, d.key)
        self.f_level = QComboBox()
        self.f_level.addItem("Automatica (livello raggiunto)", None)
        for lv, name in LEVELS.items():
            self.f_level.addItem(name, lv)
        for c in (self.f_street, self.f_pos, self.f_stack, self.f_type):
            c.activated.connect(self._fill_list)
        self.list = table(["Esercizio", "Livello", "Fatto", "Errori"], stretch=0)
        self.list.itemSelectionChanged.connect(self._selected)
        self.list.itemDoubleClicked.connect(lambda _i: self.start())
        self.desc = lbl("", "muted", wrap=True)
        cat = Panel("Esercizi")
        cat.add(hbox(field("Street", self.f_street), field("Posizione", self.f_pos)))
        cat.add(hbox(field("Stack depth", self.f_stack), field("Tipo di situazione", self.f_type)))
        cat.add(field("Difficoltà", self.f_level))
        cat.add(self.list, 1)
        cat.add(self.desc)
        self.start_btn = btn("Inizia", self.start, "primary", icon_name="play")
        self.retry_btn = btn("Ripeti gli errori", self.start_retry, "ghost")
        cat.add(hbox(self.start_btn, self.retry_btn, None))
        cat.setFixedWidth(400)

        # ---------------- exercise
        self.table_view = PokerTable(280)
        self.badge = Badge()
        self.level_badge = Badge()
        self.prompt = lbl("Seleziona un esercizio e premi «Inizia».", "h2", wrap=True)
        self.bar = ActionBar()
        self.bar.chosen.connect(self._answer)
        self.next_btn = btn("Prossimo esercizio", self.next, "primary", icon_name="next")
        self.next_btn.hide()
        self.review_box = vbox()
        inner = Panel("Situazione")
        self.table_view.setFixedHeight(300)
        inner.add(self.table_view)
        inner.add(hbox(self.badge, self.level_badge, None, self.next_btn))
        inner.add(self.prompt)
        inner.add(self.bar)
        self.review_holder = QWidget()
        self.review_holder.setLayout(self.review_box)
        ph = QWidget()
        ph.setLayout(vbox(inner, self.review_holder, None))
        play = scroll(ph)
        self.play_scroll = play
        self.review_holder.hide()

        # ---------------- statistics
        self.tabs = QTabWidget()
        self.ring = Ring(72, T.PINK)
        self.tiles = {k: Stat(c) for k, c in [("n", "Risposte"), ("acc", "Accuratezza"), ("score", "Punteggio"),
                                              ("open", "Da ripetere")]}
        self.level_chart = BarChart(15)
        self.improve = LineChart(110, percent=True, color=T.PINK)
        self.errors = BarChart(15)
        self.scope_lbl = lbl("", "tiny", wrap=True)
        w1 = QWidget()
        w1.setLayout(vbox(self.scope_lbl,
                          hbox(self.ring, (vbox(hbox(self.tiles["n"], self.tiles["acc"], spacing=6),
                                                hbox(self.tiles["score"], self.tiles["open"], spacing=6),
                                                spacing=6), 1), spacing=12),
                          lbl("COMPLETAMENTO PER LIVELLO", "h3"), self.level_chart,
                          lbl(f"Un livello è completato con {LEVEL_GOAL} risposte corrette; il successivo si sblocca "
                              f"con almeno il {LEVEL_ACCURACY:.0%} nelle ultime 10 risposte valutate.", "tiny",
                              wrap=True),
                          lbl("MIGLIORAMENTO", "h3"), self.improve,
                          lbl("ERRORI RICORRENTI", "h3"), self.errors, None, margins=(0, 10, 0, 0)))
        self.tabs.addTab(scroll(w1), "Progressi")
        self.history = table(["Quando", "Esercizio", "Liv.", "Mano", "Scelta", "Riferimento", "Giudizio"], stretch=1)
        w2 = QWidget()
        w2.setLayout(vbox((self.history, 1), margins=(0, 10, 0, 0)))
        self.tabs.addTab(w2, "Storico")
        stats = Panel()
        stats.add(self.tabs, 1)
        stats.setFixedWidth(400)
        self.root.addLayout(hbox(cat, (play, 1), stats, spacing=12), 1)

    # ------------------------------------------------------------ catalogue
    def _matches(self, d) -> bool:
        st = self.f_street.currentText()
        if self.f_street.currentIndex() and d.category != st:
            return False
        if self.f_pos.currentIndex() and self.f_pos.currentText() not in d.hero.replace(" ", "").split("/"):
            return False
        if self.f_stack.currentIndex() == 1 and d.stack != "100 BB":
            return False
        if self.f_stack.currentIndex() == 2 and d.stack == "100 BB":
            return False
        return self.f_type.currentData() in (None, d.key)

    def _fill_list(self) -> None:
        prog = self.svc.all_progress()
        cur = self.key
        drills = [d for d in DRILLS.values() if self._matches(d)]
        rows = [[d.title, LEVELS[prog[d.key].level], f"{prog[d.key].completion:.0%}",
                 str(prog[d.key].open_errors) if prog[d.key].open_errors else "—"] for d in drills]
        self.list.blockSignals(True)
        fill_table(self.list, rows, right=(2, 3), data=[d.key for d in drills],
                   tones={(i, 3): "warn" for i, d in enumerate(drills) if prog[d.key].open_errors})
        self.list.blockSignals(False)
        for i, d in enumerate(drills):
            if d.key == cur:
                self.list.selectRow(i)
        if not drills:
            self.desc.setText("Nessun esercizio corrisponde ai filtri scelti.")
        self.retry_btn.setEnabled(bool(self.svc.wrong_queue()))
        self._stats()

    def _selected(self) -> None:
        key = row_data(self.list)
        if key is None:
            return
        self.key = key
        d = DRILLS[key]
        self.desc.setText(f"{d.category} · hero {d.hero} · stack {d.stack}\n{d.description}")
        self._stats()

    # ------------------------------------------------------------ flow
    def _level(self, key: str) -> int:
        unlocked = self.svc.progress(key).level
        want = self.f_level.currentData()
        if want is None:
            return unlocked
        if want > unlocked:
            self.status(f"Livello {LEVELS[want]} non ancora sbloccato per questo esercizio: uso {LEVELS[unlocked]}",
                        "warn")
            return unlocked
        return want

    def start(self) -> None:
        if self.busy:
            return
        if self.key is None:
            self.status("Seleziona un esercizio dalla lista", "warn")
            return
        self.retry_mode = False
        self._show(self.svc.next_spot(self.key, self._level(self.key)))

    def start_retry(self) -> None:
        if self.busy:
            return
        queue = self.svc.wrong_queue(self.key) or self.svc.wrong_queue()
        if not queue:
            self.status("Nessun errore da ripetere", "good")
            self.retry_mode = False
            return
        self.retry_mode = True
        self._show(self.svc.retry_spot(queue[0]["id"]))

    def next(self) -> None:
        if self.retry_mode:
            self.start_retry()
            if self.retry_mode:
                return
        if self.key is not None:
            self.start()

    def _show(self, spot) -> None:
        self.spot = spot
        self.key = spot.drill_key
        eng = spot.engine()
        d = DRILLS[spot.drill_key]
        self.table_view.set_state(eng, last=eng.actions[-1] if eng.actions else None)
        self.badge.set(d.title + (" · ripetizione" if spot.retry_of else ""), "warn" if spot.retry_of else "info")
        self.level_badge.set(LEVELS[spot.level], "purple")
        self.prompt.setText(spot.prompt + " Che cosa fai?")
        self.bar.custom = not spot.push_fold
        self.bar.set_choices(action_choices(eng, spot.push_fold), eng)
        clear_layout(self.review_box)
        self.review_holder.hide()
        self.next_btn.hide()
        self.play_scroll.verticalScrollBar().setValue(0)
        self.status("")

    def _answer(self, kind: str, to_amount) -> None:
        if self.spot is None or self.busy:
            return
        spot = self.spot
        self.bar.set_choices([], None)
        self.run(lambda progress, should_stop: self.svc.grade(spot, kind, to_amount, progress, should_stop),
                 lambda rv: self._graded(spot, rv), "Valutazione…", fail=lambda _m: self._show(spot))

    def _graded(self, spot, rv) -> None:
        self.svc.record(spot, rv)
        clear_layout(self.review_box)
        card = ReviewCard(rv, "Valutazione")
        self.review_box.addWidget(card)
        self.review_holder.show()
        self.next_btn.show()
        QTimer.singleShot(60, lambda: self.play_scroll.verticalScrollBar().setValue(
            max(0, self.review_holder.y() - 150)))
        self.next_btn.setText("Prossimo errore da ripetere" if self.retry_mode and self.svc.wrong_queue()
                              else "Prossimo esercizio")
        self.ctx.activity("drills", "answer", f"{DRILLS[spot.drill_key].title}: {GRADE_LABELS[rv.grade].lower()}")
        self._fill_list()

    def set_busy(self, busy: bool) -> None:
        self.start_btn.setEnabled(not busy)
        self.next_btn.setEnabled(not busy)

    # ------------------------------------------------------------ statistics
    def _stats(self) -> None:
        key = self.key
        self.scope_lbl.setText(f"Statistiche di «{DRILLS[key].title}»" if key else "Statistiche di tutti gli esercizi")
        prog = self.svc.all_progress()
        ps = [prog[key]] if key else list(prog.values())
        attempts = sum(p.attempts for p in ps)
        graded = sum(p.graded for p in ps)
        good = sum(p.good for p in ps)
        scores = [p.score for p in ps if p.score is not None]
        completion = sum(p.completion for p in ps) / len(ps)
        self.ring.set(completion)
        self.ring.setToolTip("Percentuale di completamento")
        self.tiles["n"].set(str(attempts), hint=f"{graded} valutate")
        self.tiles["acc"].set(pct(good / graded) if graded else "—")
        self.tiles["score"].set("—" if not scores else f"{sum(scores) / len(scores):.0f}/100")
        open_n = sum(p.open_errors for p in ps)
        self.tiles["open"].set(str(open_n), tone="warn" if open_n else None)
        rows = []
        for lv, name in LEVELS.items():
            done = sum(min(p.per_level.get(lv, (0, 0))[1], LEVEL_GOAL) for p in ps) / (LEVEL_GOAL * len(ps))
            rows.append((name, done, f"{done:.0%}", T.PINK))
        self.level_chart.set_rows(rows, 1.0)
        imp = self.svc.improvement(key)
        self.improve.set_values([a for _n, a in imp], "accuratezza per blocchi di 10 risposte valutate")
        errs = self.svc.recurring_errors(key)
        self.errors.set_rows([(ERROR_LABELS.get(t, t), n, str(n), T.ORANGE) for t, n in errs[:6]])
        hist = self.svc.history(key, 80)
        tones = {(i, 6): T.GRADE_TONES[r["grade"]] for i, r in enumerate(hist)}
        fill_table(self.history, [[r["created_at"][5:16], DRILLS[r["drill_key"]].title if r["drill_key"] in DRILLS
                                   else r["drill_key"], r["difficulty"], r["hand_class"], r["chosen"], r["best"],
                                   GRADE_LABELS[r["grade"]]] for r in hist], tones=tones)

    def refresh(self) -> None:
        self._fill_list()

    def open_payload(self, payload) -> None:
        if not isinstance(payload, dict):
            return
        if payload.get("drill") in DRILLS:
            self.key = payload["drill"]
            self.f_type.setCurrentIndex(0)
            self.f_street.setCurrentIndex(0)
            self.f_pos.setCurrentIndex(0)
            self.f_stack.setCurrentIndex(0)
            self._fill_list()
            self._selected()
            if payload.get("retry"):
                self.start_retry()
            else:
                self.start()
        elif payload.get("retry"):
            self.start_retry()
