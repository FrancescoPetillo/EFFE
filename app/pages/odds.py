"""MODULE 03 — Odds Calculator page (live formulas)."""

from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox, QGridLayout, QWidget

from app.components.common import Card, ScrollPage, StatTile, button, label, num, pct, row
from app.state import AppContext
from core import odds


def spin(value: float = 0.0, maximum: float = 1e9, decimals: int = 2, suffix: str = "") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(0, maximum)
    s.setDecimals(decimals)
    s.setValue(value)
    s.setSuffix(suffix)
    s.setGroupSeparatorShown(True)
    s.setKeyboardTracking(True)
    s.setMinimumWidth(70)
    s.setMaximumWidth(130)
    return s


class OddsPage(ScrollPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.add(label("Odds Calculator", "title"))

        inp = Card("Spot")
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        self.pot = spin(100)
        self.call = spin(50)
        self.equity = spin(30, 100, 2, " %")
        self.implied = spin(0)
        self.reverse = spin(0)
        fields = [
            ("Pot (con puntata avv.)", self.pot), ("Da chiamare", self.call),
            ("Equity", self.equity), ("Implied: vincita futura", self.implied),
            ("Reverse: perdita futura", self.reverse),
        ]
        for i, (t, w) in enumerate(fields):
            g.addWidget(label(t, "muted"), i, 0)
            g.addWidget(w, i, 1)
        inp.add(g)
        self.use_eq = button("Usa ultima equity calcolata", slot=self._use_last_equity)
        self.use_eq.setEnabled(False)
        inp.add(row(self.use_eq, None))
        self.add(inp)

        out = Card("Risultati")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.t_ratio = StatTile("Pot odds")
        self.t_req = StatTile("Equity richiesta")
        self.t_ev = StatTile("EV call")
        self.t_evi = StatTile("EV + implied/rev.")
        self.t_impl = StatTile("Implied necessarie")
        self.t_rev = StatTile("Reverse tollerab.")
        for i, t in enumerate((self.t_ratio, self.t_req, self.t_ev, self.t_evi, self.t_impl, self.t_rev)):
            grid.addWidget(t, i // 2, i % 2)
        out.add(grid)
        self.verdict = label("", wrap=True)
        out.add(self.verdict)
        self.error = label("", "danger", wrap=True)
        out.add(self.error)
        self.add(out)

        st = Card("Stack & blind")
        g2 = QGridLayout()
        g2.setHorizontalSpacing(8)
        self.hero_stack = spin(1000)
        self.vil_stack = spin(800)
        self.bb = spin(2, 1e6, 2)
        for i, (t, w) in enumerate((("Stack eroe", self.hero_stack), ("Stack avversario", self.vil_stack),
                                    ("Big blind", self.bb))):
            g2.addWidget(label(t, "muted"), i, 0)
            g2.addWidget(w, i, 1)
        st.add(g2)
        grid2 = QGridLayout()
        grid2.setSpacing(6)
        self.t_eff = StatTile("Stack effettivo")
        self.t_spr = StatTile("SPR")
        self.t_bb = StatTile("Pot in BB")
        self.t_effbb = StatTile("Effettivo in BB")
        for i, t in enumerate((self.t_eff, self.t_spr, self.t_bb, self.t_effbb)):
            grid2.addWidget(t, i // 2, i % 2)
        st.add(grid2)
        self.add(st)

        conv = Card("Conversione chips ↔ BB")
        self.chips = spin(100)
        self.bbs = spin(50)
        self.chips.valueChanged.connect(self._chips_to_bb)
        self.bbs.valueChanged.connect(self._bb_to_chips)
        conv.add(row(label("Chips", "muted"), self.chips, label("BB", "muted"), self.bbs))
        self.add(conv)

        formulas = Card("Formule")
        formulas.add(label(
            "Equity richiesta = call / (pot + call)<br>"
            "EV(call) = eq·pot − (1−eq)·call<br>"
            "EV con implied = eq·(pot+W) − (1−eq)·(call+L)<br>"
            "Implied necessarie = call/eq − pot − call<br>"
            "SPR = stack effettivo / pot · Effettivo = min(eroe, max(avversari))", "muted", wrap=True))
        self.add(formulas)
        self.finish()

        for w in (self.pot, self.call, self.equity, self.implied, self.reverse, self.hero_stack,
                  self.vil_stack, self.bb):
            w.valueChanged.connect(self.recompute)
        ctx.equity_computed.connect(lambda _e: self.use_eq.setEnabled(True))
        self.recompute()

    def _use_last_equity(self) -> None:
        if self.ctx.last_equity is not None:
            self.equity.setValue(self.ctx.last_equity * 100)

    def _chips_to_bb(self) -> None:
        self.bbs.blockSignals(True)
        self.bbs.setValue(odds.chips_to_bb(self.chips.value(), self.bb.value() or 1))
        self.bbs.blockSignals(False)

    def _bb_to_chips(self) -> None:
        self.chips.blockSignals(True)
        self.chips.setValue(odds.bb_to_chips(self.bbs.value(), self.bb.value() or 1))
        self.chips.blockSignals(False)

    def recompute(self) -> None:
        self.error.setText("")
        pot, call, eq = self.pot.value(), self.call.value(), self.equity.value() / 100
        try:
            a = odds.analyze_call(pot, call, eq, self.implied.value(), self.reverse.value())
            self.t_ratio.set(f"{num(a.pot_odds_ratio, 2)} : 1")
            self.t_req.set(pct(a.required_equity))
            self.t_ev.set(num(a.ev), "success" if a.ev > 0 else "danger" if a.ev < 0 else "value")
            self.t_evi.set(num(a.ev_with_implied),
                           "success" if a.ev_with_implied > 0 else "danger" if a.ev_with_implied < 0 else "value")
            self.t_impl.set(num(a.implied_needed))
            self.t_rev.set(num(a.reverse_tolerance))
            margin = eq - a.required_equity_with_implied
            self.verdict.setText(
                f"Equity {pct(eq)} vs richiesta {pct(a.required_equity_with_implied)} "
                f"(con implied/reverse): {'call +EV' if a.profitable else 'call −EV' if a.ev_with_implied < 0 else 'break-even'}"
                f" ({'+' if margin >= 0 else ''}{pct(margin)}).")
        except odds.OddsError as exc:
            self.error.setText(str(exc))
        try:
            eff = odds.effective_stack(self.hero_stack.value(), [self.vil_stack.value()])
            self.t_eff.set(num(eff))
            self.t_spr.set(num(odds.spr(eff, pot)) if pot > 0 else "—")
            bb = self.bb.value()
            self.t_bb.set(num(odds.chips_to_bb(pot, bb), 1) if bb > 0 else "—")
            self.t_effbb.set(num(odds.chips_to_bb(eff, bb), 1) if bb > 0 else "—")
        except odds.OddsError as exc:
            self.error.setText(str(exc))
        self._chips_to_bb()
