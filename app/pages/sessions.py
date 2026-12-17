"""MODULE 05 — Session Analytics page."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QGridLayout, QHeaderView,
    QLineEdit, QMessageBox, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from analytics.hand_history import HandFilter
from analytics.reports import build_report
from app.components.cards import CardRow
from app.components.common import Card, ScrollPage, Segmented, StatTile, button, label, num, pct, row
from app.state import AppContext
from app.theme import ThemeManager
from core.cards import CardError
from core.ranges import POSITIONS
from database.models import SOURCE_LABELS, SOURCES, HandRecord, Session


def _source_combo(with_all: bool = False) -> QComboBox:
    c = QComboBox()
    if with_all:
        c.addItem("Tutte le origini", None)
    for s in SOURCES:
        c.addItem(SOURCE_LABELS[s], s)
    return c


def _money_spin(allow_negative: bool = False) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(-1e9 if allow_negative else 0, 1e9)
    s.setDecimals(2)
    s.setGroupSeparatorShown(True)
    return s


class HandForm(QWidget):
    """Form to record a hand (used in the Sessions page and the save dialog)."""

    saved = Signal(object)

    def __init__(self, ctx: AppContext, hole=None, board=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        used = lambda: {c for c in self.hole.cards() + self.board.cards() if c is not None}  # noqa: E731
        self.hole = CardRow(2, used, QSize(36, 50))
        self.board = CardRow(5, used, QSize(36, 50), ["F", "F", "F", "T", "R"])
        lay.addLayout(row(label("MANO", "section"), None))
        lay.addWidget(self.hole)
        lay.addLayout(row(label("BOARD (opzionale)", "section"), None))
        lay.addWidget(self.board)
        if hole:
            self.hole.set_cards(hole)
        if board:
            self.board.set_cards(board)

        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        self.session = QComboBox()
        self.reload_sessions()
        new_s = button("Nuova", slot=self._new_session)
        self.position = QComboBox()
        self.position.addItem("—", "")
        for p in POSITIONS:
            self.position.addItem(p, p)
        self.stack = _money_spin()
        self.stack.setSpecialValueText("—")
        self.result = _money_spin(True)
        self.has_result = QComboBox()
        self.has_result.addItems(["Risultato registrato", "Nessun risultato"])
        self.bb = _money_spin()
        self.bb.setValue(1)
        self.bb.setMinimum(0.01)
        self.source = _source_combo()
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Note")
        items = [("Sessione", row(self.session, new_s)), ("Posizione", self.position), ("Stack", self.stack),
                 ("Big blind", self.bb), ("Risultato netto", self.result), ("", self.has_result),
                 ("Origine", self.source)]
        for i, (t, w) in enumerate(items):
            g.addWidget(label(t, "muted"), i, 0)
            if isinstance(w, QWidget):
                g.addWidget(w, i, 1)
            else:
                g.addLayout(w, i, 1)
        lay.addLayout(g)
        lay.addWidget(self.notes)
        self.error = label("", "danger", wrap=True)
        self.error.hide()
        lay.addWidget(self.error)
        self.save_btn = button("Salva mano", "primary", self.save)
        lay.addLayout(row(None, self.save_btn))
        self.session.currentIndexChanged.connect(self._session_changed)
        self.has_result.currentIndexChanged.connect(lambda i: self.result.setEnabled(i == 0))
        self._session_changed()

    def reload_sessions(self) -> None:
        cur = self.session.currentData()
        self.session.blockSignals(True)
        self.session.clear()
        self.session.addItem("Nessuna sessione", None)
        for s in self.ctx.sessions.list():
            self.session.addItem(s.name, s.id)
        idx = self.session.findData(cur)
        self.session.setCurrentIndex(max(idx, 0))
        self.session.blockSignals(False)

    def _session_changed(self) -> None:
        sid = self.session.currentData()
        if sid is None:
            return
        s = self.ctx.sessions.get(sid)
        if s:
            self.bb.setValue(s.big_blind)
            self.source.setCurrentIndex(self.source.findData(s.source))

    def _new_session(self) -> None:
        dlg = NewSessionDialog(self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            s = self.ctx.sessions.create(dlg.session())
            self.reload_sessions()
            self.session.setCurrentIndex(self.session.findData(s.id))

    def save(self) -> None:
        hole = [c for c in self.hole.cards() if c is not None]
        board_raw = self.board.cards()
        board = []
        for c in board_raw:
            if c is None:
                break
            board.append(c)
        rec = HandRecord(
            hole=hole, board=board, position=self.position.currentData() or "",
            stack=self.stack.value() if self.stack.value() > 0 else None, big_blind=self.bb.value(),
            result=self.result.value() if self.has_result.currentIndex() == 0 else None,
            source=self.source.currentData(), session_id=self.session.currentData(), notes=self.notes.text())
        try:
            if len([c for c in board_raw if c is not None]) != len(board):
                raise CardError("Il board deve essere riempito da sinistra")
            self.ctx.hands.add(rec)
        except (CardError, ValueError) as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.error.hide()
        self.saved.emit(rec)


class NewSessionDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nuova sessione — EFFE")
        lay = QVBoxLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Nome sessione")
        self.bb = _money_spin()
        self.bb.setMinimum(0.01)
        self.bb.setValue(1)
        self.source = _source_combo()
        g = QGridLayout()
        for i, (t, w) in enumerate((("Nome", self.name), ("Big blind", self.bb), ("Origine", self.source))):
            g.addWidget(label(t, "muted"), i, 0)
            g.addWidget(w, i, 1)
        lay.addLayout(g)
        self.error = label("", "danger")
        lay.addWidget(self.error)
        lay.addLayout(row(None, button("Annulla", slot=self.reject), button("Crea", "primary", self._ok)))

    def _ok(self) -> None:
        if not self.name.text().strip():
            self.error.setText("Inserisci un nome")
            return
        self.accept()

    def session(self) -> Session:
        return Session(self.name.text().strip(), self.bb.value(), self.source.currentData())


class SaveHandDialog(QDialog):
    def __init__(self, ctx: AppContext, hole, board, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Salva mano — EFFE")
        self.setMinimumWidth(320)
        lay = QVBoxLayout(self)
        self.form = HandForm(ctx, hole, board)
        self.form.saved.connect(lambda _r: self.accept())
        lay.addWidget(self.form)


class SessionsPage(ScrollPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.add(label("Sessioni & Analytics", "title"))
        self.tabs = Segmented(["Registra", "Storico", "Statistiche"])
        self.add(self.tabs)
        self.stack = QStackedWidget()
        self.add(self.stack)

        # --- record
        rec = Card("Nuova mano")
        self.form = HandForm(ctx)
        self.form.saved.connect(self._saved)
        rec.add(self.form)
        self.saved_lbl = label("", "success")
        rec.add(self.saved_lbl)
        sess = Card("Sessioni")
        sess.add(row(button("Nuova sessione", slot=self._new_session),
                     button("Termina", slot=self._end_session),
                     button("Elimina", "danger", self._delete_session), None))
        sess.add(label("Eliminare una sessione elimina anche le sue mani.", "muted", wrap=True))
        self.stack.addWidget(self._wrap(rec, sess))

        # --- history
        hist = Card("Filtri")
        self.f_session = QComboBox()
        self.f_position = QComboBox()
        self.f_position.addItem("Tutte le posizioni", None)
        for p in POSITIONS:
            self.f_position.addItem(p, p)
        self.f_source = _source_combo(with_all=True)
        self.f_outcome = QComboBox()
        for t, d in (("Tutti gli esiti", None), ("Vinte", "won"), ("Perse", "lost"), ("Pari", "even"),
                     ("Senza risultato", "unrecorded")):
            self.f_outcome.addItem(t, d)
        self.f_text = QLineEdit()
        self.f_text.setPlaceholderText("Cerca (carte, note, categoria)")
        hist.add(row(self.f_session, self.f_position))
        hist.add(row(self.f_source, self.f_outcome))
        hist.add(self.f_text)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Data", "Mano", "Board", "Pos", "Ris.", "Origine"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(300)
        self.count_lbl = label("", "muted")
        hist_box = Card()
        hist_box.add(self.table)
        hist_box.add(row(self.count_lbl, None, button("Elimina selezionate", "danger", self._delete_hands)))
        self.stack.addWidget(self._wrap(hist, hist_box))

        # --- stats
        st = Card("Ambito")
        self.s_session = QComboBox()
        self.s_source = _source_combo(with_all=True)
        st.add(row(self.s_session, self.s_source))
        self.s_note = label("", "muted", wrap=True)
        st.add(self.s_note)
        tiles = QGridLayout()
        tiles.setSpacing(6)
        self.t_hands = StatTile("Mani")
        self.t_net = StatTile("Profitto (chips)")
        self.t_wr = StatTile("Mani vinte")
        self.t_bb100 = StatTile("BB/100")
        for i, t in enumerate((self.t_hands, self.t_net, self.t_wr, self.t_bb100)):
            tiles.addWidget(t, i // 2, i % 2)
        st.add(tiles)
        chart = Card("Andamento (BB cumulative)")
        self.plot_holder = QVBoxLayout()
        chart.add(self.plot_holder)
        self.plot = None
        self.by_pos = label("", wrap=True)
        self.by_type = label("", wrap=True)
        pos_card = Card("Per posizione")
        pos_card.add(self.by_pos)
        type_card = Card("Per tipologia di mano")
        type_card.add(self.by_type)
        self.stack.addWidget(self._wrap(st, chart, pos_card, type_card))
        self.finish()

        self.tabs.changed.connect(self._tab)
        for w in (self.f_session, self.f_position, self.f_source, self.f_outcome):
            w.currentIndexChanged.connect(self.refresh_history)
        self.f_text.textChanged.connect(self.refresh_history)
        self.s_session.currentIndexChanged.connect(self.refresh_stats)
        self.s_source.currentIndexChanged.connect(self.refresh_stats)
        self._reload_session_filters()

    @staticmethod
    def _wrap(*cards) -> QWidget:
        w = QWidget()
        w.setObjectName("Page")
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        for c in cards:
            v.addWidget(c)
        v.addStretch(1)
        return w

    def _tab(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        if i == 1:
            self.refresh_history()
        elif i == 2:
            self.refresh_stats()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._reload_session_filters()
        self.form.reload_sessions()
        self._tab(self.tabs.index())

    # ------------------------------------------------------------ sessions
    def _reload_session_filters(self) -> None:
        sessions = self.ctx.sessions.list()
        for combo in (self.f_session, self.s_session):
            cur = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Tutte le sessioni", None)
            for s in sessions:
                combo.addItem(s.name, s.id)
            combo.setCurrentIndex(max(0, combo.findData(cur)))
            combo.blockSignals(False)

    def _new_session(self) -> None:
        self.form._new_session()
        self._reload_session_filters()

    def _end_session(self) -> None:
        sid = self.form.session.currentData()
        if sid is not None:
            self.ctx.sessions.end(sid)
            self.saved_lbl.setText("Sessione terminata")

    def _delete_session(self) -> None:
        sid = self.form.session.currentData()
        if sid is None:
            return
        if QMessageBox.question(self, "EFFE", "Eliminare la sessione e tutte le sue mani?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.ctx.sessions.delete(sid)
        self.form.reload_sessions()
        self._reload_session_filters()

    def _saved(self, rec: HandRecord) -> None:
        self.saved_lbl.setText(f"Mano salvata: {rec.hole_str} {rec.board_str}".strip())
        self.form.hole.set_cards([None, None])
        self.form.board.set_cards([None] * 5)
        self.form.notes.clear()

    # ------------------------------------------------------------ history
    def refresh_history(self) -> None:
        f = HandFilter(session_id=self.f_session.currentData(), position=self.f_position.currentData(),
                       source=self.f_source.currentData(), outcome=self.f_outcome.currentData(),
                       text=self.f_text.text().strip() or None)
        hands = list(reversed(self.ctx.hands.query(f)))
        self.table.setRowCount(len(hands))
        p = ThemeManager.current()
        for r, h in enumerate(hands):
            d = h.played_at
            short = f"{d[8:10]}/{d[5:7]} {d[11:16]}" if len(d) >= 16 else d
            vals = [short, h.hole_str, h.board_str, h.position,
                    "—" if h.result is None else num(h.result), SOURCE_LABELS.get(h.source, h.source)]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole, h.id)
                if c == 4 and h.result is not None and h.result != 0:
                    from PySide6.QtGui import QColor
                    it.setForeground(QColor(p.success if h.result > 0 else p.danger))
                if c == 1 and h.category:
                    it.setToolTip(h.category)
                self.table.setItem(r, c, it)
        self.count_lbl.setText(f"{len(hands)} mani")

    def _delete_hands(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            return
        if QMessageBox.question(self, "EFFE", f"Eliminare {len(rows)} mani?") != QMessageBox.StandardButton.Yes:
            return
        for r in rows:
            self.ctx.hands.delete(self.table.item(r, 0).data(Qt.ItemDataRole.UserRole))
        self.refresh_history()

    # ------------------------------------------------------------ stats
    def refresh_stats(self) -> None:
        f = HandFilter(session_id=self.s_session.currentData(), source=self.s_source.currentData())
        rep = build_report(self.ctx.hands.query(f))
        t = rep.total
        self.t_hands.set(f"{t.hands}")
        self.t_net.set(num(t.net_chips) if t.with_result else "—",
                       "success" if t.net_chips > 0 else "danger" if t.net_chips < 0 else "value")
        self.t_wr.set(pct(t.win_rate, 1))
        self.t_bb100.set(num(t.bb_per_100) if t.bb_per_100 is not None else "—")
        notes = []
        if rep.unrecorded:
            notes.append(f"{rep.unrecorded} mani senza risultato: escluse da profitto, win rate e BB/100.")
        if self.s_source.currentData() is None and len(rep.by_source) > 1:
            parts = [f"{SOURCE_LABELS[k]}: {v.hands}" for k, v in rep.by_source.items()]
            notes.append("Attenzione: dati di origini diverse insieme (" + ", ".join(parts) +
                         "). Filtra per origine per separare reali e simulate.")
        if not t.hands:
            notes.append("Nessuna mano registrata in questo ambito.")
        self.s_note.setText(" ".join(notes))
        self.by_pos.setText(self._group_html(rep.by_position) or "—")
        self.by_type.setText(self._group_html(rep.by_hand_type) or "—")
        self._plot(rep.cumulative_bb)

    @staticmethod
    def _group_html(groups) -> str:
        lines = []
        for k, g in groups.items():
            if not g.hands:
                continue
            bb = num(g.net_bb, 1) + " BB" if g.with_result else "—"
            lines.append(f"<b>{k}</b>: {g.hands} mani · {bb} · vinte {pct(g.win_rate, 0)}")
        return "<br>".join(lines)

    def _plot(self, series: list[float]) -> None:
        import pyqtgraph as pg

        p = ThemeManager.current()
        if self.plot is None:
            pg.setConfigOptions(antialias=True)
            self.plot = pg.PlotWidget()
            self.plot.setMinimumHeight(180)
            self.plot.setMenuEnabled(False)
            self.plot.hideButtons()
            self.plot_holder.addWidget(self.plot)
        self.plot.setBackground(p.surface)
        self.plot.clear()
        for ax in ("left", "bottom"):
            self.plot.getAxis(ax).setPen(p.text2)
            self.plot.getAxis(ax).setTextPen(p.text2)
        self.plot.showGrid(x=False, y=True, alpha=0.15)
        if series:
            self.plot.plot(list(range(1, len(series) + 1)), series, pen=pg.mkPen(p.accent, width=2))
            self.plot.addLine(y=0, pen=pg.mkPen(p.text2, width=1, style=Qt.PenStyle.DashLine))
