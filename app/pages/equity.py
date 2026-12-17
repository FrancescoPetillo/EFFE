"""MODULE 02 — Probability Engine page (equity, outs)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QLineEdit, QProgressBar, QSpinBox, QToolButton, QWidget,
)

from app.components.cards import CardRow
from app.components.common import Card, OutcomeBar, ScrollPage, Segmented, button, label, pct, row, vbox
from app.components.hand_editor import HandEditor
from app.state import AppContext
from app.theme import icon
from app.workers import TaskRunner
from core.cards import CardError, card_str
from core.equity import calculate_equity
from core.outs import compute_outs
from core.ranges import Range, RangeError

MAX_OPPONENTS = 8


class OpponentRow(QWidget):
    changed = Signal()
    remove = Signal(object)

    def __init__(self, index: int, used, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.mode = QComboBox()
        self.mode.addItems(["Random", "Mano", "Range"])
        self.mode.setFixedWidth(88)
        self.cards = CardRow(2, used, QSize(30, 42))
        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("es. QQ+, AKs, AQo:0.5")
        self.title = label(f"V{index}", "muted")
        self.title.setFixedWidth(22)
        rm = QToolButton()
        rm.setObjectName("TitleButton")
        rm.setIcon(icon("close", size=14))
        rm.setToolTip("Rimuovi avversario")
        rm.clicked.connect(lambda: self.remove.emit(self))
        self.setLayout(row(self.title, self.mode, self.cards, self.range_edit, rm))
        self.layout().setStretchFactor(self.range_edit, 1)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.cards.changed.connect(self.changed)
        self._mode_changed()

    def set_index(self, i: int) -> None:
        self.title.setText(f"V{i}")

    def _mode_changed(self) -> None:
        m = self.mode.currentIndex()
        self.cards.setVisible(m == 1)
        self.range_edit.setVisible(m == 2)
        if m != 1:
            self.cards.set_cards([None, None])
        self.changed.emit()

    def used_cards(self) -> list[int]:
        return [c for c in self.cards.cards() if c is not None] if self.mode.currentIndex() == 1 else []

    def spec(self):
        m = self.mode.currentIndex()
        if m == 0:
            return None
        if m == 1:
            cs = self.used_cards()
            if len(cs) != 2:
                raise CardError(f"{self.title.text()}: seleziona 2 carte")
            return (cs[0], cs[1])
        text = self.range_edit.text().strip()
        if not text:
            raise RangeError(f"{self.title.text()}: inserisci un range")
        r = Range.parse(text, name=f"{self.title.text()} range")
        if not len(r):
            raise RangeError(f"{self.title.text()}: range vuoto")
        return r

    def set_range(self, text: str) -> None:
        self.mode.setCurrentIndex(2)
        self.range_edit.setText(text)


class EquityPage(ScrollPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.runner = TaskRunner(self)
        self.outs_runner = TaskRunner(self)
        self.add(label("Equity & Probabilità", "title"))

        hand = Card()
        self.editor = HandEditor(ctx.hand, extra_used=self._opponent_cards, quick_entry=False)
        hand.add(self.editor)
        self.add(hand)

        opp = Card("Avversari")
        self.opp_box = vbox(spacing=4)
        opp.add(self.opp_box)
        self.add_btn = button("+ Aggiungi avversario", slot=self.add_opponent)
        opp.add(row(self.add_btn, None))
        self.add(opp)
        self.opponents: list[OpponentRow] = []
        self.add_opponent()

        cfg = Card("Metodo")
        self.method = Segmented(["Auto", "Esatto", "Monte Carlo"])
        cfg.add(self.method)
        self.iterations = QSpinBox()
        self.iterations.setRange(1000, 5_000_000)
        self.iterations.setSingleStep(10_000)
        self.iterations.setGroupSeparatorShown(True)
        self.iterations.setValue(ctx.get("mc_iterations", 100_000))
        self.seed = QLineEdit()
        self.seed.setPlaceholderText("casuale")
        self.seed.setMaximumWidth(110)
        cfg.add(row(label("Simulazioni", "muted"), self.iterations, label("Seed", "muted"), self.seed))
        self.run_btn = button("Calcola equity", "primary", self.run)
        self.cancel_btn = button("Annulla", slot=self.runner.cancel)
        self.cancel_btn.hide()
        cfg.add(row(self.run_btn, self.cancel_btn))
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.hide()
        cfg.add(self.progress)
        self.error = label("", "danger", wrap=True)
        self.error.hide()
        cfg.add(self.error)
        self.add(cfg)

        res = Card("Risultato")
        self.hero_eq = label("—", "big")
        self.bar = OutcomeBar()
        self.wtl = label("", "muted")
        self.method_lbl = label("", "muted", wrap=True)
        self.margin_lbl = label("", "muted", wrap=True)
        self.players_grid = QGridLayout()
        self.players_grid.setHorizontalSpacing(10)
        self.players_grid.setVerticalSpacing(3)
        for w in (self.hero_eq, self.bar, self.wtl, self.method_lbl, self.margin_lbl):
            res.add(w)
        res.add(self.players_grid)
        self.add(res)

        outs = Card("Outs & miglioramento")
        outs.add(label("Su flop o turn. Con avversari 'Mano' conta gli outs per passare in testa; "
                       "altrimenti gli outs che migliorano la categoria della mano.", "muted", wrap=True))
        self.outs_btn = button("Calcola outs", slot=self.run_outs)
        outs.add(row(self.outs_btn, None))
        self.outs_lbl = label("", wrap=True)
        outs.add(self.outs_lbl)
        self.add(outs)
        self.finish()

        self.runner.progress.connect(lambda f: self.progress.setValue(int(f * 1000)))
        self.runner.done.connect(self._show_result)
        self.runner.failed.connect(self._show_error)
        self.runner.cancelled.connect(lambda: self._show_error("Calcolo annullato"))
        self.runner.running_changed.connect(self._running)
        self.outs_runner.done.connect(self._show_outs)
        self.outs_runner.failed.connect(lambda m: self.outs_lbl.setText(m))
        ctx.send_range_to_equity.connect(self._receive_range)

    # ------------------------------------------------------------ opponents
    def _opponent_cards(self) -> list[int]:
        return [c for o in self.opponents for c in o.used_cards()]

    def add_opponent(self) -> OpponentRow | None:
        if len(self.opponents) >= MAX_OPPONENTS:
            return None
        used = lambda: set(self.ctx.hand.used()) | set(self._opponent_cards())  # noqa: E731
        r = OpponentRow(len(self.opponents) + 1, used)
        r.remove.connect(self.remove_opponent)
        self.opponents.append(r)
        self.opp_box.addWidget(r)
        self.add_btn.setEnabled(len(self.opponents) < MAX_OPPONENTS)
        return r

    def remove_opponent(self, r: OpponentRow) -> None:
        if len(self.opponents) <= 1:
            return
        self.opponents.remove(r)
        r.setParent(None)
        r.deleteLater()
        for i, o in enumerate(self.opponents, 1):
            o.set_index(i)
        self.add_btn.setEnabled(True)

    def _receive_range(self, text: str) -> None:
        target = next((o for o in self.opponents if o.mode.currentIndex() == 0), None) or self.opponents[0]
        target.set_range(text)

    # ------------------------------------------------------------ equity
    def _inputs(self):
        h = self.ctx.hand
        hole = h.hole_cards()
        if len(hole) != 2:
            raise CardError("Seleziona le 2 carte dell'eroe")
        if h.board_has_gaps():
            raise CardError("Il board deve essere riempito da sinistra")
        board = h.board_cards()
        if len(board) in (1, 2):
            raise CardError("Il board deve avere 0, 3, 4 o 5 carte")
        return hole, board, [o.spec() for o in self.opponents]

    def run(self) -> None:
        self._show_error("")
        try:
            hole, board, specs = self._inputs()
        except ValueError as exc:  # CardError / RangeError
            self._show_error(str(exc))
            return
        seed_text = self.seed.text().strip()
        if seed_text and not seed_text.isdigit():
            self._show_error("Il seed deve essere un numero intero positivo")
            return
        seed = int(seed_text) if seed_text else None
        method = ("auto", "exact", "monte_carlo")[self.method.index()]
        labels = ["Eroe"] + [f"V{i}" for i in range(1, len(specs) + 1)]
        self.ctx.set("mc_iterations", self.iterations.value())
        self.runner.start(calculate_equity, hero=(hole[0], hole[1]), opponents=specs, board=board,
                          method=method, iterations=self.iterations.value(), seed=seed,
                          exact_limit=self.ctx.get("exact_limit", 600_000), labels=labels)

    def _running(self, on: bool) -> None:
        self.run_btn.setEnabled(not on)
        self.cancel_btn.setVisible(on)
        self.progress.setVisible(on)
        self.progress.setValue(0)

    def _show_error(self, msg: str) -> None:
        self.error.setText(msg)
        self.error.setVisible(bool(msg))

    def _show_result(self, r) -> None:
        hero = r.hero
        self.hero_eq.setText(pct(hero.equity))
        self.bar.set_values(hero.win, hero.tie, hero.lose)
        self.wtl.setText(f"Win {pct(hero.win)} · Tie {pct(hero.tie)} · Lose {pct(hero.lose)}")
        tag = "ESATTO" if r.is_exact else "STIMA"
        self.method_lbl.setText(f"<b>{tag}</b> — {r.method_label()} · {r.elapsed:.2f}s")
        if r.is_exact:
            self.margin_lbl.setText("Risultato esatto: nessun margine di errore statistico.")
        else:
            self.margin_lbl.setText(f"Margine di errore (IC 95%): ±{pct(hero.margin95)} sull'equity dell'eroe.")
        for n in r.notes:
            self.margin_lbl.setText(self.margin_lbl.text() + "\n" + n)
        while self.players_grid.count():
            w = self.players_grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        for col, head in enumerate(("Giocatore", "Equity", "Win", "Tie")):
            self.players_grid.addWidget(label(head, "section"), 0, col)
        for i, p in enumerate(r.players, 1):
            self.players_grid.addWidget(label(p.label if i > 1 else "Eroe"), i, 0)
            self.players_grid.addWidget(label(pct(p.equity)), i, 1)
            self.players_grid.addWidget(label(pct(p.win), "muted"), i, 2)
            self.players_grid.addWidget(label(pct(p.tie), "muted"), i, 3)
        self.ctx.last_equity = hero.equity
        self.ctx.equity_computed.emit(hero.equity)

    # ------------------------------------------------------------ outs
    def run_outs(self) -> None:
        h = self.ctx.hand
        hole, board = h.hole_cards(), h.board_cards()
        opp = []
        for o in self.opponents:
            if o.mode.currentIndex() == 1 and len(o.used_cards()) == 2:
                opp.append(o.used_cards())
        if len(hole) != 2 or len(board) not in (3, 4) or h.board_has_gaps():
            self.outs_lbl.setText("Servono 2 hole cards e un board di 3 o 4 carte.")
            return
        self.outs_runner.start(compute_outs, pass_hooks=False, hole=hole, board=board, opponents=opp)

    def _show_outs(self, r) -> None:
        def cards(cs):
            return " ".join(card_str(c) for c in cs) or "—"
        kind = "per passare in testa" if r.vs_opponents else "di miglioramento"
        lines = [f"<b>{r.count} outs</b> {kind} su {r.unseen} carte non viste",
                 f"Outs: {cards(r.outs)}"]
        if r.tie_outs:
            lines.append(f"Outs per pareggiare: {cards(r.tie_outs)}")
        lines.append(f"Prossima carta: <b>{pct(r.p_next_card)}</b> (esatto)")
        if r.street == "flop":
            lines.append(f"Almeno un out entro il river: <b>{pct(r.p_by_river)}</b> (esatto)")
            lines.append(f"Regola del 4 (approssimazione): {pct(r.rule_of_2_4, 0)}")
        else:
            lines.append(f"Regola del 2 (approssimazione): {pct(r.rule_of_2_4, 0)}")
        lines.append(f"Miglioramento di categoria entro il river: <b>{pct(r.p_improve_by_river)}</b>")
        dist = " · ".join(f"{k.label} {pct(v, 1)}" for k, v in sorted(r.final_distribution.items(), reverse=True))
        lines.append(f"<span style='font-size:8.5pt'>Distribuzione finale: {dist}</span>")
        self.outs_lbl.setText("<br>".join(lines))
        self.outs_lbl.setTextFormat(Qt.TextFormat.RichText)
