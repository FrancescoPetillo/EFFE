"""Study: build any spot, analyse it with the poker core, save it as a reusable scenario."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QGridLayout, QLineEdit, QMessageBox, QSpinBox,
                               QTableWidgetItem, QWidget)

from core.cards import card_str
from study.analysis import analyze_scenario
from study.options import action_choices
from study.scenario import StudyScenario
from table.config import SeatConfig, TableError
from table.positions import position_names

from . import theme as T
from .widgets import (KIND_SHORT, kind_tone, ActionBar, Badge, BasePage, CardField, Panel, PokerTable, Stat, bb, btn, field, fill_table,
                      fit_table, hbox, lbl, option_rows, pct, scroll, table, vbox)

STREETS = ("Preflop", "Flop", "Turn", "River", "Showdown")


def _spin(lo: float, hi: float, value: float, step: float = 0.5, decimals: int = 2, suffix: str = "") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setValue(value)
    s.setSuffix(suffix)
    return s


class StudyPage(BasePage):
    module = "study"
    title = "Study"
    subtitle = "Costruisci lo spot, poi analizzalo: ogni numero dichiara come è stato ottenuto"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.scn = StudyScenario.new(6, "BTN", 100)
        self._loading = False

        # ---------------- left: configuration
        self.saved = QComboBox()
        self.saved.activated.connect(self._load_selected)
        self.name = QLineEdit(self.scn.name)
        self.players = QSpinBox()
        self.players.setRange(2, 9)
        self.hero_pos = QComboBox()
        self.sb = _spin(0.01, 1e6, 0.5, 0.5)
        self.bbv = _spin(0.02, 1e6, 1.0, 1.0)
        self.ante = _spin(0, 1e6, 0, 0.1)
        self.stack = _spin(1, 5000, 100, 10, 1, " BB")
        self.stack.setToolTip("Stack iniziale applicato a tutti i posti; i singoli stack si modificano nella tabella")
        self.seats = table(["Pos", "Nome", "Stack BB", "Range"])
        self.seats.setEditTriggers(self.seats.EditTrigger.DoubleClicked | self.seats.EditTrigger.SelectedClicked
                                   | self.seats.EditTrigger.EditKeyPressed)
        self.seats.setToolTip("Doppio clic per modificare nome, stack o range di un posto.\n"
                              "Range vuoto = range indicativo EFFE dedotto dalle azioni.")
        self.seats.itemChanged.connect(self._seat_edited)
        self.hole = CardField(2, "Carte dell'hero", self._used)
        self.board = CardField(5, "Board", self._used)
        self.hole.changed.connect(self._cards_changed)
        self.board.changed.connect(self._cards_changed)
        for w in (self.players, self.sb, self.bbv, self.ante):
            w.valueChanged.connect(self._table_changed)
        self.stack.valueChanged.connect(self._stack_all)
        self.hero_pos.activated.connect(self._table_changed)

        cfg = Panel("Scenario")
        cfg.add(hbox((self.saved, 1), btn("Nuovo", self.new_scenario, "ghost")))
        cfg.add(field("Nome", self.name))
        g = QGridLayout()
        g.setSpacing(8)
        for i, (cap, w) in enumerate([("Giocatori", self.players), ("Posizione hero", self.hero_pos),
                                      ("Stack iniziale", self.stack), ("Small blind", self.sb),
                                      ("Big blind", self.bbv), ("Ante", self.ante)]):
            g.addLayout(field(cap, w), i // 3, i % 3)
        cfg.add(g)
        cfg.add(hbox(field("Carte hero", self.hole), field("Board", self.board), None, spacing=14))
        cfg.add(self.seats)
        self.save_btn = btn("Salva scenario", self.save, "primary")
        self.del_btn = btn("Elimina", self.delete, "danger")
        cfg.add(hbox(self.save_btn, self.del_btn, None))

        # ---------------- centre: table + actions
        self.table_view = PokerTable(280)
        self.turn_lbl = lbl("", "h2")
        self.street_badge = Badge("Preflop", "info")
        self.bar = ActionBar()
        self.bar.chosen.connect(self._act)
        self.actions_lbl = lbl("", "mono", wrap=True, selectable=True)
        centre = Panel("Tavolo e azioni")
        centre.add(self.table_view, 1)
        self.turn_lbl.setWordWrap(True)
        centre.add(hbox(self.street_badge, None, btn("Annulla ultima", self.undo, "ghost"),
                        btn("Azzera azioni", self.reset_actions, "ghost")))
        centre.add(self.turn_lbl)
        centre.add(self.bar)
        centre.add(self.actions_lbl)
        self.analyse_btn = btn("Analizza lo spot", self.analyse, "primary", icon_name="chart")
        centre.add(hbox(self.analyse_btn, lbl("Il calcolo gira in background; i range non dichiarati sono quelli "
                                               "indicativi EFFE.", "tiny", wrap=True), spacing=10))

        # ---------------- right: analysis
        self.tiles = {k: Stat(c) for k, c in [("equity", "Equity"), ("odds", "Pot odds"), ("ev", "EV del call"),
                                              ("spr", "SPR"), ("outs", "Outs"), ("eff", "Stack effettivo")]}
        tg = QGridLayout()
        tg.setSpacing(6)
        for i, t in enumerate(self.tiles.values()):
            tg.addWidget(t, i // 3, i % 3)
        self.hand_lbl = lbl("Premi «Analizza lo spot».", wrap=True, selectable=True)
        self.edge_lbl = lbl("", wrap=True, selectable=True)
        self.kind = Badge()
        self.options = table(["Alternativa", "Frequenza", "EV (fold = 0)", ""], stretch=0)
        self.prov = lbl("", "tiny", wrap=True, selectable=True)
        self.reasons = lbl("", wrap=True, selectable=True)
        self.missing = lbl("", tone="bad", wrap=True)
        res = Panel("Analisi")
        res.add(tg)
        p1 = Panel("Mano, blocker e board texture", padding=10)
        p1.add(self.hand_lbl)
        p2 = Panel("Range advantage e nut advantage", padding=10)
        p2.add(self.edge_lbl)
        p3 = Panel("Frequenze e alternative strategiche", padding=10)
        p3.add(hbox(self.kind, None))
        p3.add(self.options)
        p3.add(self.prov)
        p4 = Panel("Motivazioni matematiche", padding=10)
        p4.add(self.missing)
        p4.add(self.reasons)
        holder = QWidget()
        holder.setLayout(vbox(res, p1, p2, p3, p4, None, spacing=8))
        left = QWidget()
        left.setLayout(vbox(cfg, None))
        ls = scroll(left)
        ls.setFixedWidth(400)
        rs = scroll(holder)
        rs.setMinimumWidth(380)
        ch = QWidget()
        ch.setLayout(vbox(centre))
        self.table_view.setMinimumHeight(300)
        self.root.addLayout(hbox(ls, (scroll(ch), 5), (rs, 4), spacing=12), 1)
        self._sync_widgets()
        self._refresh_table()

    # ------------------------------------------------------------ scenario <-> widgets
    def _used(self) -> set[int]:
        used = set(self.hole.cards()) | set(self.board.cards())
        for s in self.scn.config.seats:
            if s.hole and self.scn.config.seats.index(s) != self.scn.config.hero_seat:
                used |= set(s.hole)
        return used

    def _sync_widgets(self) -> None:
        self._loading = True
        cfg = self.scn.config
        self.name.setText(self.scn.name)
        self.players.setValue(cfg.n_players)
        self.hero_pos.clear()
        self.hero_pos.addItems(position_names(cfg.n_players))
        self.hero_pos.setCurrentText(cfg.hero_position)
        self.sb.setValue(cfg.small_blind)
        self.bbv.setValue(cfg.big_blind)
        self.ante.setValue(cfg.ante)
        self.stack.setValue(cfg.seats[cfg.hero_seat].stack / cfg.big_blind)
        hero = cfg.seats[cfg.hero_seat]
        self.hole.set_cards(list(hero.hole) if hero.hole else [])
        self.board.set_cards(list(self.scn.record.board))
        self._fill_seats()
        self._loading = False

    def _fill_seats(self) -> None:
        cfg = self.scn.config
        was, self._loading = self._loading, True
        rows = [[cfg.positions[i] + (" (hero)" if i == cfg.hero_seat else ""), s.name,
                 f"{s.stack / cfg.big_blind:g}", self.scn.ranges.get(i, "")] for i, s in enumerate(cfg.seats)]
        fill_table(self.seats, rows)
        for r in range(len(rows)):
            it = self.seats.item(r, 0)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if r == cfg.hero_seat:
                rng = self.seats.item(r, 3)
                rng.setFlags(rng.flags() & ~Qt.ItemFlag.ItemIsEditable)
                rng.setText("—")
        fit_table(self.seats, 9)
        self._loading = was

    def _seat_edited(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        cfg, seat, text = self.scn.config, item.row(), item.text().strip()
        try:
            if item.column() == 1:
                cfg.seats[seat].name = text or cfg.seats[seat].name
            elif item.column() == 2:
                cfg.seats[seat].stack = float(text.replace(",", ".")) * cfg.big_blind
            elif item.column() == 3:
                if text:
                    self.ctx.range_manager.parse(text)
                    self.scn.ranges[seat] = text
                else:
                    self.scn.ranges.pop(seat, None)
            self._check_actions()
            self.status("")
        except Exception as exc:  # invalid number or range: say why and restore the cell
            self.status(f"Valore non valido: {exc}", "bad")
        self._fill_seats()
        self._refresh_table()

    def _table_changed(self) -> None:
        if self._loading:
            return
        cfg = self.scn.config
        try:
            old_bb = cfg.big_blind
            n = self.players.value()
            if n != cfg.n_players:
                pos = cfg.hero_position
                cfg.resize(n)
                self.scn.ranges = {s: r for s, r in self.scn.ranges.items() if s < n}
                self._loading = True
                self.hero_pos.clear()
                self.hero_pos.addItems(position_names(n))
                self.hero_pos.setCurrentText(pos if pos in position_names(n) else position_names(n)[-1])
                self._loading = False
            if self.sb.value() >= self.bbv.value():
                raise TableError("Lo small blind deve essere inferiore al big blind")
            cfg.small_blind, cfg.big_blind, cfg.ante = self.sb.value(), self.bbv.value(), self.ante.value()
            if abs(old_bb - cfg.big_blind) > 1e-12:
                for s in cfg.seats:
                    s.stack = s.stack / old_bb * cfg.big_blind
            cfg.set_hero_position(self.hero_pos.currentText())
            cfg.validate()
            self._check_actions()
            self.status("")
        except TableError as exc:
            self.status(str(exc), "bad")
        self._fill_seats()
        self._refresh_table()

    def _stack_all(self) -> None:
        if self._loading:
            return
        for s in self.scn.config.seats:
            s.stack = self.stack.value() * self.scn.config.big_blind
        self._check_actions()
        self._fill_seats()
        self._refresh_table()

    def _cards_changed(self) -> None:
        cfg = self.scn.config
        hole = self.hole.cards()
        cfg.seats[cfg.hero_seat].hole = tuple(hole) if len(hole) == 2 else None
        b = self.board.cards()
        if len(b) in (1, 2):
            self.status("Il board ha 0, 3, 4 o 5 carte: completa il flop", "warn")
            b = []
        self.scn.record.board = b
        self._refresh_table()

    def _check_actions(self) -> None:
        """Drop the recorded actions when they no longer fit the table."""
        try:
            self.scn.record.engine()
        except Exception:
            self.scn.record.inputs = []
            self.status("Le azioni inserite non erano più valide con questa configurazione: azzerate", "warn")

    # ------------------------------------------------------------ actions
    def _engine(self):
        try:
            return self.scn.record.engine()
        except Exception as exc:
            self.status(str(exc), "bad")
            return None

    def _refresh_table(self) -> None:
        eng = self._engine()
        self.table_view.set_state(eng, last=eng.actions[-1] if eng and eng.actions else None)
        if eng is None:
            self.bar.set_choices([], None)
            return
        unit = eng.config.big_blind
        st = min(int(eng.street), 4)
        self.street_badge.set("Mano conclusa" if eng.complete else STREETS[st], "neutral" if eng.complete else "info")
        if eng.complete or eng.to_act is None:
            self.turn_lbl.setText("Nessuna azione possibile")
            self.bar.set_choices([], None)
        else:
            p = eng.players[eng.to_act]
            who = "Hero" if p.seat == eng.config.hero_seat else p.name
            self.turn_lbl.setText(f"Tocca a {p.position} · {who} — piatto {bb(eng.pot, unit)}"
                                  + (f", da chiamare {bb(eng.to_call(), unit)}" if eng.to_call() > 1e-9 else ""))
            self.bar.set_choices(action_choices(eng), eng)
        lines, cur = [], None
        for a in eng.actions:
            if a.type.is_post:
                continue
            if a.street != cur:
                cur = a.street
                cards = " ".join(card_str(c) for c in eng.board_for(a.street))
                lines.append(f"{STREETS[int(a.street)].upper()} {cards}".rstrip())
            lines.append("  " + a.describe(unit, " BB"))
        self.actions_lbl.setText("\n".join(lines) or "Nessuna azione: scegli le azioni dei giocatori in ordine.")

    def _act(self, kind: str, to_amount) -> None:
        eng = self._engine()
        if eng is None:
            return
        try:
            eng.act(kind, to_amount)
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        self.scn.record.inputs = list(eng.inputs)
        self.status("")
        self._refresh_table()

    def undo(self) -> None:
        if self.scn.record.inputs:
            self.scn.record.inputs = self.scn.record.inputs[:-1]
            self._refresh_table()

    def reset_actions(self) -> None:
        self.scn.record.inputs = []
        self._refresh_table()

    # ------------------------------------------------------------ analysis
    def set_busy(self, busy: bool) -> None:
        self.analyse_btn.setEnabled(not busy)

    def analyse(self) -> None:
        self.scn.name = self.name.text().strip() or "Scenario"
        try:
            snapshot = StudyScenario.from_dict(self.scn.to_dict())
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        self.run(lambda progress, should_stop: analyze_scenario(snapshot, progress=progress, should_stop=should_stop),
                 self._show, "Analisi in corso…")

    def _show(self, an) -> None:
        self.analysis = an
        unit = an.big_blind
        eq = an.equity
        self.tiles["equity"].set(pct(eq.hero.equity, 1) if eq else "—", hint=eq.method_label() if eq else "servono le carte")
        self.tiles["odds"].set(pct(an.pot_odds, 1) if an.pot_odds is not None else "—",
                               hint="equity richiesta" if an.pot_odds is not None else "niente da chiamare")
        self.tiles["ev"].set(bb(an.ev_call, unit, True) if an.ev_call is not None else "—",
                             tone=None if an.ev_call is None else "good" if an.ev_call >= 0 else "bad",
                             hint="senza puntate future" if an.ev_call is not None else "")
        self.tiles["spr"].set("—" if an.spr is None else f"{an.spr:.1f}", hint="stack effettivo / piatto")
        s = an.strength
        self.tiles["outs"].set("—" if s is None or s.outs is None else str(s.outs),
                               hint="" if s is None or s.p_river is None else f"entro il river {s.p_river:.0%}")
        self.tiles["eff"].set(bb(an.effective_stack, unit))
        if s is None:
            self.hand_lbl.setText("Dati insufficienti per valutare la mano.")
        else:
            parts = [f"<b>{s.title}</b>" + (f" — {s.description}" if s.description else "")]
            if s.draws:
                parts.append("Progetti: " + ", ".join(s.draws))
            if s.backdoors:
                parts.append("Backdoor: " + ", ".join(s.backdoors))
            if s.out_cards:
                parts.append("Carte che migliorano: " + " ".join(card_str(c) for c in s.out_cards[:20]))
            parts.append("Blocker: " + ("; ".join(s.blockers) if s.blockers else "nessuno rilevante"))
            if s.nut_combos is not None:
                parts.append(f"Combinazioni nut disponibili agli avversari: {s.nut_combos}"
                             + (f" (le tue carte ne tolgono {s.nut_combos_blocked})" if s.nut_combos_blocked else ""))
            t = s.texture
            if t is not None:
                parts.append(f"Board texture: {t.wetness_label} ({t.wetness}/10) · {t.suit_pattern} · {t.pairing} · "
                             f"colore {'possibile' if t.flush_possible else 'non possibile'} · "
                             f"scala {'possibile' if t.straight_possible else 'non possibile'}")
                parts += t.notes[:3]
            self.hand_lbl.setText("<br>".join(parts))
        e = an.edge
        ranges = "<br>".join(("• " + r.label + (" — ipotesi dichiarata" if r.assumed else ""))
                             for sidx, r in an.ranges.items() if sidx != an.hero_seat)
        if e is None:
            why = ("disponibili postflop, testa a testa, quando tocca all'hero" if an.street == 0 or not an.to_act
                   else "non calcolabili per questo spot (più di due giocatori o range mancante)")
            self.edge_lbl.setText(f"Range advantage e nut advantage: {why}.<br><br>Range avversari:<br>{ranges or '—'}")
        else:
            self.edge_lbl.setText(
                f"Equity di range: <b>{e.hero_equity:.1%}</b> hero vs {e.villain_equity:.1%} → range advantage "
                f"<b>{e.range_advantage:+.1%}</b><br>Mani con equity ≥ 80%: {e.hero_nutted:.1%} del tuo range vs "
                f"{e.villain_nutted:.1%} → nut advantage <b>{e.nut_advantage:+.1%}</b><br>"
                f"Forma: hero {e.hero_shape}, avversario {e.villain_shape}<br><br>Range avversari:<br>{ranges}")
        ref = an.reference
        if ref is None:
            self.kind.set("Nessun riferimento", "missing")
            fill_table(self.options, [])
            self.prov.setText("Le frequenze sono disponibili quando tocca all'hero e le sue carte sono note.")
        else:
            self.kind.set(KIND_SHORT.get(ref.kind, ref.kind_label), kind_tone(ref.kind))
            best = ref.best()
            rows, tones = option_rows(ref.options, unit, "", best.key if best else "")
            fill_table(self.options, rows, right=(1, 2), tones=tones)
            self.prov.setText(" · ".join(ref.provenance.lines()) + ("" if ref.reliable else
                                                                    "\nRiferimento poco affidabile per questo spot."))
        fit_table(self.options, 8)
        self.reasons.setText("\n".join("• " + r for r in an.reasons) or "—")
        self.missing.setText("Dati mancanti: " + "; ".join(an.missing) if an.missing else "")
        self.missing.setVisible(bool(an.missing))
        self.status("Analisi completata", "good")
        self.ctx.activity("study", "analysis", self.scn.name)

    # ------------------------------------------------------------ persistence
    def refresh(self) -> None:
        cur = self.scn.id
        self.saved.blockSignals(True)
        self.saved.clear()
        self.saved.addItem("Scenari salvati…", None)
        for r in self.ctx.scenarios.list():
            self.saved.addItem(f"{r['name']} · {r['hero_position']} · {STREETS[r['street']]}", r["id"])
        idx = self.saved.findData(cur) if cur is not None else 0
        self.saved.setCurrentIndex(max(0, idx))
        self.saved.blockSignals(False)
        self.del_btn.setEnabled(cur is not None)

    def _load_selected(self) -> None:
        sid = self.saved.currentData()
        if sid is None:
            return
        scn = self.ctx.scenarios.get(sid)
        if scn is not None:
            self.load(scn)

    def load(self, scn: StudyScenario) -> None:
        self.scn = scn
        self._sync_widgets()
        self._refresh_table()
        self.del_btn.setEnabled(scn.id is not None)
        self.status(f"Scenario «{scn.name}» caricato")

    def new_scenario(self) -> None:
        self.load(StudyScenario.new(6, "BTN", 100))
        self.saved.setCurrentIndex(0)

    def save(self) -> None:
        self.scn.name = self.name.text().strip()
        an = getattr(self, "analysis", None)
        try:
            self.ctx.scenarios.save(self.scn, an.to_dict() if an is not None else None)
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        self.ctx.activity("study", "save", self.scn.name)
        self.refresh()
        self.status("Scenario salvato", "good")

    def delete(self) -> None:
        if self.scn.id is None:
            return
        if QMessageBox.question(self, "Elimina scenario", f"Eliminare «{self.scn.name}»?") != QMessageBox.StandardButton.Yes:
            return
        self.ctx.scenarios.delete(self.scn.id)
        self.new_scenario()
        self.refresh()

    def open_payload(self, payload) -> None:
        if isinstance(payload, dict) and payload.get("new"):
            self.new_scenario()
        elif isinstance(payload, dict) and payload.get("record") is not None:
            rec = payload["record"]
            scn = StudyScenario(payload.get("name", "Da una mano"), type(rec).from_dict(rec.to_dict()))
            scn.record.inputs = scn.record.inputs[: payload.get("upto", len(scn.record.inputs))]
            scn.record.source = "manual"
            self.load(scn)
