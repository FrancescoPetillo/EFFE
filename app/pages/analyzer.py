"""MODULE 01 — Hand Analyzer page."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QWidget

from app.components.cards import CardRow
from app.components.common import Card, ScrollPage, button, label, row
from app.components.hand_editor import HandEditor
from app.state import AppContext
from core.board_analyzer import analyze_board
from core.cards import cards_str
from core.evaluator import analyze


class AnalyzerPage(ScrollPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.add(label("Hand Analyzer", "title"))

        top = Card()
        self.editor = HandEditor(ctx.hand)
        top.add(self.editor)
        self.add(top)

        res = Card("Risultato")
        self.category = label("Seleziona 2 carte e almeno il flop", "value", wrap=True)
        self.description = label("", "muted", wrap=True)
        self.best = CardRow(5, lambda: (), QSize(34, 48))
        for s in self.best.slots:
            s.setEnabled(False)
        self.kickers = label("", "muted", wrap=True)
        self.reasoning = label("", wrap=True)
        self.score = label("", "muted")
        for w in (self.category, self.description, self.best, self.kickers, self.reasoning, self.score):
            res.add(w)
        self.best.hide()
        self.save_btn = button("Salva nello storico", slot=self._save)
        self.save_btn.setEnabled(False)
        res.add(row(None, self.save_btn))
        self.add(res)

        tex = Card("Texture del board")
        self.texture = label("Il board richiede almeno 3 carte", "muted", wrap=True)
        tex.add(self.texture)
        self.add(tex)
        self.finish()

        ctx.hand.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        h = self.ctx.hand
        hole, board = h.hole_cards(), h.board_cards()
        self.save_btn.setEnabled(len(hole) == 2)
        if h.board_has_gaps():
            self._clear("Il board deve essere riempito da sinistra (flop, turn, river)")
            self.texture.setText("—")
            return
        if len(hole) == 2 and len(board) >= 3:
            a = analyze(hole, board)
            self.category.setText(a.label)
            self.description.setText(a.description)
            self.best.set_cards(list(a.best_five))
            for s in self.best.slots:
                s.highlight = self._accent() if s.card in hole else None
            self.best.show()
            self.kickers.setText("Kicker: " + (a.kickers_str or "nessuno (tutte le carte fanno parte della combinazione)"))
            self.reasoning.setText("\n".join("• " + line for line in a.reasoning))
            self.score.setText(f"Valore mano: {a.score} · Hole cards evidenziate in blu")
        else:
            self._clear("Seleziona 2 carte e almeno il flop")
        if len(board) >= 3:
            t = analyze_board(board, dead=hole)
            nut = ", ".join(cards_str(e, "") for e in t.nut_examples[:3])
            lines = [
                f"<b>{t.wetness_label}</b> (bagnatura {t.wetness}/10)",
                f"Semi: {t.suit_pattern} · Abbinamento: {t.pairing} · Carta alta: {t.high_card}",
                f"Nuts attuali: <b>{t.nut_category.label}</b> (es. {nut})",
            ] + t.notes
            self.texture.setText("<br>".join(lines))
        else:
            self.texture.setText("Il board richiede almeno 3 carte")

    def _accent(self) -> str:
        from app.theme import ThemeManager
        return ThemeManager.current().accent

    def _clear(self, msg: str) -> None:
        self.category.setText(msg)
        for w in (self.description, self.kickers, self.reasoning, self.score):
            w.setText("")
        self.best.hide()

    def _save(self) -> None:
        from app.pages.sessions import SaveHandDialog

        h = self.ctx.hand
        dlg = SaveHandDialog(self.ctx, h.hole_cards(), h.board_cards(), self.window())
        dlg.exec()
