"""Hands: the hand archive with filters, a page per hand, the replayer, analysis, notes and editing."""

from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QLineEdit, QMessageBox, QPlainTextEdit, QSlider,
                               QTabWidget, QWidget)
from PySide6.QtCore import Qt

from core.cards import card_str
from hands import HandQuery, Replayer, record_to_text
from study.reference import build_reference
from study.review import analyse_record, reviews_from
from table.record import SOURCE_LABELS, parse_text

from . import theme as T
from .widgets import (KIND_SHORT, kind_tone, Badge, BasePage, Panel, PokerTable, ReviewCard, Stat, bb, btn, clear_layout, field, fill_table,
                      fit_table, hbox, lbl, option_rows, pct, row_data, scroll, table, vbox)

STREETS = ["Preflop", "Flop", "Turn", "River"]
RESULTS = [("Tutti i risultati", None), ("Vinte", "won"), ("Perse", "lost"), ("In pari", "even"),
           ("Risultato sconosciuto", "unknown")]
ACTIONS = ["Tutte le azioni", "fold", "check", "call", "bet", "raise", "open", "3-bet", "4-bet", "5-bet", "all-in"]
ORIGINS = [("Tutte le origini", None), ("Importate", "upload"), ("Trainer", "trainer"), ("Manuali", "manual")]
BLANK = """players: 6
blinds: 0.5/1
stacks: 100
hero: BTN AsKd
PREFLOP
"""


class HandsPage(BasePage):
    module = "hands"
    title = "Hands"
    subtitle = "Archivio delle mani concluse: filtra, rivedi azione per azione, analizza e annota"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.hand = None
        self.rp: Replayer | None = None
        self.alt_ref = None

        # ---------------- filters + list
        self.f_pos = QComboBox()
        self.f_pos.addItems(["Tutte le posizioni", "UTG", "UTG+1", "MP", "LJ", "HJ", "CO", "BTN", "SB", "BB"])
        self.f_hand = QLineEdit()
        self.f_hand.setPlaceholderText("Mano o range: AKs, TT+, A2s+…")
        self.f_street = QComboBox()
        self.f_street.addItems(["Qualsiasi street"] + [f"Arrivate al {s.lower()}" for s in STREETS[1:]])
        self.f_result = QComboBox()
        for label, v in RESULTS:
            self.f_result.addItem(label, v)
        self.f_action = QComboBox()
        self.f_action.addItems(ACTIONS)
        self.f_opp = QComboBox()
        self.f_opp.setEditable(True)
        self.f_origin = QComboBox()
        for label, v in ORIGINS:
            self.f_origin.addItem(label, v)
        self.f_dates = QCheckBox("Data tra")
        self.f_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.f_to = QDateEdit(QDate.currentDate())
        for d in (self.f_from, self.f_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
            d.dateChanged.connect(lambda _d: self.f_dates.isChecked() and self.reload())
        for c in (self.f_pos, self.f_street, self.f_result, self.f_action, self.f_origin, self.f_opp):
            c.activated.connect(self.reload)
        self.f_hand.editingFinished.connect(self.reload)
        self.f_opp.lineEdit().editingFinished.connect(self.reload)
        self.f_dates.toggled.connect(self.reload)
        self.list = table(["#", "Data", "Pos", "Mano", "Board", "Risultato", "An."], stretch=4)
        self.list.itemSelectionChanged.connect(self._selected)
        self.count_lbl = lbl("", "tiny")
        arch = Panel("Archivio")
        arch.add(hbox(field("Posizione", self.f_pos), field("Mano", self.f_hand)))
        arch.add(hbox(field("Street", self.f_street), field("Risultato", self.f_result)))
        arch.add(hbox(field("Tipologia di azione", self.f_action), field("Avversario", self.f_opp)))
        arch.add(hbox(field("Origine", self.f_origin), vbox(self.f_dates, hbox(self.f_from, self.f_to), spacing=3)))
        arch.add(hbox(self.count_lbl, None, btn("Azzera filtri", self.reset_filters, "link")))
        arch.add(self.list, 1)
        arch.add(hbox(btn("Nuova mano", self.new_hand, "ghost", icon_name="plus"),
                      btn("Report della selezione", self.report_selection, "ghost"),
                      btn("Elimina", self.delete, "danger")))
        arch.setFixedWidth(470)

        # ---------------- hand page
        self.head = lbl("Seleziona una mano dall'archivio.", "h2")
        self.src_badge = Badge()
        self.res_badge = Badge()
        self.table_view = PokerTable(290)
        self.step_lbl = lbl("", wrap=True)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.valueChanged.connect(self._goto)
        ctr = hbox(btn("", lambda: self._goto(0), "ghost", "Inizio", "first"),
                   btn("Street", self._prev_street, "ghost", "Street precedente", "prev"),
                   btn("", lambda: self._step(-1), "ghost", "Azione precedente", "prev"),
                   btn("", lambda: self._step(1), "ghost", "Azione successiva", "next"),
                   btn("Street", self._next_street, "ghost", "Street successiva", "next"),
                   btn("", lambda: self._goto(10 ** 6), "ghost", "Fine", "last"), (self.slider, 1), spacing=4)
        self.tiles = {k: Stat(c) for k, c in [("pot", "Piatto"), ("stack", "Stack hero"), ("equity", "Equity"),
                                              ("ev", "EV perso")]}
        page = Panel()
        page.add(hbox(self.head, self.src_badge, self.res_badge, None))
        page.add(self.table_view, 1)
        page.add(ctr)
        page.add(self.step_lbl)
        page.add(hbox(*self.tiles.values(), spacing=6))

        self.tabs = QTabWidget()
        self.actions = table(["#", "Street", "Posizione", "Azione", "Importo", "% piatto", "Piatto dopo"], stretch=3)
        self.actions.itemSelectionChanged.connect(self._action_clicked)
        self.tabs.addTab(self.actions, "Azioni")
        # analysis
        self.analyse_btn = btn("Analizza e salva", self.analyse, "primary", icon_name="chart")
        self.an_summary = lbl("", wrap=True)
        self.an_box = vbox(spacing=8)
        anw = QWidget()
        anw.setLayout(vbox(hbox(self.analyse_btn, None), self.an_summary, self.an_box, None,
                           margins=(0, 10, 6, 0)))
        self.tabs.addTab(scroll(anw), "Analisi strategica")
        # alternatives
        self.alt_btn = btn("Confronta le alternative in questo punto", self.alternatives, "primary")
        self.alt_kind = Badge()
        self.alt_table = table(["Alternativa", "Frequenza", "EV (fold = 0)", ""], stretch=0)
        self.alt_text = lbl("Porta il replayer su una decisione dell'hero e confronta le azioni possibili.", "muted",
                            wrap=True, selectable=True)
        altw = QWidget()
        self.alt_btn.setText("Confronta le alternative")
        altw.setLayout(vbox(hbox(self.alt_btn, btn("Apri in Study", self.to_study, "ghost"), None),
                            hbox(self.alt_kind, None), self.alt_table, self.alt_text, None, margins=(0, 10, 0, 0)))
        self.tabs.addTab(scroll(altw), "Alternative")
        # notes
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Note sulla mano")
        nw = QWidget()
        nw.setLayout(vbox((self.notes, 1), hbox(btn("Salva note", self.save_notes, "primary"), None),
                          margins=(0, 10, 0, 0)))
        self.tabs.addTab(nw, "Note")
        # edit
        self.editor = QPlainTextEdit()
        self.editor.setFont(T.font(9.5, mono=True))
        self.edit_msg = lbl("Modifica carte, stack, azioni o puntate nella notazione EFFE. Salvando, la mano viene "
                            "ricontrollata e l'analisi precedente rimossa (potrebbe non valere più).", "tiny", wrap=True)
        ew = QWidget()
        ew.setLayout(vbox((self.editor, 1), self.edit_msg,
                          hbox(btn("Salva modifiche", self.save_edit, "primary"),
                               btn("Annulla modifiche", self._fill_editor, "ghost"), None), margins=(0, 10, 0, 0)))
        self.tabs.addTab(ew, "Modifica")
        detail = Panel()
        detail.add(self.tabs, 1)
        arch.setFixedWidth(440)
        self.root.addLayout(hbox(arch, (page, 1), (detail, 1), spacing=12), 1)
        self._show(None)

    # ------------------------------------------------------------ list
    def _query(self) -> HandQuery:
        q = HandQuery(position=self.f_pos.currentText() if self.f_pos.currentIndex() else None,
                      hand=self.f_hand.text().strip() or None,
                      street=self.f_street.currentIndex() or None, result=self.f_result.currentData(),
                      action=self.f_action.currentText() if self.f_action.currentIndex() else None,
                      opponent=self.f_opp.currentText().strip() or None, origin=self.f_origin.currentData(), limit=500)
        if self.f_dates.isChecked():
            q.date_from = self.f_from.date().toString("yyyy-MM-dd")
            q.date_to = self.f_to.date().toString("yyyy-MM-dd")
        return q

    def reload(self, *_a) -> None:
        hands = self.ctx.hands.query(self._query())
        self.shown_ids = [h.id for h in hands]
        rows, tones = [], {}
        for i, h in enumerate(hands):
            res = h.result_bb
            rows.append([h.id, h.record.played_at[:10], h.hero_position, h.hero_class or "—",
                         " ".join(card_str(c) for c in h.record.board) or "—",
                         "—" if res is None else f"{res:+.1f} BB", "sì" if h.analysis else "—"])
            if res is not None:
                tones[(i, 5)] = "good" if res > 0 else "bad" if res < 0 else "neutral"
        cur = self.hand.id if self.hand else None
        self.list.blockSignals(True)
        fill_table(self.list, rows, right=(0, 5), tones=tones, data=self.shown_ids)
        self.list.blockSignals(False)
        total = self.ctx.hands.count()
        self.count_lbl.setText(f"{len(hands)} mani mostrate su {total} in archivio"
                               + (" (limite 500)" if len(hands) == 500 else ""))
        if cur in self.shown_ids:
            self.list.blockSignals(True)
            self.list.selectRow(self.shown_ids.index(cur))
            self.list.blockSignals(False)

    def reset_filters(self) -> None:
        for c in (self.f_pos, self.f_street, self.f_result, self.f_action, self.f_origin):
            c.setCurrentIndex(0)
        self.f_hand.clear()
        self.f_opp.setCurrentText("")
        self.f_dates.setChecked(False)
        self.reload()

    def refresh(self) -> None:
        text = self.f_opp.currentText()
        self.f_opp.clear()
        self.f_opp.addItems([""] + self.ctx.hands.opponents())
        self.f_opp.setCurrentText(text)
        self.reload()
        if self.hand is not None:
            fresh = self.ctx.hands.get(self.hand.id)
            if fresh is None or (fresh.analysis is None) != (self.hand.analysis is None):
                self._show(fresh)

    def _selected(self) -> None:
        hid = row_data(self.list)
        if hid is not None and (self.hand is None or self.hand.id != hid):
            self._show(self.ctx.hands.get(hid))

    # ------------------------------------------------------------ hand page
    def _show(self, hand) -> None:
        self.hand = hand
        self.alt_ref = None
        fill_table(self.alt_table, [])
        self.alt_kind.set("")
        enabled = hand is not None
        for i in range(self.tabs.count()):
            self.tabs.widget(i).setEnabled(enabled)
        if hand is None:
            self.rp = None
            self.head.setText("Seleziona una mano dall'archivio.")
            self.src_badge.set("")
            self.res_badge.set("")
            self.table_view.set_state(None)
            self.step_lbl.setText("")
            fill_table(self.actions, [])
            clear_layout(self.an_box)
            self.an_summary.setText("")
            self.notes.setPlainText("")
            self.editor.setPlainText("")
            self.slider.setRange(0, 0)
            for t in self.tiles.values():
                t.set("—")
            return
        rec = hand.record
        self.rp = Replayer(rec)
        self.reviews = reviews_from(hand.analysis)
        self.head.setText(f"{hand.title} · {rec.config.n_players} giocatori · blind {rec.config.blind_level}")
        self.src_badge.set(SOURCE_LABELS.get(rec.source, rec.source), "neutral")
        res = hand.result_bb
        self.res_badge.set("Risultato sconosciuto" if res is None else f"{res:+.2f} BB",
                           "neutral" if res is None else "good" if res >= 0 else "bad")
        full = rec.engine()
        unit = rec.config.big_blind
        self.act_rows = [a for a in full.actions]
        rows = [[i + 1, STREETS[min(int(a.street), 3)], a.position + (" (hero)" if a.seat == rec.config.hero_seat else ""),
                 a.label, "—" if a.amount <= 0 else bb(a.amount, unit),
                 "—" if a.pct_pot is None or not a.type.is_aggressive else f"{a.pct_pot:.0%}", bb(a.pot_after, unit)]
                for i, a in enumerate(self.act_rows)]
        self.actions.blockSignals(True)
        fill_table(self.actions, rows, right=(0, 4, 5, 6),
                   tones={(i, 2): "info" for i, a in enumerate(self.act_rows) if a.seat == rec.config.hero_seat})
        self.actions.blockSignals(False)
        self.posts = sum(1 for a in self.act_rows if a.type.is_post)
        self.notes.setPlainText(hand.notes)
        self._fill_editor()
        self._fill_analysis()
        self.slider.blockSignals(True)
        self.slider.setRange(0, len(rec.inputs))
        self.slider.blockSignals(False)
        self._goto(0)

    def _fill_editor(self) -> None:
        if self.hand is not None:
            self.editor.setPlainText(record_to_text(self.hand.record))

    # ------------------------------------------------------------ replayer
    def _goto(self, pos: int) -> None:
        if self.rp is None:
            return
        self.rp.goto(pos)
        self._paint()

    def _step(self, d: int) -> None:
        if self.rp is not None:
            self.rp.step(d)
            self._paint()

    def _next_street(self) -> None:
        if self.rp is not None:
            self.rp.next_street()
            self._paint()

    def _prev_street(self) -> None:
        if self.rp is not None:
            self.rp.prev_street()
            self._paint()

    def _action_clicked(self) -> None:
        row = self.actions.currentRow()
        if self.rp is None or row < 0:
            return
        self._goto(max(0, row - self.posts + 1))

    def _paint(self) -> None:
        rp, rec = self.rp, self.hand.record
        eng = rp.engine()
        unit = rec.config.big_blind
        self.slider.blockSignals(True)
        self.slider.setValue(rp.pos)
        self.slider.blockSignals(False)
        last = rp.last_action
        self.table_view.set_state(eng, board=rp.visible_board(), reveal=rp.at_end, last=last)
        nxt = None
        if not rp.at_end and eng.to_act is not None:
            p = eng.players[eng.to_act]
            nxt = f"tocca a {p.position}" + (" (hero)" if p.seat == rec.config.hero_seat else "")
        self.step_lbl.setText(f"Azione {rp.pos} di {len(rec.inputs)} · {STREETS[min(int(rp.street), 3)]}"
                              + (f" · ultima: {last.describe(unit, ' BB')}" if last else " · inizio della mano")
                              + (f" · {nxt}" if nxt else " · fine della mano" if rp.at_end else ""))
        hero = eng.players[rec.config.hero_seat]
        self.tiles["pot"].set(bb(eng.pot, unit))
        self.tiles["stack"].set(bb(hero.stack, unit))
        rv = next((r for r in self.reviews if r.step == rp.pos), None)
        if rv is not None:
            self.tiles["equity"].set(pct(rv.equity, 1) if rv.equity is not None else "—", hint="alla decisione")
            self.tiles["ev"].set("—" if rv.ev_loss_bb is None else f"{rv.ev_loss_bb:.2f} BB",
                                 tone=T.GRADE_TONES[rv.grade] if rv.graded else None, hint=rv.grade_label)
        else:
            self.tiles["equity"].set("—", hint="sulle decisioni analizzate")
            self.tiles["ev"].set("—", hint="")
        is_hero = not rp.at_end and eng.to_act == rec.config.hero_seat and hero.hole is not None
        self.alt_btn.setEnabled(is_hero and not self.busy)
        self.alt_btn.setToolTip("" if is_hero else "Disponibile quando tocca all'hero e le sue carte sono note")

    # ------------------------------------------------------------ analysis
    def set_busy(self, busy: bool) -> None:
        self.analyse_btn.setEnabled(not busy and self.hand is not None)
        self.alt_btn.setEnabled(not busy)

    def _fill_analysis(self) -> None:
        clear_layout(self.an_box)
        h = self.hand
        if h is None:
            return
        if not h.hero_class:
            self.an_summary.setText("Carte dell'hero mancanti: l'analisi strategica non è possibile.")
            self.analyse_btn.setEnabled(False)
            return
        self.analyse_btn.setEnabled(not self.busy)
        self.analyse_btn.setText("Rianalizza e salva" if h.analysis else "Analizza e salva")
        if not h.analysis:
            self.an_summary.setText("Mano non ancora analizzata.")
            return
        sm = h.analysis.get("summary", {})
        self.an_summary.setText(
            f"{sm.get('graded', 0)} decisioni valutate su {sm.get('decisions', 0)} · corrette {sm.get('correct', 0)}, "
            f"accettabili {sm.get('acceptable', 0)}, errori {sm.get('mistakes', 0)}, gravi {sm.get('blunders', 0)}"
            + ("" if sm.get("score") is None else f" · punteggio {sm['score']:.0f}/100")
            + ("" if sm.get("ev_loss_bb") is None else f" · EV perso {sm['ev_loss_bb']:.2f} BB"))
        for i, rv in enumerate(self.reviews, 1):
            card = ReviewCard(rv, f"Decisione {i} · {STREETS[min(rv.street, 3)]}")
            if rv.step >= 0:
                card.add_header(btn("Vai al punto", lambda s=rv.step: self._goto(s), "link"))
            self.an_box.addWidget(card)

    def analyse(self) -> None:
        h = self.hand
        if h is None:
            return
        rec = type(h.record).from_dict(h.record.to_dict())
        self.run(lambda progress, should_stop: analyse_record(rec, progress=progress, should_stop=should_stop),
                 lambda an: self._analysed(h.id, an), "Analisi della mano…")

    def _analysed(self, hid: int, analysis: dict) -> None:
        self.ctx.hands.set_analysis(hid, analysis)
        self.ctx.log.delete_for("review", hid)
        for rv in reviews_from(analysis):
            self.ctx.log.record_decision(rv, "review", hid)
        self.ctx.activity("hands", "analysis", f"Mano #{hid} analizzata")
        self.status("Analisi salvata", "good")
        self.reload()
        if self.hand is not None and self.hand.id == hid:
            pos = self.rp.pos if self.rp else 0
            self._show(self.ctx.hands.get(hid))
            self._goto(pos)
            self.tabs.setCurrentIndex(1)

    def alternatives(self) -> None:
        if self.rp is None:
            return
        eng = self.rp.engine()
        unit = self.hand.record.config.big_blind
        chosen = self.hand.record.inputs[self.rp.pos][0] if self.rp.pos < len(self.hand.record.inputs) else ""

        def done(ref) -> None:
            self.alt_ref = ref
            best = ref.best()
            self.alt_kind.set(KIND_SHORT.get(ref.kind, ref.kind_label), kind_tone(ref.kind))
            rows, tones = option_rows(ref.options, unit, "", best.key if best else "")
            fill_table(self.alt_table, rows, right=(1, 2), tones=tones)
            fit_table(self.alt_table, 8)
            self.alt_text.setText(f"{ref.spot.description}\nAzione giocata nella mano: {chosen or '—'}.\n"
                                  + "\n".join("• " + n for n in ref.notes) + "\n"
                                  + " · ".join(ref.provenance.lines()))
            self.status("Alternative calcolate", "good")

        self.run(lambda progress, should_stop: build_reference(eng, progress=progress, should_stop=should_stop),
                 done, "Confronto delle alternative…")

    def to_study(self) -> None:
        if self.hand is not None and self.rp is not None:
            self.ctx.go("study", {"record": self.hand.record, "upto": self.rp.pos, "name": f"Mano #{self.hand.id}"})

    # ------------------------------------------------------------ notes / edit / delete
    def save_notes(self) -> None:
        if self.hand is None:
            return
        self.ctx.hands.set_notes(self.hand.id, self.notes.toPlainText())
        self.hand = self.ctx.hands.get(self.hand.id)
        self.status("Note salvate", "good")

    def save_edit(self) -> None:
        if self.hand is None:
            return
        try:
            rec = parse_text(self.editor.toPlainText(), source=self.hand.record.source)
            rec.played_at = self.hand.record.played_at
            rec.notes = self.notes.toPlainText()
            self.ctx.hands.update(self.hand.id, rec)
        except Exception as exc:
            self.status(f"Mano non valida: {exc}", "bad")
            return
        self.ctx.log.delete_for("review", self.hand.id)
        hid = self.hand.id
        self.ctx.activity("hands", "edit", f"Mano #{hid} modificata")
        self.reload()
        self._show(self.ctx.hands.get(hid))
        self.status("Modifiche salvate: analizza di nuovo la mano", "good")

    def new_hand(self) -> None:
        try:
            hid = self.ctx.hands.add(parse_text(BLANK, source="manual"), origin="manual")
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        self.reset_filters()
        self._show(self.ctx.hands.get(hid))
        self.tabs.setCurrentIndex(4)
        self.status("Mano creata: completa le azioni nella scheda «Modifica» e salva")

    def delete(self) -> None:
        if self.hand is None:
            return
        if QMessageBox.question(self, "Elimina mano", f"Eliminare la mano {self.hand.title}?") != \
                QMessageBox.StandardButton.Yes:
            return
        self.ctx.log.delete_for("review", self.hand.id)
        self.ctx.hands.delete(self.hand.id)
        self._show(None)
        self.reload()

    def report_selection(self) -> None:
        ids = getattr(self, "shown_ids", [])
        if not ids:
            self.status("Nessuna mano nella selezione", "warn")
            return
        self.ctx.go("reports", {"hand_ids": ids})

    def open_payload(self, payload) -> None:
        if isinstance(payload, dict) and payload.get("hand_id") is not None:
            self.reset_filters()
            self._show(self.ctx.hands.get(payload["hand_id"]))
